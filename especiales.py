"""Dispositivos que no se pueden describir con un perfil .json: necesitan varios pasos.

- Logitech HID++ 2.0 (mouses, teclados y otros): se detectan solos, con nombre y tipo.
- Logitech G435: receptores 046D:0ACB (Realtek) y 046D:0ADF (Holtek).

Protocolo del G435 adaptado de proyectos con licencia MIT:
  deddroid/logitech-g435-battery (c) 2026 deddroid, basado en la investigación de endes (0ACB)
  DsGrilo/G435-Battery-app (c) 2026 DsGrilo (0ADF)
Texto de la licencia MIT: https://opensource.org/license/mit
"""
import threading
import time

LOGI = 0x046D
G435_ACB, G435_ADF = 0x0ACB, 0x0ADF
CADA_HIDPP_S = 60     # cada cuánto se releen los Logitech HID++
CADA_G435_S = 300     # cada lectura del G435 puede cortar el audio un instante: poco seguido
APAGADO_S = 60        # G435 apagado: volver a mirar en un minuto
CONSERVAR_S = 900     # cuánto se muestra el último valor si deja de contestar

CURVA = [(4200, 100), (4150, 95), (4100, 90), (4050, 85), (4000, 80), (3950, 75), (3900, 70), (3850, 62),
         (3800, 55), (3750, 45), (3700, 35), (3650, 25), (3600, 15), (3550, 10), (3500, 5), (3400, 0)]


def porcentaje(mv):
    if mv >= CURVA[0][0]:
        return 100
    for (v0, p0), (v1, p1) in zip(CURVA, CURVA[1:]):
        if mv >= v1:
            return round(p1 + (mv - v1) / (v0 - v1) * (p0 - p1))
    return 0


class Apagado(Exception):
    pass


def _abrir(hid, path):
    dev = hid.device()
    dev.open_path(path)
    return dev


# ------------------------------------------------------------------ G435 0ACB

def _puente(dev, op, cuerpo=b""):
    msg = bytes([6]) + bytes(op) + cuerpo
    if dev.write(msg.ljust(515, b"\0")) < 0:
        raise OSError("no se pudo escribir en el receptor")
    fin = time.monotonic() + 0.8
    while time.monotonic() < fin:
        r = dev.read(64, 100)
        if len(r) >= 2 and r[0] == 6:
            return r[1]
    raise OSError("el receptor no contesta")


def _consulta(dev, cat, seq, largo, datos, buscar):
    cmd = bytes([0x50, 0x41, cat, seq, largo]) + bytes(datos)
    _puente(dev, (0x04, 0x03), len(cmd).to_bytes(2, "little") + cmd)
    fin = time.monotonic() + 1.5
    while time.monotonic() < fin:
        r = bytes(dev.get_feature_report(6, 64))
        if len(r) > 1 and r[1] != 0xFF:
            v = buscar(r)
            if v is not None:
                return v
        else:
            time.sleep(0.03)
    return None


def _valor_remoto(cmd):
    def buscar(r):
        i = r.find(bytes([0x02, 0x00, cmd]))
        return r[i + 3] if 0 <= i < len(r) - 3 else None
    return buscar


def _voltaje(r):
    for i in range(len(r) - 6):
        if r[i] == 0x07 and r[i + 1] == 0 and r[i + 2] == 0x06 and r[i + 3] & 0x80 and r[i + 4] == 0:
            return r[i + 5] | r[i + 6] << 8
    return None


def leer_acb(dev):
    _puente(dev, (0x01, 0x03))
    try:
        for _ in range(16):     # descartar respuestas viejas
            r = dev.get_feature_report(6, 64)
            if len(r) < 2 or r[1] == 0xFF:
                break
        # ¡El pedido de batería nunca va primero! Puede colgar el receptor hasta reconectarlo.
        if _consulta(dev, 0x0E, 1, 1, [0xE3], _valor_remoto(0xE3)) == 0:
            raise Apagado()
        mv = _consulta(dev, 0x06, 2, 1, [0x00, 0x31], _voltaje)
        if mv is None or not 2500 <= mv <= 4600:
            _consulta(dev, 0x0E, 3, 2, [0xE1, 0x01], lambda r: True)
            mv = _consulta(dev, 0x06, 4, 1, [0x00, 0x31], _voltaje)
        if mv is None or not 2500 <= mv <= 4600:
            raise OSError("respuesta de batería inválida")
        return porcentaje(mv)
    finally:
        _puente(dev, (0x08, 0x03))     # siempre salir, si no el audio queda cortado


# ------------------------------------------------------------------ G435 0ADF

def _crc16(datos):
    crc = 0
    for b in datos:
        crc ^= b << 8
        for _ in range(8):
            crc = ((crc << 1) ^ 0x1021 if crc & 0x8000 else crc << 1) & 0xFFFF
    return crc


def _holtek(dev, tipo, datos, revisar=True):
    p = bytearray(65)
    p[1], p[2] = tipo, len(datos)
    p[5:5 + len(datos)] = bytes(datos)
    crc = _crc16(p)
    p[3], p[4] = crc & 0xFF, crc >> 8
    dev.write(bytes(p))
    time.sleep(0.01)
    r = dev.get_input_report(0, 65)
    if revisar and (len(r) < 2 or r[1] != ord("O")):
        raise OSError("el receptor rechazó el comando")


def _esperar(dev, buscar):
    fin = time.monotonic() + 2.0
    while time.monotonic() < fin:
        r = bytes(dev.read(64, 100))
        if not r:
            continue
        datos, i = r[1:1 + r[0]], 0
        while i + 10 <= len(datos) and datos[i:i + 2] == b"PI":
            n = datos[i + 8] | datos[i + 9] << 8
            v = buscar(datos[i + 10:i + 10 + n])
            if v is not None:
                return v
            i += 10 + n
    raise OSError("sin respuesta")


def leer_adf(dev):
    seq = [0]

    def mandar(cat, datos):
        seq[0] += 1
        _holtek(dev, 0x80, bytes([0x50, 0x41, cat, seq[0]]) + bytes(datos))
        return seq[0]

    def pedir(cmd):
        mandar(0x0E, [1, cmd])
        return _esperar(dev, lambda p: p[1] if len(p) >= 2 and p[0] == cmd else None)

    _holtek(dev, 0x85, [1], revisar=False)
    if not pedir(0xE6) & 0x08:
        raise Apagado()
    era_remoto = pedir(0xE0) == 1
    if not era_remoto:
        mandar(0x0E, [2, 0xE1, 1])
    try:
        n = mandar(0x06, [1, 0, 0x31])
        mv = _esperar(dev, lambda p: p[3] | p[4] << 8
                      if len(p) >= 5 and p[0] == 0x06 and p[1] & 0x7F == n and p[2] == 0 else None)
        if not 2500 <= mv <= 4600:
            raise OSError("respuesta de batería inválida")
        return porcentaje(mv)
    finally:
        if not era_remoto:
            mandar(0x0E, [2, 0xE1, 0])


# ------------------------------------------------------------------ Logitech HID++ 2.0

def _hidpp(dev, idx, feature, func, *params, espera=0.3):
    fs = func << 4 | 0x0A
    msg = bytes([0x11, idx, feature, fs, *params]).ljust(20, b"\0")
    if dev.write(msg) < 0:
        return None
    fin = time.monotonic() + espera
    while time.monotonic() < fin:
        r = dev.read(20, 50)
        if len(r) < 7 or r[1] != idx:
            continue
        if r[2] == 0xFF and r[3] == feature:      # error del dispositivo
            return None
        if r[2] == feature and r[3] == fs:
            return bytes(r[4:])
    return None


def _indice(dev, idx, fid):
    r = _hidpp(dev, idx, 0x00, 0, fid >> 8, fid & 0xFF)
    return r[0] if r else 0


def _bateria_hidpp(dev, idx):
    """(porcentaje, cargando) o None."""
    f = _indice(dev, idx, 0x1004)
    if f:
        r = _hidpp(dev, idx, f, 1)
        if r:
            nivel = r[0] or next((p for bit, p in ((8, 100), (4, 55), (2, 20), (1, 5)) if r[1] & bit), None)
            return None if nivel is None else (nivel, r[2] in (1, 2))
    f = _indice(dev, idx, 0x1000)
    if f:
        r = _hidpp(dev, idx, f, 0)
        if r and 0 < r[0] <= 100:
            return r[0], r[2] in (1, 2, 4)
    f = _indice(dev, idx, 0x1001)
    if f:
        r = _hidpp(dev, idx, f, 0)
        if r and 2500 <= (r[0] << 8 | r[1]) <= 4600:
            return porcentaje(r[0] << 8 | r[1]), bool(r[2] & 0x80)
    return None


def _nombre_tipo(dev, idx):
    nombre, tipo = "Logitech", "other"
    f = _indice(dev, idx, 0x0005)
    if f:
        r = _hidpp(dev, idx, f, 0)
        largo, txt = (r[0] if r else 0), b""
        while len(txt) < min(largo, 40):
            r = _hidpp(dev, idx, f, 1, len(txt))
            if not r:
                break
            txt += r[:largo - len(txt)]
        nombre = txt.split(b"\0")[0].decode("ascii", "ignore").strip() or nombre
        r = _hidpp(dev, idx, f, 2)
        if r:
            tipo = {0: "keyboard", 3: "mouse", 8: "headset"}.get(r[0], "other")
    return nombre, tipo


def leer_hidpp(hid, path):
    """Todos los dispositivos con batería detrás de una interfaz (directo o por receptor)."""
    dev = _abrir(hid, path)
    out = []
    try:
        for idx in (0xFF, 1, 2, 3, 4, 5, 6):
            b = _bateria_hidpp(dev, idx)
            if b:
                nombre, tipo = _nombre_tipo(dev, idx)
                out.append((nombre, tipo, b[0], b[1], "ok"))
    finally:
        dev.close()
    return out


# ------------------------------------------------------------------ lectura en segundo plano

_vistos = {}      # (path, nombre) -> (item, momento)
_proximo = {}     # path -> momento de la próxima lectura
_ocupado = threading.Lock()


def buscar(devices, omitir_pids):
    """Interfaces a leer: [(path, pid, es_g435)]."""
    out = []
    for d in devices:
        if d["vendor_id"] != LOGI:
            continue
        pid, pagina = d["product_id"], d["usage_page"]
        if (pid == G435_ACB and pagina == 0xFFC0) or (pid == G435_ADF and pagina == 0xFF00):
            out.append((d["path"], pid, True))
        elif pid not in (G435_ACB, G435_ADF) and pid not in omitir_pids and pagina == 0xFF00 and d["usage"] == 2:
            out.append((d["path"], pid, False))
    return out


def _actualizar(hid, objetivos, log):
    try:
        for path, pid, g435 in objetivos:
            if time.monotonic() < _proximo.get(path, 0):
                continue
            espera = CADA_G435_S if g435 else CADA_HIDPP_S
            try:
                if g435:
                    dev = _abrir(hid, path)
                    try:
                        nivel = (leer_acb if pid == G435_ACB else leer_adf)(dev)
                    finally:
                        dev.close()
                    items = [("Logitech G435", "headset", nivel, False, "ok")]
                else:
                    items = leer_hidpp(hid, path)
                for it in items:
                    _vistos[(path, it[0])] = (it, time.monotonic())
            except Apagado:
                espera = APAGADO_S
                for clave in [c for c in _vistos if c[0] == path]:
                    del _vistos[clave]
            except Exception as e:
                log(f"Logitech {pid:04X}: {e}")
            _proximo[path] = time.monotonic() + espera
    finally:
        _ocupado.release()


def leer(omitir_pids, log):
    """Devuelve enseguida lo último leído y renueva en segundo plano."""
    try:
        import hid
        objetivos = buscar(hid.enumerate(), omitir_pids)
    except Exception as e:
        log(f"especiales: {e}")
        return []
    if objetivos and _ocupado.acquire(blocking=False):
        threading.Thread(target=_actualizar, args=(hid, objetivos, log), daemon=True).start()
    conectados = {o[0] for o in objetivos}
    ahora = time.monotonic()
    for path in [p for p in _proximo if p not in conectados]:   # desenchufado: olvidar
        del _proximo[path]
    for clave, (_, t) in list(_vistos.items()):
        if clave[0] not in conectados or ahora - t > CONSERVAR_S:
            del _vistos[clave]
    return [it for it, _ in list(_vistos.values())]


def reiniciar():
    _proximo.clear()
