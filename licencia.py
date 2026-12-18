"""
Licencias de BateryPeek Premium.

Una clave es un texto firmado con Ed25519:  BPEEK-<datos>.<firma>
La app solo trae la clave PUBLICA (PUBLIC_KEY_HEX): sirve para comprobar firmas pero no para crear claves.
La clave privada queda solo en tu PC (herramientas/clave_privada.txt, que no se sube a GitHub).

Sin dependencias: la verificacion Ed25519 esta escrita en Python puro (RFC 8032).
Limite honesto: es una comprobacion sin internet. Una clave se puede compartir y alguien con ganas puede
modificar el programa; sirve para el uso normal, no es una proteccion a prueba de todo.
"""
import base64
import hashlib
import json
import time
import uuid

# La completa herramientas/crear_claves.py (pega aca tu clave publica).
PUBLIC_KEY_HEX = "cb0b7520f9d65bee3befe35f7167b309473e41ce706ea2e8b23041c56ed0fbac"

PREFIX = "BPEEK-"

# ---------------------------------------------------------------- Ed25519 (RFC 8032, solo verificar)

_P = 2 ** 255 - 19
_Q = 2 ** 252 + 27742317777372353535851937790883648493
_D = -121665 * pow(121666, _P - 2, _P) % _P
_SQRT_M1 = pow(2, (_P - 1) // 4, _P)


def _recover_x(y, sign):
    if y >= _P:
        return None
    x2 = (y * y - 1) * pow(_D * y * y + 1, _P - 2, _P) % _P
    if x2 == 0:
        return None if sign else 0
    x = pow(x2, (_P + 3) // 8, _P)
    if (x * x - x2) % _P != 0:
        x = x * _SQRT_M1 % _P
    if (x * x - x2) % _P != 0:
        return None
    if (x & 1) != sign:
        x = _P - x
    return x


def _add(a, b):
    A = (a[1] - a[0]) * (b[1] - b[0]) % _P
    B = (a[1] + a[0]) * (b[1] + b[0]) % _P
    C = 2 * a[3] * b[3] * _D % _P
    D = 2 * a[2] * b[2] % _P
    E, F, G, H = B - A, D - C, D + C, B + A
    return (E * F % _P, G * H % _P, F * G % _P, E * H % _P)


def _mul(s, pt):
    q = (0, 1, 1, 0)
    while s > 0:
        if s & 1:
            q = _add(q, pt)
        pt = _add(pt, pt)
        s >>= 1
    return q


def _equal(a, b):
    return (a[0] * b[2] - b[0] * a[2]) % _P == 0 and (a[1] * b[2] - b[1] * a[2]) % _P == 0


def _decompress(s):
    if len(s) != 32:
        return None
    y = int.from_bytes(s, "little")
    sign = y >> 255
    y &= (1 << 255) - 1
    x = _recover_x(y, sign)
    if x is None:
        return None
    return (x, y, 1, x * y % _P)


_GY = 4 * pow(5, _P - 2, _P) % _P
_GX = _recover_x(_GY, 0)
_G = (_GX, _GY, 1, _GX * _GY % _P)


def ed25519_verify(public, msg, sig):
    try:
        if len(public) != 32 or len(sig) != 64:
            return False
        A = _decompress(public)
        R = _decompress(sig[:32])
        if A is None or R is None:
            return False
        s = int.from_bytes(sig[32:], "little")
        if s >= _Q:
            return False
        h = int.from_bytes(hashlib.sha512(sig[:32] + public + msg).digest(), "little") % _Q
        return _equal(_mul(s, _G), _add(R, _mul(h, A)))
    except Exception:
        return False


def _compress(pt):
    z = pow(pt[2], _P - 2, _P)
    x, y = pt[0] * z % _P, pt[1] * z % _P
    return (y | ((x & 1) << 255)).to_bytes(32, "little")


def _expandir(seed):
    h = hashlib.sha512(seed).digest()
    a = int.from_bytes(h[:32], "little") & ((1 << 254) - 8) | (1 << 254)
    return a, h[32:]


def publica_de(seed):
    return _compress(_mul(_expandir(seed)[0], _G))


def firmar(seed, msg):
    a, prefijo = _expandir(seed)
    A = publica_de(seed)
    r = int.from_bytes(hashlib.sha512(prefijo + msg).digest(), "little") % _Q
    R = _compress(_mul(r, _G))
    k = int.from_bytes(hashlib.sha512(R + A + msg).digest(), "little") % _Q
    return R + ((r + k * a) % _Q).to_bytes(32, "little")


# ---------------------------------------------------------------- código de esta PC

def pc_id():
    """Código corto y estable de esta PC (cambia si se reinstala Windows)."""
    base = ""
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Cryptography", 0,
                            winreg.KEY_READ | winreg.KEY_WOW64_64KEY) as k:
            base = winreg.QueryValueEx(k, "MachineGuid")[0]
    except Exception:
        base = str(uuid.getnode())
    h = hashlib.sha256(("BateryPeek:" + base).encode()).hexdigest()[:12].upper()
    return "-".join(h[i:i + 4] for i in range(0, 12, 4))


def crear_clave(seed, nombre, pc, dias=None):
    datos = {"p": "premium", "n": nombre, "pc": pc.strip().upper(), "id": uuid.uuid4().hex[:8]}
    if dias:
        datos["x"] = int(time.time()) + int(dias) * 86400
    msg = json.dumps(datos, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    b64 = lambda b: base64.urlsafe_b64encode(b).decode().rstrip("=")
    return f"{PREFIX}{b64(msg)}.{b64(firmar(seed, msg))}"


# ---------------------------------------------------------------- claves

def configured():
    """False si esta compilacion todavia no tiene clave publica (no se pueden activar licencias)."""
    return len(PUBLIC_KEY_HEX.strip()) == 64


def _b64d(s):
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def check(key, now=None):
    """Devuelve (ok, info_o_motivo). info = {'nombre': ..., 'vence': unix o None}.
    motivo: 'sin_config' | 'formato' | 'firma' | 'otra_pc' | 'vencida'."""
    if not configured():
        return False, "sin_config"
    try:
        key = "".join(str(key).split())
        if not key.startswith(PREFIX) or "." not in key:
            return False, "formato"
        data_b64, sig_b64 = key[len(PREFIX):].split(".", 1)
        data, sig = _b64d(data_b64), _b64d(sig_b64)
    except Exception:
        return False, "formato"
    if not ed25519_verify(bytes.fromhex(PUBLIC_KEY_HEX.strip()), data, sig):
        return False, "firma"
    try:
        d = json.loads(data.decode("utf-8"))
        if d.get("p") != "premium":
            return False, "formato"
        exp = d.get("x")
        exp = int(exp) if exp else None
        name = str(d.get("n") or "")
        pc = str(d.get("pc") or "")
    except Exception:
        return False, "formato"
    if pc and pc != pc_id():
        return False, "otra_pc"
    if exp is not None and (now if now is not None else time.time()) > exp:
        return False, "vencida"
    return True, {"nombre": name, "vence": exp}
