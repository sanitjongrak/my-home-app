# auth.py — PIN hashing + signed session cookie + role helpers (NATU-3 style)
import os, hashlib, hmac, secrets
from itsdangerous import URLSafeSerializer
SECRET = os.environ.get("SECRET_KEY", "myhome-dev-secret-change-me")
COOKIE = "myhome_session"
MAXAGE = 60*60*24*30
_signer = URLSafeSerializer(SECRET, salt="auth")

def hash_pin(pin: str) -> str:
    salt = secrets.token_hex(8)
    dk = hashlib.pbkdf2_hmac("sha256", pin.encode(), salt.encode(), 100_000)
    return f"pbkdf2$100000${salt}${dk.hex()}"

def verify_pin(pin: str, stored: str) -> bool:
    try:
        _algo, it, salt, h = stored.split("$")
        dk = hashlib.pbkdf2_hmac("sha256", pin.encode(), salt.encode(), int(it))
        return hmac.compare_digest(dk.hex(), h)
    except Exception:
        return False

def set_session(resp, uid: int, act: int = None):
    data = {"uid": uid}
    if act: data["act"] = act
    resp.set_cookie(COOKIE, _signer.dumps(data), max_age=MAXAGE, httponly=True, samesite="lax", path="/")

def clear_session(resp):
    resp.delete_cookie(COOKIE, path="/")

def _read(request):
    c = request.cookies.get(COOKIE)
    if not c: return None
    try: return _signer.loads(c)
    except Exception: return None

def real_uid(request):
    d = _read(request); return d.get("uid") if d else None

def acting_uid(request):
    d = _read(request)
    if not d: return None
    return d.get("act") or d.get("uid")
