"""private/ 안의 엑셀(읽기 전용)이나 bls.csv에서 BL 읽기. 없어도 된다 (대시보드에서 추가)."""
import csv
from datetime import date, datetime
from pathlib import Path


def _date(v):
    if isinstance(v, (datetime, date)):
        return v.strftime("%Y-%m-%d")
    v = str(v or "").strip()[:10]
    try:
        return datetime.strptime(v, "%Y-%m-%d").strftime("%Y-%m-%d")
    except ValueError:
        return None


def _add(out, bl, **f):
    bl = "".join(str(bl or "").split()).upper()
    if not bl:
        return
    row = out.setdefault(bl, {"bl": bl, "vendor": "", "item": "", "po": "", "site": "",
                              "sheet_etd": None, "sheet_eta": None})
    for k, v in f.items():
        if k.startswith("sheet_"):
            row[k] = row[k] or _date(v)
        else:
            v = str(v or "").strip()
            if v and v not in row[k].split(", "):
                row[k] = ", ".join(x for x in (row[k], v) if x)


def read_csv(path):
    out = {}
    with open(path, encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            _add(out, r.get("bl"), vendor=r.get("vendor"), item=r.get("item"), po=r.get("po"),
                 site=r.get("site"), sheet_etd=r.get("etd"), sheet_eta=r.get("eta"))
    return out


def blocks(ws):
    """2행 머리글에서 표를 찾아 데이터 행마다 (입고지, 업체, 값 읽기 함수)를 돌려준다. 표가 좌우로 여러 개 있어도 된다."""
    head = {c.column: str(c.value or "").replace("\n", "").replace(" ", "").upper() for c in ws[2]}
    starts = [c for c, t in head.items() if t == "업체명"]
    for i, start in enumerate(starts):
        end = starts[i + 1] if i + 1 < len(starts) else ws.max_column + 1
        col = {}
        for c in range(start, end):
            t = head.get(c, "")
            key = ("bl" if t.startswith("BL") else "etd" if t == "ETD" else "eta" if t == "ETA"
                   else "item" if t == "품목" else "po" if t.startswith("PO") else "qty" if t.startswith("발주량")
                   else "got" if t.startswith("입고량") else None)
            if key:
                col.setdefault(key, c)
        if "bl" not in col:
            continue
        site = next((ws.cell(1, c).value for c in range(start, end) if ws.cell(1, c).value), "")
        vendor = ""
        for r in range(3, ws.max_row + 1):
            vendor = ws.cell(r, start).value or vendor
            yield site, vendor, lambda k, r=r, col=col: ws.cell(r, col[k]).value if k in col else None


def read_xlsx(path):
    """2행 머리글에 'BL'이 있는 시트를 모두 읽는다."""
    import openpyxl
    out = {}
    for ws in openpyxl.load_workbook(path, data_only=True).worksheets:
        for site, vendor, g in blocks(ws):
            _add(out, g("bl"), vendor=vendor, item=g("item"), po=g("po"), site=site,
                 sheet_etd=g("etd"), sheet_eta=g("eta"))
    return out


def load(private: Path):
    from .inventory import is_book
    books = [p for p in sorted(private.glob("*.xlsx")) if not p.name.startswith("~$") and not is_book(p)]
    if len(books) > 1:
        raise SystemExit("private 폴더에 선적 엑셀이 여러 개 있습니다. 하나만 남겨 주세요.")
    if books:
        return read_xlsx(books[0])
    if (private / "bls.csv").exists():
        return read_csv(private / "bls.csv")
    return {}


def add_web(rows, web):
    """대시보드에서 추가한 BL을 합친다."""
    for bl, r in (web.get("rows") or {}).items():
        known = bl in rows
        _add(rows, bl, vendor=r.get("vendor"))
        if not known:
            rows[bl]["web"] = True
    return rows


def add_inventory(rows, inv):
    """재고 엑셀의 입고예정에만 적힌 BL도 조회한다."""
    for l in inv["lines"]:
        if l["bl"] and l["bl"] not in rows:
            _add(rows, l["bl"], vendor=l["vendor"], item=l["item"], site=l["site"], po=l.get("po"),
                 sheet_etd=l.get("etd"), sheet_eta=l["eta"])
    return rows
