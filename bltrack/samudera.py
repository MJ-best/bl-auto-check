"""Samudera 조회 페이지가 쓰는 JSON을 읽어 ETD/ETA/ATA로 정리한다."""
import re
from datetime import datetime
from urllib.parse import quote

BASE = "https://ssl-cts.samudera.id:3000"

# 조회 페이지와 같은 규칙: 선적항 코드 -> BL 발행 사무소 코드
OFFICE = dict(p.split(":") for p in (
    "EGALY:EGSOK INMUN:INGIN INHZA:INBOM INHAL:INCCU INIXY:INGIN PHCEB:PHMNL VNVIC:VNHCM "
    "VNHPP:VNHCM EGAIS:EGSOK TRISK:TRMER INGGV:INMAA VNPAP:VNHCM CNNSA:CNCAN IDBDO:IDJKT "
    "CNZJG:CNSHA JOAQB:JOAQJ IDBUR:IDBTM CNSHK:CNSZX INDEL:INBOM BDDAC:BDCGP INBMC:INBOM "
    "INGTI:INBOM INICT:INBOM INIGT:INBOM INNSA:INBOM INNSF:INBOM INNSH:INBOM INKAT:INMAA "
    "MYWSP:MYPKG PHDVO:PHMNL PHGES:PHMNL PHMNN:PHMNL PHSFS:PHMNL PKBQM:PKKHI THBMT:THBKK "
    "THECT:THBKK THLCH:THBKK THPAT:THBKK THSGK:THSGZ VNCLI:VNHCM VNPHG:VNHCM MMMI5:MMRGN "
    "MMMI9:MMRGN MMAWP:MMRGN MMRGN:MMYGN IDUTE:IDJKT").split())


class LookupFailed(Exception):
    """이 BL만 실패. 다음 BL은 계속 조회한다."""


class Blocked(Exception):
    """사이트가 자동 접속을 막음. 우회하지 않고 전체 조회를 멈춘다."""


def _s(v):
    return str(v or "").strip()


def to_date(v):
    """'YYYY-MM-DD HH:mm:ss', 'DD-MMM-YYYY HH:mm:ss' 등 -> 'YYYY-MM-DD'. 모르면 None."""
    v = _s(v)
    for pat, fmts in (
        (r"\d{4}[-/]\d{1,2}[-/]\d{1,2}", ("%Y-%m-%d",)),
        (r"\d{1,2}[- /][A-Za-z]{3}[- /]\d{4}", ("%d-%b-%Y",)),
        (r"\d{1,2}[-/]\d{1,2}[-/]\d{4}", ("%d-%m-%Y",)),
        (r"\d{8}(?!\d)", ("%Y%m%d",)),
    ):
        m = re.match(pat, v)
        if m:
            text = re.sub(r"[ /]", "-", m.group())
            for f in fmts:
                try:
                    d = datetime.strptime(text, f)
                except ValueError:
                    continue
                return d.strftime("%Y-%m-%d") if d.year > 2000 else None
    return None


def _norm(v):
    return re.sub(r"[^A-Z]", "", _s(v).upper())


def _same_port(location, name, code):
    a, b = _norm(location), _norm(name)
    return bool(a) and (a == _norm(code) or bool(b) and (a in b or b in a))


def _call(details, port):
    return next((d for d in details or [] if _s(d.get("portOfCall")) == port), {})


def lookup(bl, get):
    """get(path) -> dict. 네트워크와 분리해 두어 테스트할 수 있다."""
    bl = bl.strip().upper()
    res = get(f"/api/byBlNumber?byBlNumber={quote(bl)}")
    data = res.get("data") or {}
    h = data.get("header") or {}
    if not res.get("ok") or not h:
        msg = _s(res.get("message"))
        # 사이트는 없는 번호와 서버 장애에 같은 응답을 준다
        raise LookupFailed(f"조회 결과 없음 (번호 오류 또는 Samudera 서버 오류{': ' + msg if msg else ''})")

    pol, pod = _s(h.get("portOfLoadCode")), _s(h.get("portOfDischargeCode"))
    pot, pot_name = _s(h.get("portOfTransshipmentCode")), _s(h.get("portOfTransshipment"))
    warnings = []
    vessel, voyage = _s(h.get("vesselName")), _s(h.get("voyageNo"))
    eta = to_date(h.get("podETA"))

    # 컨테이너별 실제 이동 기록
    boxes = sorted({_s(d.get("containerNumber")) for d in data.get("details") or []} - {""})
    events = []
    for box in boxes:
        try:
            r = get(f"/api/svmByBlnoAndContainer?blNo={quote(bl)}&containerNo={quote(box)}")
            rows = (r.get("data") or {}).get("FUNRESPONSE") or []
        except LookupFailed as e:
            warnings.append(f"{box} 이동 기록 조회 실패: {e}")
            continue
        for e in rows:
            if not e.get("movementStatus"):
                continue
            d = to_date(e.get("dateAndTimeString"))
            if not d:
                warnings.append(f"날짜 형식 확인 필요: {_s(e.get('dateAndTimeString'))}")
            events.append({"box": box, "date": d, "code": _s(e["movementStatus"]).upper(),
                           "place": _s(e.get("Location")), "text": _s(e.get("description")), "raw": e})

    # 환적이면 첫 구간이 아니라 연결 선박의 도착일을 쓴다 (조회 페이지와 동일)
    if pot or pot_name:
        eta = None
        office = _s(h.get("blOfficeCode")) or OFFICE.get(pol, pol)
        try:
            r = get(f"/api/getBLDetails?blNo={quote(bl)}&officeCode={quote(office)}")
            d = (r.get("data") or {}).get("data") or {}
            if d.get("blNextVesselCode") and d.get("blNextVesselVoyage"):
                sched = (d.get("connectingSchedule") or {}).get("details")
                eta = to_date(_call(sched, pod).get("arrivalDate"))
                vessel, voyage = _s(d.get("blNextVesselName")), _s(d["blNextVesselVoyage"])
        except LookupFailed as e:
            warnings.append(f"환적 일정 조회 실패: {e}")
        for e in events:
            raw = e["raw"]
            if e["code"] in ("TLDF", "TLDE") and _s(raw.get("VesselCode")) and _s(raw.get("GlossyVoy")):
                bound = _s(raw.get("GlossyBound"))
                v = _s(raw["GlossyVoy"]) + (bound if bound != "0" else "")
                try:
                    r = get(f"/api/getSchedule?vesselCode={quote(_s(raw['VesselCode']))}"
                            f"&voyage={quote(v)}&port={quote(_s(raw.get('PortofTransshipment')) or pot or 'SGSIN')}")
                    new = to_date(_call((r.get("data") or {}).get("details"), pod).get("arrivalDate"))
                    if new:
                        eta, vessel, voyage = new, _s(raw.get("VesselName")) or vessel, v
                except LookupFailed as err:
                    warnings.append(f"환적선 일정 조회 실패: {err}")
                break

    # ATA: 도착항에서 컨테이너가 내려진(DCH) 첫 날짜. 예정일은 절대 쓰지 않는다.
    landed = [e for e in events if e["code"].startswith("DCH") and e["date"]
              and _same_port(e["place"], h.get("portOfDischarge"), pod)]
    return {
        "etd": to_date(h.get("polETD")), "eta": eta,
        "ata": min((e["date"] for e in landed), default=None),
        "pol": _s(h.get("portOfLoad")), "pot": pot_name, "pod": _s(h.get("portOfDischarge")),
        "vessel": f"{vessel} {voyage}".strip(),
        "boxes": len(boxes), "landed": len({e["box"] for e in landed}),
        "events": [{k: e[k] for k in ("date", "code", "place", "text", "box")}
                   for e in sorted(events, key=lambda e: e["date"] or "")],
        "warnings": sorted(set(warnings)),
    }
