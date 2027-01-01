"""'업체별 재고 + 세부스케줄' 양식을 그대로 읽는다. 셀 주소가 아니라 머리글로 위치를 찾는다."""
import re
from datetime import date, datetime, timedelta

from .inventory import _bl, nfc, number

key = lambda v: re.sub(r"\s", "", nfc(v))


def _day(v):
    return v.date() if isinstance(v, datetime) else v if isinstance(v, date) else None


def near(v, base):
    """'12/31'처럼 연도 없는 날짜는 시작일에 가장 가까운 해로 본다."""
    d = _day(v)
    if d:
        return d.isoformat()
    m = re.fullmatch(r"(\d{1,2})\s*/\s*(\d{1,2})", nfc(v))
    out = []
    for y in (base.year - 1, base.year, base.year + 1) if m else ():
        try:
            out.append(date(y, int(m[1]), int(m[2])))
        except ValueError:
            pass
    return min(out, key=lambda x: abs(x - base)).isoformat() if out else None


def find(wb):
    """(시트, 현재고 행). 이 양식이 아니면 None."""
    for ws in wb.worksheets:
        if ws.sheet_state == "visible" and any(key(c.value) == "공급업체" for c in ws["B"]):
            for c in ws["B"]:
                if key(c.value).startswith("현재고("):
                    return ws, c.row
    return None


def read(formulas, values):
    fs, top = find(formulas)
    ws, bad = values[fs.title], []
    unit = re.search(r"\((.+?)\)", nfc(ws.cell(top, 2).value))[1]
    rowof = lambda t: next((c.row for c in ws["B"] if key(c.value).startswith(t)), None)
    start = rowof("시작일")
    base = _day(ws.cell(start, 3).value) if start else None
    if not base:
        raise ValueError("재고 양식의 '시작일'을 읽을 수 없습니다.")
    m = re.search(r"(?:->|→)\s*(\S+)", nfc(ws["B1"].value))
    site = m[1] if m else ""
    item = nfc(fs.title).split()[0]

    # 업체와 현재고
    stock = {}
    for c in ws[top - 1][2:]:
        name = nfc(c.value)
        if name and name != "합계":
            q = number(ws.cell(top, c.column).value)
            if q is None:
                bad.append(f"{name}: 현재고가 비어 있어 제외")
                continue
            stock[name] = {"site": site, "vendor": name, "item": item, "unit": unit, "date": base.isoformat(),
                           "qty": q, "use": None, "safe": None, "month": {}}
    if not stock:
        raise ValueError("재고 양식에서 업체별 현재고를 읽을 수 없습니다.")

    # 업체별 월 일평균 사용량 시트
    for us in values.worksheets:
        if not key(us.title).endswith("일평균사용량"):
            continue
        name = next((n for n in stock if key(us.title).startswith(key(n))), None)
        head = next((c.row for c in us["B"] if key(c.value) == "월"), None)
        if not name or not head:
            continue
        col = {key(c.value): c.column for c in us[head]}
        rate = next((c for t, c in col.items() if t.startswith("일평균(" + key(unit))), None)
        for r in range(head + 1, us.max_row + 1):
            d, q = _day(us.cell(r, 2).value), number(us.cell(r, rate).value) if rate else None
            if d and q is not None:
                stock[name]["month"][d.strftime("%Y-%m")] = q
    for name, s in stock.items():
        if s["month"]:
            s["use"] = s["month"][max(s["month"])]
        else:
            bad.append(f"{name}: 월별 일평균 사용량 시트를 찾지 못해 사용량 0으로 계산")

    # 세부스케줄: 차수별 날짜 중 가장 뒤 차수가 최신
    head = rowof("공급업체")
    cols, group = {"etd": [], "eta": []}, None
    for c in range(2, ws.max_column + 1):
        t, sub = key(ws.cell(head, c).value), key(ws.cell(head + 1, c).value)
        if t:
            group = {"ETD": "etd", "도착(ETA)": "eta"}.get(t)
            if t.startswith("PO"):
                cols["po"] = c
            elif t == "수량":
                cols["qty"] = c
        if group and re.fullmatch(r"\d차", sub):
            cols[group].append(c)
        if "BL번호" in (t, sub):
            cols["bl"] = c
    missing = [n for k, n in (("po", "PO.No"), ("qty", "수량"), ("eta", "도착 (ETA)")) if not cols.get(k)]
    if missing:
        raise ValueError("세부스케줄에서 열을 찾지 못했습니다: " + ", ".join(missing))

    # 일자별 표: 입고 칸이 가리키는 스케줄 행과 직접 적은 사용량
    from openpyxl.utils import get_column_letter
    planned, plan, days, q_col = {}, [], {}, get_column_letter(cols["qty"])
    for r in range(top + 1, head):
        dates = {c.column: _day(c.value) for c in ws[r] if _day(c.value)}
        if len(dates) >= 7:
            days = dates
            continue
        label = nfc(ws.cell(r, 2).value)
        name = next((n for n in stock if key(label) in (key(n), "사용량-" + key(n))), None)
        for c, d in days.items() if name else ():
            v = fs.cell(r, c).value
            if label == name:
                if isinstance(v, str) and v.startswith("="):
                    for n in re.findall(rf"(?<![A-Z!$]){q_col}(\d+)", v):
                        planned[int(n)] = d.isoformat()
                elif number(v):
                    bad.append(f"{name} {d:%m/%d}: 숫자로 적은 입고 {number(v):g}{unit}은 제외 (세부스케줄에 적은 것만 계산)")
            elif number(v):
                plan.append({"site": site, "vendor": name, "item": item, "date": d.isoformat(), "qty": number(v)})

    lines, vendor = [], ""
    for r in range(head + 2, ws.max_row + 1):
        vendor = nfc(ws.cell(r, 2).value) or vendor
        po, qty = nfc(ws.cell(r, cols["po"]).value), number(ws.cell(r, cols["qty"]).value)
        year = re.match(r"(20\d\d)-", po)
        if not po or qty is None or year and int(year[1]) < base.year - 1:
            continue
        last = lambda k: next((d for d in (near(ws.cell(r, c).value, base) for c in reversed(cols[k])) if d), None)
        lines.append({"bl": _bl(ws.cell(r, cols["bl"]).value) if "bl" in cols else "", "po": po, "site": site,
                      "vendor": vendor, "item": item, "qty": qty, "etd": last("etd"), "eta": last("eta"),
                      "plan": planned.get(r)})

    off = []
    for row in ws.iter_rows(min_row=1, max_row=top):
        at = next((c.column for c in row if key(c.value) == "휴무일"), None)
        if at:
            off = [{"date": _day(c.value).isoformat(), "site": ""} for c in row if c.column > at and _day(c.value)]
    return {"stock": list(stock.values()), "plan": plan, "lines": lines, "lead": {"": 3}, "sat": True, "sun": False,
            "off": off, "bad": bad}
