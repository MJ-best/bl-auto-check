"""python -m unittest discover tests  — 응답은 모두 가짜 데이터다."""
import tempfile
import unittest
from pathlib import Path

import openpyxl

from bltrack import inventory, samudera, source, store

H = {"portOfLoad": "ALPHA", "portOfLoadCode": "AAAAA", "portOfDischarge": "BUSAN, KOREA",
     "portOfDischargeCode": "KRPUS", "portOfTransshipment": "", "portOfTransshipmentCode": "",
     "polETD": "2026-12-01 10:00:00", "podETA": "2026-12-20 10:00:00", "vesselName": "V", "voyageNo": "1"}


def fake(header, events=(), sched=None, connect=None):
    def get(path):
        if "byBlNumber" in path:
            return {"ok": True, "data": {"header": header, "details": [{"containerNumber": "BOX1 "}]}}
        if "svmBy" in path:
            return {"data": {"FUNRESPONSE": list(events) or [{"response": "none"}]}}
        if "getBLDetails" in path:
            return {"ok": True, "data": {"data": connect or {}}}
        if "getSchedule" in path:
            return {"ok": True, "data": {"details": sched or []}}
        raise AssertionError(path)
    return get


def ev(code, place, when, **k):
    return {"movementStatus": code, "Location": place, "dateAndTimeString": when, **k}


class T(unittest.TestCase):
    def test_dates(self):
        for v in ("2026-12-05 01:00:00", "05-Dec-2026 01:00:00", "05-DEC-2026", "05/12/2026 01:00", "20261205"):
            self.assertEqual(samudera.to_date(v), "2026-12-05", v)
        for v in ("", None, "TBA", "1900-01-01 00:00:00", "99-99-2026"):
            self.assertIsNone(samudera.to_date(v))

    def test_direct(self):
        r = samudera.lookup("ss1", fake(H, [ev("LODF", "ALPHA", "01-Dec-2026")]))
        self.assertEqual((r["etd"], r["eta"], r["ata"]), ("2026-12-01", "2026-12-20", None))
        r = samudera.lookup("ss1", fake(H, [ev("DCHF", "BUSAN", "21-Dec-2026 05:00:00")]))
        self.assertEqual((r["ata"], r["landed"]), ("2026-12-21", 1))

    def test_transshipment(self):
        h = {**H, "portOfTransshipment": "SINGAPORE", "portOfTransshipmentCode": "SGSIN"}
        c = {"blNextVesselCode": "X", "blNextVesselVoyage": "2", "blNextVesselName": "NEXT",
             "connectingSchedule": {"details": [{"portOfCall": "KRPUS", "arrivalDate": "25-Dec-2026 00:00:00"}]}}
        # 환적항에서 내린 것은 ATA가 아니다. 첫 구간 ETA(podETA)도 쓰지 않는다.
        r = samudera.lookup("ss1", fake(h, [ev("DCHF", "SINGAPORE", "10-Dec-2026")], connect=c))
        self.assertEqual((r["eta"], r["ata"], r["vessel"]), ("2026-12-25", None, "NEXT 2"))
        self.assertIsNone(samudera.lookup("ss1", fake(h))["eta"])
        t = ev("TLDF", "SINGAPORE", "12-Dec-2026", VesselCode="Y", VesselName="REAL", GlossyVoy="3", GlossyBound="E")
        r = samudera.lookup("ss1", fake(h, [t], [{"portOfCall": "KRPUS", "arrivalDate": "28-Dec-2026"}], c))
        self.assertEqual((r["eta"], r["vessel"]), ("2026-12-28", "REAL 3E"))

    def test_not_found(self):
        with self.assertRaises(samudera.LookupFailed):
            samudera.lookup("x", lambda p: {"ok": False, "message": "no"})

    def test_changes(self):
        f = lambda **k: {"etd": "2026-12-01", "eta": "2026-12-20", "ata": None, **k}
        a = store.merge(None, {"bl": "S", "sheet_eta": "2026-12-18"}, f(), "t1")
        self.assertEqual([(h["field"], h["from"], h["src"]) for h in a["history"]], [("eta", "2026-12-18", "sheet")])
        self.assertEqual(len(store.merge(a, {}, f(), "t2")["history"]), 1)
        b = store.merge(a, {}, f(eta="2026-12-25"), "t2")
        self.assertEqual(b["history"][-1]["from"], "2026-12-20")
        c = store.merge(b, {}, f(eta=None), "t3")
        self.assertEqual((c["eta"], len(c["history"])), ("2026-12-25", 2))
        self.assertEqual(store.merge(b, {}, None, "t3")["eta"], "2026-12-25")

    def test_web_list(self):
        box = store.encrypt({"rows": {"SS9": {"vendor": "V"}, "SS1": {"vendor": ""}}}, "pw")
        rows = source.add_web({"SS1": {"bl": "SS1", "vendor": "X"}}, store.decrypt(box, "pw"))
        self.assertEqual((rows["SS9"]["web"], rows["SS9"]["vendor"], rows["SS1"].get("web")), (True, "V", None))
        with self.assertRaises(Exception):
            store.decrypt(box, "other")

    def test_excel(self):
        wb = openpyxl.Workbook()
        ws = wb.active
        ws["B1"], ws["Q1"] = "가", "나"
        for start in (2, 17):
            for i, t in enumerate(["업체명", "품목", "PO", "SAP PO번호", "BL 번호", "발주량", "입고량", "입고예정", "발주일", "ETD", "ETA"]):
                ws.cell(2, start + i, t)
        ws["B3"], ws["F3"], ws["F4"], ws["U3"] = "업체1", "SS001", " ss002 ", "SS001"
        ws["K3"] = __import__("datetime").datetime(2026, 12, 1)
        with tempfile.TemporaryDirectory() as d:
            wb.save(Path(d) / "a.xlsx")
            r = source.load(Path(d))
        self.assertEqual(set(r), {"SS001", "SS002"})
        self.assertEqual((r["SS002"]["vendor"], r["SS001"]["site"], r["SS001"]["sheet_etd"]), ("업체1", "가, 나", "2026-12-01"))

    def test_inventory(self):
        dt = __import__("datetime").datetime
        ship = openpyxl.Workbook()
        for n, ws in enumerate((ship.active, ship.create_sheet("다음달"))):
            ws["B1"] = "가"
            for i, t in enumerate(["업체명", "품목", "PO", "BL 번호", "발주량", "입고량", "ETA"]):
                ws.cell(2, 2 + i, t)
            for c, v in enumerate(["업체1", "P 1", "A", "SS001", 1000, 900, dt(2026, 12, 1)]):
                ws.cell(3, 2 + c, v)  # 두 시트에 같은 줄 → 한 번만
        ship.active.append([None, None, "P 2", "B", "MSC7", 500, None, dt(2026, 12, 5)])
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            ship.save(d / "a.xlsx")
            self.assertIsNone(inventory.load(d))
            book = d / __import__("unicodedata").normalize("NFD", "재고.xlsx")
            inventory.template(book, ("가", "나"))
            wb = openpyxl.load_workbook(book)
            wb["현재고"].append(["가", "업체1", "P3", "kg", dt(2026, 12, 1), "모름", 1, 1])
            wb.save(book)
            r = inventory.load(d)
            self.assertEqual(set(source.load(d)), {"SS001", "MSC7"})  # 재고 파일은 선적 엑셀로 읽지 않는다
            self.assertIn("SSEXAMPLE001", source.add_inventory(source.load(d), r))
        got = [(l["bl"], l["item"], l["qty"]) for l in r["lines"]]
        self.assertEqual(got[:2], [("SS001", "P 1", 900), ("MSC7", "P 2", 500)])
        self.assertEqual((len(got), len(r["stock"]), r["lead"]["가"], r["sat"]), (4, 2, 3, False))
        self.assertTrue(any("현재고 숫자" in b for b in r["bad"]))

    def test_stock_form(self):
        from datetime import datetime, timedelta

        from bltrack import stockform
        d = datetime(2026, 12, 22)
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = "ST 재고 (업체별)"
        put = lambda **k: [ws.__setitem__(a, v) for a, v in k.items()]
        put(B1="출발지 -> 공장1 현황", B4="시작일", C4=d, T4="휴무일", U4=datetime(2027, 1, 1), C5="업체1", G5="업체2",
            K5="합계", B6="현재고 (톤)", C6=100.5, G6=20, B10="구분", B13="업체1", B14="사용량 - 업체1", D14=9, E14=0,
            B30="공급업체", C30="PO.No", E30="수량", H30="ETD", AB30="도착 (ETA)", H31="1차", I31="2차", AB31="1차",
            AC31="2차", AG31="BL번호", AK31="구분", B32="업체1", C32="2026-09A", E32=40, H32="12/13", AB32="12/31",
            AC32="1/2", AG32="SS0001", C33="2026-10A", E33=30, AB33="12/20", B34="업체2", C34="2021-01", E34=5, AB34="1/1")
        for i in range(12):
            ws.cell(11, 3 + i, d + timedelta(i))
        ws["F13"], ws["G13"] = "=E32+E33", 7
        u = wb.create_sheet("업체1 ST 일평균 사용량")
        u["B12"], u["G12"], u["B13"], u["G13"] = "월", "일평균 (톤/근무일)", datetime(2027, 1, 1), 8.04
        self.assertIsNone(stockform.find(openpyxl.Workbook()))
        r = stockform.read(wb, wb)
        a, b = r["lines"]
        self.assertEqual((a["bl"], a["eta"], a["etd"], a["plan"]), ("SS0001", "2027-01-02", "2026-12-13", "2026-12-25"))
        self.assertEqual((b["bl"], b["po"], b["eta"], b["plan"]), ("", "2026-10A", "2026-12-20", "2026-12-25"))
        self.assertEqual([(s["vendor"], s["qty"], s["unit"], s["site"]) for s in r["stock"]],
                         [("업체1", 100.5, "톤", "공장1"), ("업체2", 20, "톤", "공장1")])
        self.assertEqual((r["stock"][0]["month"], r["off"][0]["date"]), ({"2027-01": 8.04}, "2027-01-01"))
        self.assertEqual([(p["date"], p["qty"]) for p in r["plan"]], [("2026-12-23", 9)])
        self.assertEqual(len(r["bad"]), 2)  # 숫자로 적은 입고, 업체2 사용량 시트 없음

    def test_daily_slot(self):
        from datetime import datetime

        from bltrack.__main__ import last_slot
        self.assertEqual(last_slot(datetime(2027, 1, 2, 9, 5)), "2027-01-02 07:00")
        self.assertEqual(last_slot(datetime(2027, 1, 2, 6, 59)), "2027-01-01 07:00")


if __name__ == "__main__":
    unittest.main()
