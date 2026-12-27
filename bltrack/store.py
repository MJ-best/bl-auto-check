"""이전 결과와 비교해 변동 이력을 쌓고, 대시보드용으로 암호화한다."""
import base64
import json
import os

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.hashes import SHA256
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC

ROUNDS = 600_000


def merge(old, info, found, now):
    """found=None이면 조회 실패: 이전 값을 그대로 둔다."""
    row = {**(old or {"history": []}), **info}
    if found is None:
        return row
    first = not row.get("checked")
    for f in ("etd", "eta", "ata"):
        new, prev = found[f], row.get(f)
        if not new:           # 빈 값으로 기존 날짜를 지우지 않는다
            continue
        # 첫 조회는 엑셀에 적혀 있던 날짜와 비교한다
        base = row.get("sheet_" + f) if first else prev
        if new != base and (base or f == "ata" or not first):
            row["history"] = row["history"] + [
                {"at": now, "field": f, "from": base, "to": new, "src": "sheet" if first and base else "site"}]
        row[f] = new
    row.update({k: v for k, v in found.items() if k not in ("etd", "eta", "ata")})
    row.update(checked=now, error=None)
    return row


def decrypt(box, password):
    """비밀번호가 다르거나 파일이 변조됐으면 InvalidTag 예외."""
    d = lambda k: base64.b64decode(box[k])
    key = PBKDF2HMAC(SHA256(), 32, d("salt"), ROUNDS).derive(password.encode())
    return json.loads(AESGCM(key).decrypt(d("iv"), d("data"), None))


def encrypt(obj, password):
    salt, iv = os.urandom(16), os.urandom(12)
    key = PBKDF2HMAC(SHA256(), 32, salt, ROUNDS).derive(password.encode())
    ct = AESGCM(key).encrypt(iv, json.dumps(obj, ensure_ascii=False).encode(), None)
    b = lambda x: base64.b64encode(x).decode()
    return {"v": 1, "rounds": ROUNDS, "salt": b(salt), "iv": b(iv), "data": b(ct)}
