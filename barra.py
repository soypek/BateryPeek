"""Lee la barra de tareas de Windows: dónde está, de qué lado, si está oculta (autoocultar) y
dónde empieza la bandeja del sistema (reloj e íconos), para que la pastilla se quede adentro.

Los rectángulos son tuplas (izquierda, arriba, derecha, abajo) en píxeles FÍSICOS, igual que Windows
(derecha y abajo no incluidos). La conversión a píxeles de Qt la hace baterypeek.py.
"""
import sys
from collections import namedtuple

# rect: rectángulo actual de la barra (si está oculta, queda casi fuera de la pantalla)
# borde: "top" | "bottom" | "left" | "right" | None
# visible: False si la barra está oculta (autoocultar) o no existe
# bandeja: rectángulo de la bandeja del sistema, o None si no se pudo leer
Barra = namedtuple("Barra", "rect borde visible autoocultar bandeja")

SIN_BARRA = Barra(None, None, False, False, None)
VISIBLE_MIN = 0.97   # fracción de la barra que tiene que verse para considerarla "mostrada"


def calcular_borde(rect, monitor):
    """Lado del monitor donde está pegada la barra."""
    l, t, r, b = rect
    ml, mt, mr, mb = monitor
    if (r - l) >= (b - t):   # más ancha que alta: arriba o abajo
        return "top" if (t + b) / 2 < (mt + mb) / 2 else "bottom"
    return "left" if (l + r) / 2 < (ml + mr) / 2 else "right"


def fraccion_visible(rect, monitor, borde):
    """Qué parte del grosor de la barra está dentro del monitor (0 a 1). Oculta = casi 0."""
    l, t, r, b = rect
    ml, mt, mr, mb = monitor
    if borde in ("top", "bottom"):
        total, visto = b - t, min(b, mb) - max(t, mt)
    else:
        total, visto = r - l, min(r, mr) - max(l, ml)
    if total <= 0:
        return 0.0
    return max(0, visto) / total


def bandeja_valida(bandeja, rect, borde):
    """La bandeja tiene que estar dentro de la barra y en su segunda mitad (el final); si no, se ignora."""
    if not bandeja:
        return None
    l, t, r, b = rect
    bl, bt, br, bb = bandeja
    if br <= bl or bb <= bt:
        return None
    if bl < l - 2 or br > r + 2 or bt < t - 2 or bb > b + 2:
        return None
    if borde in ("top", "bottom"):
        return bandeja if bl >= l + (r - l) // 2 else None
    return bandeja if bt >= t + (b - t) // 2 else None


def leer():
    """Devuelve Barra. None si no es Windows (ahí se usa el cálculo de Qt)."""
    if sys.platform != "win32":
        return None
    try:
        return _leer_windows()
    except Exception:
        return None


def _leer_windows():
    import ctypes
    from ctypes import wintypes

    user32, shell32 = ctypes.windll.user32, ctypes.windll.shell32
    user32.FindWindowW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR]
    user32.FindWindowW.restype = wintypes.HWND
    user32.FindWindowExW.argtypes = [wintypes.HWND, wintypes.HWND, wintypes.LPCWSTR, wintypes.LPCWSTR]
    user32.FindWindowExW.restype = wintypes.HWND
    user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    user32.IsWindowVisible.argtypes = [wintypes.HWND]
    user32.MonitorFromWindow.argtypes = [wintypes.HWND, wintypes.DWORD]
    user32.MonitorFromWindow.restype = wintypes.HANDLE
    user32.GetMonitorInfoW.argtypes = [wintypes.HANDLE, ctypes.c_void_p]

    hwnd = user32.FindWindowW("Shell_TrayWnd", None)
    if not hwnd:
        return SIN_BARRA   # el Explorador se está reiniciando: esperar

    r = wintypes.RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(r))
    rect = (r.left, r.top, r.right, r.bottom)

    class MONITORINFO(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT),
                    ("rcWork", wintypes.RECT), ("dwFlags", wintypes.DWORD)]
    mi = MONITORINFO()
    mi.cbSize = ctypes.sizeof(MONITORINFO)
    hmon = user32.MonitorFromWindow(hwnd, 2)   # MONITOR_DEFAULTTONEAREST
    if not hmon or not user32.GetMonitorInfoW(hmon, ctypes.byref(mi)):
        return None
    m = mi.rcMonitor
    monitor = (m.left, m.top, m.right, m.bottom)
    borde = calcular_borde(rect, monitor)

    class APPBARDATA(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.DWORD), ("hWnd", wintypes.HWND),
                    ("uCallbackMessage", wintypes.UINT), ("uEdge", wintypes.UINT),
                    ("rc", wintypes.RECT), ("lParam", wintypes.LPARAM)]
    abd = APPBARDATA()
    abd.cbSize = ctypes.sizeof(APPBARDATA)
    shell32.SHAppBarMessage.argtypes = [wintypes.DWORD, ctypes.POINTER(APPBARDATA)]
    shell32.SHAppBarMessage.restype = ctypes.c_size_t
    autoocultar = bool(shell32.SHAppBarMessage(4, ctypes.byref(abd)) & 1)   # ABM_GETSTATE, ABS_AUTOHIDE

    frac = fraccion_visible(rect, monitor, borde)
    visible = bool(user32.IsWindowVisible(hwnd)) and (frac >= VISIBLE_MIN if autoocultar else frac > 0.5)

    bandeja = None
    tray = user32.FindWindowExW(hwnd, None, "TrayNotifyWnd", None)
    if tray:
        tr = wintypes.RECT()
        user32.GetWindowRect(tray, ctypes.byref(tr))
        bandeja = bandeja_valida((tr.left, tr.top, tr.right, tr.bottom), rect, borde)
    return Barra(rect, borde, visible, autoocultar, bandeja)
