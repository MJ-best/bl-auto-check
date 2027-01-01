"""private/ 안에서 이름에 '재고'가 들어간 엑셀과 선적 엑셀의 BL별 수량을 읽어 재고 예측용 자료로 정리한다.

python -m bltrack.inventory 파일명  → 입력 양식 만들기
"""
import re
import sys
import unicodedata
from pathlib import Path

from .source import _date

SHEETS = {
    "현재고": {"site": ("입고지", "입고처", "공장", "창고"), "vendor": ("공급사", "업체명", "업체"),
             "item": ("품목·규격", "품목", "품명", "규격"), "unit": ("단위",), "date": ("기준일", "재고기준일"),
             "qty": ("현재고", "재고량", "재고"), "use": ("일평균사용량", "일사용량", "일일사용량"), "safe": ("안전재고",)},
    "일별사용계획": {"date": ("날짜", "일자"), "site": ("입고지", "입고처", "공장", "창고"), "vendor": ("공급사", "업체명", "업체"),
               "item": ("품목·규격", "품목", "품명", "규격"), "qty": ("사용량", "투입량")},
    "입고예정": {"bl": ("BL번호", "BL"), "site": ("입고지", "입고처", "공장", "창고"), "vendor": ("공급사", "업체명", "업체"),
             "item": ("품목·규격", "품목", "품명", "규격"), "qty": ("수량", "입고량"), "due": ("입고예정일", "예정일"),
             "done": ("입고완료",)},
    "휴일": {"date": ("날짜", "일자"), "site": ("입고지", "입고처", "공장", "창고")},
    "설정": {"name": ("항목",), "value": ("값",)},
}


def nfc(v):
    return unicodedata.normalize("NFC", str(v if v is not None else "")).strip()


def is_book(path):
    """맥은 한글 파일명을 풀어서(NFD) 저장하므로 맞춰서 비교한다."""
    return "재고" in nfc(path.name)


def number(v):
    """숫자가 아니면 None. 빈칸을 0으로 바꾸지 않는다."""
    if isinstance(v, bool) or v is None:
        return None
    if isinstance(v, (int, float)):
        return float(v)
    t = nfc(v).replace(",", "")
    return float(t) if re.fullmatch(r"-?\d+(\.\d+)?", t) else None


def _bl(v):
    return "".join(nfc(v).split()).upper()


def _table(ws, names):
    """처음 5행 안에서 머리글을 찾아 (행번호, 값 dict)를 돌려준다."""
    for top in range(1, min(ws.max_row, 5) + 1):
        col = {}
        for c in ws[top]:
            t = nfc(c.value).replace(" ", "").replace("\n", "").split("(")[0]
            for k, al in names.items():
                if t in al:
                    col.setdefault(k, c.column)
        if len(col) >= 2 or len(names) == len(col):
            for r in range(top + 1, ws.max_row + 1):
                row = {k: ws.cell(r, c).value for k, c in col.items()}
                if any(nfc(v) for v in row.values()):
                    yield r, row
            return


def shipments(path):
    """선적 엑셀(월별 시트)의 BL별 품목 수량. 입고량이 있으면 입고량, 없으면 발주량."""
    import openpyxl

    from .source import blocks
    out, seen = [], {}
    for ws in openpyxl.load_workbook(path, data_only=True).worksheets:
        for site, vendor, g in blocks(ws):
            bl = _bl(g("bl"))
            if not bl:
                continue
            got = number(g("got"))
            qty = got if got else number(g("qty"))
            row = {"bl": bl, "site": nfc(site), "vendor": nfc(vendor), "item": nfc(g("item")),
                   "qty": qty, "eta": _date(g("eta"))}
            # 같은 줄이 다음 달 시트로 이월돼 있으면 한 번만 센다
            key = (bl, row["site"], row["vendor"], row["item"], nfc(g("po")), qty)
            if seen.setdefault(key, ws.title) != ws.title:
                continue
            out.append(row)
    return out


def load(private: Path):
    """재고 파일이 없으면 None."""
    import openpyxl
    books = [p for p in sorted(private.glob("*.xlsx")) if not p.name.startswith("~$")]
    mine = [p for p in books if is_book(p)]
    if not mine:
        return None
    book = max(mine, key=lambda p: p.stat().st_mtime)
    bad = [f"재고 엑셀이 {len(mine)}개라 가장 최근에 저장한 {nfc(book.name)}만 사용"] if len(mine) > 1 else []
    wb = openpyxl.load_workbook(book, data_only=True)
    from . import stockform
    if stockform.find(wb):
        r = stockform.read(openpyxl.load_workbook(book), wb)
        return {**r, "bad": bad + r["bad"]}
    ws = {nfc(s.title).replace(" ", ""): s for s in wb.worksheets}
    if "현재고" not in ws:
        raise ValueError("재고 엑셀에 '현재고' 시트가 없습니다.")
    table = lambda n: _table(ws[n], SHEETS[n]) if n in ws else ()
    who = lambda r: {k: nfc(r.get(k)) for k in ("site", "vendor", "item")}

    stock, keys = [], set()
    for n, r in table("현재고"):
        row = {**who(r), "unit": nfc(r.get("unit")) or "kg", "date": _date(r.get("date")),
               "qty": number(r.get("qty")), "use": number(r.get("use")), "safe": number(r.get("safe"))}
        k = tuple(row[x].lower() for x in ("site", "vendor", "item"))
        why = ("품목 없음" if not row["item"] else "기준일 확인" if not row["date"] else
               "현재고 숫자 확인" if row["qty"] is None else "같은 품목이 중복" if k in keys else None)
        if why:
            bad.append(f"현재고 {n}행: {why}")
            continue
        if row["use"] is None:
            bad.append(f"현재고 {n}행: 일평균 사용량이 비어 있어 계획이 없는 날은 사용량 0으로 계산")
        keys.add(k)
        stock.append(row)
    if not stock:
        raise ValueError("'현재고' 시트에서 읽을 수 있는 품목이 없습니다. " + " / ".join(bad[:5]))

    plan = []
    for n, r in table("일별사용계획"):
        d, q = _date(r.get("date")), number(r.get("qty"))
        if d and q is not None:
            plan.append({**who(r), "date": d, "qty": q})
        else:
            bad.append(f"일별사용계획 {n}행: 날짜 또는 사용량 확인")

    books = [p for p in books if not is_book(p)]
    lines = shipments(books[0]) if len(books) == 1 else []
    extra, done = [], set()
    for n, r in table("입고예정"):
        bl, due, q = _bl(r.get("bl")), _date(r.get("due")), number(r.get("qty"))
        if nfc(r.get("done")).upper() in ("Y", "O", "완료"):
            if bl:
                done.add(bl)
        elif q is None or not (bl or due):
            bad.append(f"입고예정 {n}행: 수량과 BL번호(또는 입고예정일) 확인")
        else:
            extra.append({"bl": bl, **who(r), "qty": q, "eta": due})
    mine_bl = {x["bl"] for x in extra if x["bl"]}  # 직접 적은 BL이 선적 엑셀보다 우선
    for x in extra:
        if x["bl"] and not x["eta"]:
            x["eta"] = next((l["eta"] for l in lines if l["bl"] == x["bl"] and l["eta"]), None)
    lines = [l for l in lines if l["bl"] not in mine_bl] + extra
    lines = [l for l in lines if l["bl"] not in done or not l["bl"]]

    lead, work = {"": 3}, {"sat": False, "sun": False}
    for n, r in table("설정"):
        name, v = nfc(r.get("name")), r.get("value")
        if name.startswith("입고 소요일"):
            q = number(v)
            if q is None or q < 0:
                bad.append(f"설정 {n}행: 입고 소요일 숫자 확인")
            else:
                lead[name[len("입고 소요일"):].strip()] = int(q)
        elif name in ("토요일 가동", "일요일 가동"):
            work["sat" if name[0] == "토" else "sun"] = nfc(v).upper() == "Y"
    off = [{"date": _date(r.get("date")), "site": nfc(r.get("site"))} for _, r in table("휴일")]
    return {"stock": stock, "plan": plan, "lines": lines, "lead": lead, **work,
            "off": [o for o in off if o["date"]], "bad": bad}


def template(path, sites=("입고지1", "입고지2")):
    from datetime import date, timedelta

    import openpyxl
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter
    from openpyxl.worksheet.datavalidation import DataValidation
    t, d = date.today(), timedelta
    a, b = sites
    data = {
        "현재고": (["입고지", "공급사", "품목·규격", "단위", "기준일", "현재고", "일평균 사용량", "안전재고"], [
            [a, "예시 공급사", "예시 0.10x22.4", "kg", t, 12000, 450, 4000],
            [b, "예시 공급사", "예시 0.10x22.4", "kg", t, 8000, 300, 3000]]),
        "입고예정": (["BL번호", "입고지", "공급사", "품목·규격", "수량", "입고예정일", "입고완료"], [
            ["SSEXAMPLE001", a, "예시 공급사", "예시 0.10x22.4", 9000, None, None],
            [None, b, "예시 공급사", "예시 0.10x22.4", 6000, t + d(20), None]]),
        "일별사용계획": (["날짜", "입고지", "공급사", "품목·규격", "사용량"], [
            [t + d(3), a, "예시 공급사", "예시 0.10x22.4", 700]]),
        "휴일": (["날짜", "입고지"], []),
        "설정": (["항목", "값", "설명"], [
            ["입고 소요일", 3, "항구 도착 후 사용 가능해질 때까지의 일수 (기본값)"],
            [f"입고 소요일 {a}", 3, "입고지별로 다르면 여기에 적기"],
            [f"입고 소요일 {b}", 3, ""],
            ["토요일 가동", "N", "Y이면 토요일에도 사용량 차감"],
            ["일요일 가동", "N", "Y이면 일요일에도 사용량 차감"]]),
        "작성 방법": (["시트", "적는 내용"], [
            ["현재고", "필수. 기준일 마감 재고를 적습니다. 예시 행은 지우고 쓰세요. 기준일까지 들어온 물량은 현재고에 포함돼 있어야 합니다."],
            ["입고예정", "선적 엑셀을 함께 두면 BL별 수량은 거기서 읽으므로 비워도 됩니다. 여기에 적은 BL은 선적 엑셀보다 우선합니다."],
            ["입고예정", "BL이 없는 발주는 입고예정일(공장에 들어오는 날)을 적습니다. 이미 입고된 BL은 입고완료에 Y."],
            ["일별사용계획", "선택. 적은 날은 일평균 사용량 대신 이 값을 씁니다 (휴일 포함)."],
            ["휴일", "선택. 사용과 입고가 없는 날. 입고지를 비우면 모든 입고지에 적용합니다."],
            ["공통", "입고지·공급사·품목 이름은 선적 엑셀과 같아야 연결됩니다. 띄어쓰기와 대소문자는 달라도 됩니다."]]),
    }
    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    for name, (head, rows) in data.items():
        ws = wb.create_sheet(name)
        ws.append(head)
        for r in rows:
            ws.append(r)
        for i, h in enumerate(head, 1):
            c = ws.cell(1, i)
            c.font, c.fill = Font(bold=True, color="FFFFFF"), PatternFill("solid", fgColor="0B6477")
            c.alignment = Alignment(vertical="center")
            wide = {"설명": 52, "적는 내용": 100, "품목·규격": 26, "BL번호": 22, "항목": 24}.get(h, 16)
            ws.column_dimensions[get_column_letter(i)].width = wide
            for r in range(2, 502):
                if h in ("기준일", "날짜", "입고예정일"):
                    ws.cell(r, i).number_format = "yyyy-mm-dd"
                elif h in ("현재고", "일평균 사용량", "안전재고", "수량", "사용량"):
                    ws.cell(r, i).number_format = "#,##0"
            if h == "입고완료":
                dv = DataValidation(type="list", formula1='"Y"', allow_blank=True)
                ws.add_data_validation(dv)
                dv.add(f"{get_column_letter(i)}2:{get_column_letter(i)}501")
        ws.row_dimensions[1].height = 22
        ws.freeze_panes = "A2"
    wb.save(path)


if __name__ == "__main__":
    out = Path(sys.argv[1] if len(sys.argv) > 1 else "private/재고.xlsx")
    if out.exists():
        raise SystemExit(f"{out}이 이미 있습니다. 덮어쓰지 않았습니다.")
    template(out)
    print("양식을 만들었습니다:", out)
