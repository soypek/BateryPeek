"""Batería de joysticks: Xbox (XInput) y PlayStation (DualShock 4 y DualSense).

Solo lee; no le cambia ninguna configuración al control.
"""
import ctypes
import sys

SONY = 0x054C
DS4 = {0x05C4, 0x09CC}
DUALSENSE = {0x0CE6, 0x0DF2}
NIVELES_XBOX = {0: 5, 1: 30, 2: 65, 3: 100}     # vacío, bajo, medio, lleno


def leer_xbox(log):
    if sys.platform != "win32":
        return []

    class Bateria(ctypes.Structure):
        _fields_ = [("tipo", ctypes.c_ubyte), ("nivel", ctypes.c_ubyte)]

    try:
        xinput = ctypes.windll.xinput1_4
        niveles = []
        for i in range(4):
            b = Bateria()
            if xinput.XInputGetBatteryInformation(i, 0, ctypes.byref(b)) != 0:
                continue
            if b.tipo in (2, 3) and b.nivel in NIVELES_XBOX:     # solo a pilas o batería
                niveles.append(NIVELES_XBOX[b.nivel])
    except (OSError, AttributeError) as e:
        log(f"XInput: {e}")
        return []
    return [("Control Xbox" + (f" {n}" if n > 1 else ""), "gamepad", nivel, False, "ok")
            for n, nivel in enumerate(niveles, 1)]


def interpretar(pid, r, bluetooth):
    """(porcentaje, cargando) a partir de un reporte del control, o None."""
    ds4 = pid in DS4
    if bluetooth:
        rid, i = (0x11, 32) if ds4 else (0x31, 54)
    else:
        rid, i = 0x01, 30 if ds4 else 53
    if len(r) < 64 or r[0] != rid:
        return None
    n, alto = r[i] & 0x0F, r[i] >> 4
    if ds4:
        cable = bool(r[i] & 0x10)
        if cable and n >= 11:
            return 100, False
        return min(n * 10 + 5, 100), cable
    if alto == 2:
        return 100, False
    if alto not in (0, 1):
        return None
    return min(n * 10 + 5, 100), alto == 1


def leer_playstation(log):
    try:
        import hid
        devices = hid.enumerate(SONY, 0)
    except Exception as e:
        log(f"joysticks: {e}")
        return []
    out = []
    for d in devices:
        pid = d["product_id"]
        if pid not in DS4 | DUALSENSE or d["usage_page"] != 1 or d["usage"] != 5:
            continue
        bluetooth = d.get("bus_type") == 2 or b"00001124" in d["path"].lower()
        dev = hid.device()
        try:
            dev.open_path(d["path"])
            for _ in range(5):
                lectura = interpretar(pid, dev.read(128, 50), bluetooth)
                if lectura:
                    nombre = "DualShock 4" if pid in DS4 else "DualSense"
                    if any(x[0] == nombre for x in out):
                        nombre += " 2"
                    out.append((nombre, "gamepad", lectura[0], lectura[1], "ok"))
                    break
        except Exception as e:
            log(f"joysticks: {e}")
        finally:
            dev.close()
    return out


def leer(log):
    return leer_xbox(log) + leer_playstation(log)
