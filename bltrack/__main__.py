"""python -m bltrack [--bl 번호] [--due] [--limit N] [--no-push]"""
import argparse
import json
import os
import random
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

from cryptography.exceptions import InvalidTag

from . import samudera, source, store

ROOT = Path(__file__).resolve().parent.parent
PRIVATE = Path(os.environ.get("BL_PRIVATE", ROOT / "private"))
OUT = Path(os.environ.get("BL_OUT", ROOT / "docs" / "data.enc.json"))
LIST = Path(os.environ.get("BL_LIST", ROOT / "docs" / "bls.enc.json"))
KST = timezone(timedelta(hours=9))


def browser_get(page):
    def get(path):
        r = page.evaluate(
            """async p => { const c = new AbortController(); setTimeout(() => c.abort(), 40000);
               try { const r = await fetch(p, {signal: c.signal}); return {status: r.status, text: await r.text()}; }
               catch (e) { return {status: 0, text: String(e)}; } }""", path)
        if r["status"] in (403, 429) or "_Incapsula_" in r["text"]:
            raise samudera.Blocked(f"사이트가 자동 조회를 막았습니다 (HTTP {r['status']})")
        try:
            return json.loads(r["text"])
        except ValueError:
            raise samudera.LookupFailed(f"응답을 읽을 수 없음 (HTTP {r['status']})")
    return get


def git(*a):
    return subprocess.run(["git", "-C", str(ROOT), *a], capture_output=True, text=True, encoding="utf-8", errors="replace",
                          creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))


def publish():
    git("add", "docs/data.enc.json")
    for step in (("commit", "-m", "데이터 갱신", "--", "docs/data.enc.json"), ("pull", "--rebase", "--autostash"), ("push",)):
        r = git(*step)
        if r.returncode:
            raise SystemExit(f"조회는 저장됐지만 GitHub 업로드에 실패했습니다: {r.stderr.strip() or r.stdout.strip()}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--bl", help="한 건만 시험 조회하고 저장하지 않음")
    ap.add_argument("--due", action="store_true", help="새 BL, 6일 지난 BL, 하루 지난 실패 건만 조회 (자동 실행용)")
    ap.add_argument("--limit", type=int)
    ap.add_argument("--no-push", action="store_true")
    a = ap.parse_args()
    if sys.stdout is None:  # 윈도우 자동 실행(pythonw)은 콘솔이 없다
        sys.stdout = sys.stderr = open(PRIVATE / "run.log", "a", encoding="utf-8", buffering=1)

    from playwright.sync_api import Error, sync_playwright

    state_file = PRIVATE / "state.json"
    state = json.loads(state_file.read_text("utf-8")) if state_file.exists() else {}
    if a.bl:
        targets = {a.bl.strip().upper(): {}}
    else:
        pw_file = PRIVATE / "password.txt"
        password = pw_file.read_text("utf-8").strip() if pw_file.exists() else ""
        if len(password) < 12:
            raise SystemExit("private/password.txt에 12자 이상 비밀번호가 필요합니다. 설치 스크립트를 먼저 실행하세요.")
        if not a.no_push:
            r = git("pull", "--rebase", "--autostash")
            if r.returncode:
                print("최신 BL 목록을 받지 못했습니다:", r.stderr.strip())
        rows = source.load(PRIVATE)
        if LIST.exists():
            try:
                source.add_web(rows, store.decrypt(json.loads(LIST.read_text("utf-8")), password))
            except InvalidTag:
                raise SystemExit("대시보드에서 쓴 비밀번호가 이 PC의 private/password.txt와 다릅니다.")
        if not rows:
            if not a.due:
                print("조회할 BL이 없습니다. 대시보드에서 BL을 추가해 주세요.")
            return
        targets = {b: r for b, r in rows.items() if b.startswith("SS")}

    now = datetime.now(KST).strftime("%Y-%m-%d %H:%M")
    out, blocked, n_err, asked = {}, None, 0, 0
    ago = lambda **k: (datetime.now(KST) - timedelta(**k)).strftime("%Y-%m-%d %H:%M")
    fresh, retry = ago(days=6), ago(hours=20)
    stop_file = PRIVATE / "blocked.txt"  # 차단되면 20시간 동안 자동 조회를 쉰다
    if a.due and stop_file.exists() and stop_file.read_text("utf-8") > retry:
        return

    def skip(bl):
        old = state.get(bl) or {}
        done = old.get("ata") and old.get("boxes") and old.get("landed") == old["boxes"]
        recent = a.due and (old.get("tried") or "") > (retry if old.get("error") else fresh)
        return bool(not a.bl and (done or recent))

    if all(skip(b) for b in targets) and a.due:
        return
    print(f"[{now}] Samudera BL {len(targets)}개")
    with sync_playwright() as p:
        # 설치된 크롬을 평소처럼 창을 띄워 사용한다. 차단되면 우회하지 않는다.
        ctx = p.chromium.launch_persistent_context(
            str(PRIVATE / "chrome-profile"), channel="chrome",
            headless=os.environ.get("BL_HEADLESS") == "1")
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        try:
            page.goto(os.environ.get("BL_BASE", samudera.BASE) + "/", timeout=60000)
            page.wait_for_selector("select", timeout=30000)
        except Error:
            blocked = "조회 페이지가 열리지 않습니다 (사이트 장애 또는 접속 차단)"
        get = browser_get(page)
        for bl, info in targets.items():
            old = state.get(bl)
            if blocked or skip(bl) or (a.limit is not None and asked >= a.limit):
                out[bl] = store.merge(old, info, None, now)
                continue
            if asked:
                time.sleep(random.uniform(3, 6) if "BL_BASE" not in os.environ else 0)
            asked += 1
            try:
                found = samudera.lookup(bl, get)
                if a.bl:
                    print(json.dumps(found, ensure_ascii=False, indent=2))
                    continue
                out[bl] = {**store.merge(old, info, found, now), "tried": now}
                print(f"  {bl}  ETD {found['etd']}  ETA {found['eta']}  ATA {found['ata']}")
            except (samudera.LookupFailed, samudera.Blocked, Error) as e:
                msg = str(e).splitlines()[0]
                n_err += 1
                if isinstance(e, samudera.Blocked):
                    blocked = msg
                print(f"  {bl}  실패: {msg}")
                out[bl] = {**store.merge(old, info, None, now), "error": msg, "tried": now}
        ctx.close()
    if blocked:
        print("중단:", blocked)
        if not a.bl:
            stop_file.write_text(now, "utf-8")
    else:
        stop_file.unlink(missing_ok=True)
    if a.bl:
        raise SystemExit(1 if blocked or n_err else 0)

    # 엑셀에서 빠진 BL도 이력은 PC에 남긴다
    tmp = state_file.with_suffix(".tmp")
    tmp.write_text(json.dumps({**state, **out}, ensure_ascii=False, indent=1), "utf-8")
    tmp.replace(state_file)
    OUT.write_text(json.dumps(store.encrypt(
        {"run": now, "blocked": blocked, "rows": list(out.values())}, password)), "utf-8")
    print(f"완료: 조회 {asked}건, 실패 {n_err}건")
    if not a.no_push:
        publish()
    raise SystemExit(1 if blocked else 0)


if __name__ == "__main__":
    main()
