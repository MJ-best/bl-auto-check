"""python -m bltrack [--bl 번호] [--due] [--limit N] [--no-push]"""
import argparse
import hashlib
import json
import os
import random
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

from cryptography.exceptions import InvalidTag

from . import inventory, samudera, source, store

ROOT = Path(__file__).resolve().parent.parent
PRIVATE = Path(os.environ.get("BL_PRIVATE", ROOT / "private"))
OUT = Path(os.environ.get("BL_OUT", ROOT / "docs" / "data.enc.json"))
LIST = Path(os.environ.get("BL_LIST", ROOT / "docs" / "bls.enc.json"))
INV = Path(os.environ.get("BL_INV", ROOT / "docs" / "inv.enc.json"))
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


def publish(name="docs/data.enc.json"):
    git("add", name)
    for step in (("commit", "-m", "데이터 갱신", "--", name), ("pull", "--rebase", "--autostash"), ("push",)):
        r = git(*step)
        if r.returncode:
            raise SystemExit(f"결과는 저장됐지만 GitHub 업로드에 실패했습니다: {r.stderr.strip() or r.stdout.strip()}")


def last_slot(now):
    """가장 최근의 오전 7시. 이 시각 이후 조회한 BL은 오늘 몫을 마친 것이다."""
    t = now.replace(hour=7, minute=0)
    return (t if now >= t else t - timedelta(days=1)).strftime("%Y-%m-%d %H:%M")


def sync_inventory(inv, password, push):
    """재고 자료가 바뀌었을 때만 암호화해 올린다."""
    mark = PRIVATE / "inventory.hash"
    now = hashlib.sha256((password + json.dumps(inv, ensure_ascii=False, sort_keys=True)).encode()).hexdigest()
    if INV.exists() and mark.exists() and mark.read_text("utf-8") == now:
        return
    at = datetime.now(KST).strftime("%Y-%m-%d %H:%M")
    INV.write_text(json.dumps(store.encrypt({"at": at, **inv}, password)), "utf-8")
    if push:
        publish("docs/inv.enc.json")
        mark.write_text(now, "utf-8")
    print(f"[{at}] 재고 {len(inv['stock'])}개 품목 반영" + (f", 확인 필요 {len(inv['bad'])}건" if inv["bad"] else ""))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--bl", help="한 건만 시험 조회하고 저장하지 않음")
    ap.add_argument("--due", action="store_true", help="새 BL과 오늘(오전 7시 이후) 아직 조회하지 않은 BL만 조회 (자동 실행용)")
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
        try:  # 재고 엑셀에 문제가 있어도 BL 조회는 계속한다
            inv = inventory.load(PRIVATE)
            if inv:
                source.add_inventory(rows, inv)
                sync_inventory(inv, password, not a.no_push)
        except (Exception, SystemExit) as e:
            print("재고 자료를 반영하지 못했습니다:", e)
        if not rows:
            if not a.due:
                print("조회할 BL이 없습니다. 대시보드에서 BL을 추가해 주세요.")
            return
        targets = {b: r for b, r in rows.items() if b.startswith("SS")}

    now = datetime.now(KST).strftime("%Y-%m-%d %H:%M")
    out, blocked, n_err, asked = {}, None, 0, 0
    slot = last_slot(datetime.now(KST))
    retry = (datetime.now(KST) - timedelta(hours=20)).strftime("%Y-%m-%d %H:%M")
    stop_file = PRIVATE / "blocked.txt"  # 차단되면 20시간 동안 자동 조회를 쉰다
    if a.due and stop_file.exists() and stop_file.read_text("utf-8") > retry:
        return

    def skip(bl):
        old = state.get(bl) or {}
        done = old.get("ata") and old.get("boxes") and old.get("landed") == old["boxes"]
        recent = a.due and (old.get("tried") or "") >= slot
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
