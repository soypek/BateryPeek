"""
BateryPeek: pastilla de batería para la barra de tareas de Windows.

Uso:
    pip install PyQt6 hidapi
    python baterypeek.py          # lee dispositivos reales
    python baterypeek.py --demo   # muestra valores de ejemplo

La pastilla se coloca sobre la barra de tareas y se arrastra a izquierda/derecha
sin salirse de ella. Recuerda la posición y el tamaño.
Dispositivos 2,4 GHz: un archivo .json por dispositivo en la carpeta "perfiles" (ver perfiles/LEEME.txt).
Clic izquierdo (o clic en el ícono de la bandeja): abre un panel rápido; desde ahí, "Abrir app" abre la ventana principal
(Dispositivos / Ajustes / Avanzado). Doble clic en la bandeja también la abre.
Clic derecho: menú (Tamaño, Mostrar nombres, Iniciar con Windows, etc.).
Ctrl + rueda del mouse: cambia el tamaño.

Se actualiza cada 1 segundo (el Bluetooth se consulta cada pocos segundos porque
Windows tarda en responder y su valor cambia despacio).

Importante: cerrá ATK Hub mientras usás esto, para que no se pisen al hablar con el dongle.
"""
import json
import math
import os
import shutil
from collections import namedtuple
import subprocess
import sys
import textwrap
import threading
import time
import webbrowser
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import actualizador
import apps_barra
import barra
import diagnostico
import especiales
import joysticks
import perfiles_online
import licencia
from PyQt6.QtCore import QEvent
from PyQt6.QtCore import QPoint
from PyQt6.QtCore import QSize
from PyQt6.QtCore import QUrl
from PyQt6.QtCore import (QEasingCurve, QLocale, QObject, QPointF, QPropertyAnimation, QRect, QRectF, Qt, QTimer,
                          QVariantAnimation, pyqtSignal)
from PyQt6.QtGui import QKeySequence
from PyQt6.QtGui import QShortcut
from PyQt6.QtGui import QRadialGradient
from PyQt6.QtGui import QDesktopServices
from PyQt6.QtGui import QBrush
from PyQt6.QtGui import QConicalGradient
from PyQt6.QtGui import (QActionGroup, QBrush, QColor, QFont, QFontMetrics, QIcon, QLinearGradient,
                         QPainter, QPainterPath, QPen, QPixmap, QTransform)
from PyQt6.QtWidgets import QScrollBar
from PyQt6.QtWidgets import QAbstractItemView
from PyQt6.QtWidgets import (QApplication, QButtonGroup, QCheckBox, QColorDialog, QComboBox, QDialog, QFileDialog,
                             QFrame, QGraphicsOpacityEffect, QGridLayout, QListWidget, QListWidgetItem,
                             QHBoxLayout, QLabel, QLineEdit, QMenu, QMessageBox, QPushButton,
                             QScrollArea, QSizeGrip, QSizePolicy, QSlider, QSpinBox, QStackedWidget, QSystemTrayIcon,
                             QVBoxLayout, QWidget)

# ---------------------------------------------------------------- nombre y datos

APP_NAME = "BateryPeek"
OLD_APP_NAME = "BateriaPill"   # nombre anterior: se migran sus datos al primer inicio
APP_DIR = Path(os.environ.get("APPDATA", str(Path.home()))) / APP_NAME


def _migrate_legacy():
    """Si venís de la versión BateriaPill, copia tus ajustes, historial y perfiles a la carpeta nueva
    y pasa el inicio con Windows a BateryPeek. No borra nada de la carpeta vieja."""
    try:
        import shutil
        old = APP_DIR.parent / OLD_APP_NAME
        if old.is_dir() and not APP_DIR.exists():
            shutil.copytree(old, APP_DIR)
    except Exception:
        pass
    try:
        import winreg
        run_key = r"Software\Microsoft\Windows\CurrentVersion\Run"
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, run_key, 0, winreg.KEY_SET_VALUE | winreg.KEY_QUERY_VALUE) as k:
            try:
                old_cmd, _ = winreg.QueryValueEx(k, OLD_APP_NAME)
            except OSError:
                return
            winreg.DeleteValue(k, OLD_APP_NAME)
            # el comando viejo apunta al .exe viejo: se vuelve a registrar con el actual
            if getattr(sys, "frozen", False):
                winreg.SetValueEx(k, APP_NAME, 0, winreg.REG_SZ, f'"{sys.executable}"')
    except Exception:
        pass


_migrate_legacy()


# ---------------------------------------------------------------- idioma

def _lang_pref():
    """Lo que eligió la persona en Ajustes: 'auto' (idioma de Windows), 'es' o 'en'."""
    try:
        p = APP_DIR / "config.json"
        v = json.loads(p.read_text(encoding="utf-8")).get("lang", "auto")
        return v if v in ("auto", "es", "en") else "auto"
    except Exception:
        return "auto"


def resolve_lang(pref):
    if pref in ("es", "en"):
        return pref
    try:
        return "es" if QLocale.system().name().lower().startswith("es") else "en"
    except Exception:
        return "es"


LANG = resolve_lang(_lang_pref())   # se fija al abrir la app; un cambio de idioma se aplica al reabrirla

# Los textos están escritos en español; en inglés se buscan acá. Un texto que no esté queda en español.
EN = {
    'Batería': 'Battery',
    '⚡ Cargando': '⚡ Charging',
    'Inactivo · último valor': 'Inactive · last value',
    'Inactivo': 'Inactive',
    'Apagado': 'Off',
    'Teclado': 'Keyboard',
    'Mouse': 'Mouse',
    'Auriculares': 'Headset',
    'Muy chico (70%)': 'Very small (70%)',
    'Chico (85%)': 'Small (85%)',
    'Normal (100%)': 'Normal (100%)',
    'Grande (120%)': 'Large (120%)',
    'Muy grande (140%)': 'Very large (140%)',
    'Sin dispositivos': 'No devices',
    'Batería de dispositivos': 'Device battery',
    'Abrir app  ›': 'Open app  ›',
    'Abrir app': 'Open app',
    'Batería muy baja': 'Battery very low',
    'Batería baja': 'Battery low',
    'No se encontró ningún dispositivo.\nEncendelo, o revisá la pestaña Ayuda.': 'No device found.\nTurn it on, or check the Help tab.',
    'Todavía no hay datos en este período.\nDejá la app abierta y el gráfico se va armando solo.': 'No data for this period yet.\nLeave the app open and the chart will build itself.',
    'Falta hidapi (pip install hidapi).': 'hidapi is missing (pip install hidapi).',
    'No se encontraron dispositivos con parte de fabricante.': 'No devices with a vendor-specific interface were found.',
    'Dispositivos': 'Devices',
    'Historial': 'History',
    'Personalizar': 'Customize',
    'Ajustes': 'Settings',
    'Avanzado': 'Advanced',
    'Ayuda': 'Help',
    'Esperando datos…': 'Waiting for data…',
    'Actualizar': 'Refresh',
    'Dispositivo': 'Device',
    'Período': 'Period',
    'Últimas 24 horas': 'Last 24 hours',
    'Últimos 3 días': 'Last 3 days',
    'Últimos 7 días': 'Last 7 days',
    'Tiempo restante estimado': 'Estimated time left',
    'El historial se guarda en esta PC (últimos 14 días). En verde: mientras cargaba.': 'History is stored on this PC (last 14 days). Green: while charging.',
    'Borrar historial': 'Clear history',
    'Cambiá el nombre, el orden y los avisos de cada dispositivo. Los cambios se aplican al instante.': 'Change the name, order and alerts of each device. Changes apply instantly.',
    'Mis dispositivos': 'My devices',
    'En "Aviso" y "Urgente", "Global" usa los valores de Ajustes. Un dispositivo oculto no se muestra y tampoco manda avisos.': 'For "Alert" and "Urgent", "Global" uses the values from Settings. A hidden device is not shown and sends no alerts.',
    'Todavía no se detectó ningún dispositivo.': 'No device detected yet.',
    'Nombre': 'Name',
    'Mostrar': 'Show',
    'Aviso': 'Alert',
    'Urgente': 'Urgent',
    'Global': 'Global',
    'Todavía no hay dispositivos.': 'No devices yet.',
    'El tiempo restante se calcula cuando el dispositivo está usándose a batería.': 'Time left is calculated while the device is running on battery.',
    'El dispositivo está apagado o inactivo.': 'The device is off or inactive.',
    'Calculado con cómo bajó la batería en esta última descarga. Es aproximado: cambia según el uso.': 'Calculated from how the battery dropped during this discharge. It is approximate: it changes with use.',
    'Calculando…': 'Calculating…',
    'Hace falta que la batería baje un par de puntos con la app abierta (unos 15 minutos de uso como mínimo).': 'The battery needs to drop a couple of points with the app open (about 15 minutes of use at least).',
    '¿Borrar todo el historial de batería de todos los dispositivos?': 'Delete the entire battery history of all devices?',
    'Borrar': 'Delete',
    'Cancelar': 'Cancel',
    'Pastilla en la barra de tareas': 'Taskbar pill',
    'Tamaño': 'Size',
    'Mostrar nombres (Mouse, Teclado, Auriculares…)': 'Show names (Mouse, Keyboard, Headset…)',
    'Iniciar con Windows': 'Start with Windows',
    'Volver a la posición inicial': 'Reset position',
    'Idioma / Language': 'Idioma / Language',
    'Automático (idioma de Windows)': 'Automatic (Windows language)',
    'Alertas de batería baja': 'Low battery alerts',
    'Avisarme con una notificación cuando la batería esté baja': 'Notify me when the battery is low',
    'Aviso a partir de': 'Alert at',
    'Aviso urgente a partir de': 'Urgent alert at',
    'Probar aviso': 'Test alert',
    'Así se ve un aviso de batería baja.': 'This is what a low battery alert looks like.',
    'Colores y temas': 'Colors and themes',
    'PREMIUM · ACTIVO': 'PREMIUM · ACTIVE',
    'Licencia activa': 'License active',
    'vence el {d}': 'expires on {d}',
    'Tu licencia venció. Pegá una clave nueva para seguir usando Premium.': 'Your license has expired. Paste a new key to keep using Premium.',
    'Colores y temas y modo compacto. Pegá tu clave de licencia para activarlo.': 'Colors and themes and compact mode. Paste your license key to activate it.',
    'Pegá acá tu clave de licencia': 'Paste your license key here',
    'Quitar licencia': 'Remove license',
    '¡Premium activado! Gracias.': 'Premium activated! Thank you.',
    'Esta versión todavía no tiene licencias configuradas.': 'This build has no licenses configured yet.',
    'La clave no es válida. Copiala completa, tal cual te la mandaron.': 'The key is not valid. Copy it in full, exactly as you received it.',
    'La clave no es válida.': 'The key is not valid.',
    'La clave venció.': 'The key has expired.',
    'Elegí el color de la pastilla y del panel.': 'Choose the color of the pill and the panel.',
    'Otro color…': 'Other color…',
    'Color de la pastilla': 'Pill color',
    'Modo de pastilla': 'Pill mode',
    'Modo compacto: solo íconos y porcentaje': 'Compact mode: icons and percentage only',
    'Ocultar la pastilla cuando hay un juego o video a pantalla completa': 'Hide the pill when a game or video is full screen',
    'Requiere Premium': 'Requires Premium',
    'Cian (clásico)': 'Cyan (classic)',
    'Verde': 'Green',
    'Ámbar': 'Amber',
    'Rojo': 'Red',
    'Violeta': 'Purple',
    'Rosa': 'Pink',
    'Activar Premium': 'Activate Premium',
    'Perfiles de dispositivos 2,4 GHz': '2.4 GHz device profiles',
    'Cada dispositivo 2,4 GHz se define con un archivo en la carpeta de perfiles.': 'Each 2.4 GHz device is defined by a file in the profiles folder.',
    'Abrir carpeta de perfiles': 'Open profiles folder',
    'Recargar perfiles': 'Reload profiles',
    'Mi dispositivo no aparece': 'My device is not showing',
    'Se copió el informe. Pegalo con Ctrl+V en la página que se abrió, escribí el modelo y envialo.': 'Report copied. Paste it with Ctrl+V in the page that opened, add the model and submit it.',
    'Diagnóstico': 'Diagnostics',
    'Si un dispositivo no aparece o muestra un valor raro, copiá estos datos y mandáselos a quien te ayuda a agregarlo.': 'If a device does not show up or shows a strange value, copy this data and send it to whoever is helping you add it.',
    'Copiar lista de dispositivos USB': 'Copy USB device list',
    'Abrir registro de errores': 'Open error log',
    'No hay errores registrados.': 'No errors logged.',
    'Abrir panel rápido': 'Open quick panel',
    'Actualizar ahora': 'Refresh now',
    'Mostrar nombres (Mouse, Teclado...)': 'Show names (Mouse, Keyboard...)',
    'Salir': 'Quit',
    'ninguno': 'none',
    'Versión {v}': 'Version {v}',
    'Perfiles cargados: {names}': 'Loaded profiles: {names}',
    'Copiado al portapapeles ({n} líneas). Pegalo donde lo necesites.': 'Copied to the clipboard ({n} lines). Paste it wherever you need it.',
    'No se pudo abrir: {e}': 'Could not open: {e}',
    'No se pudo listar: {e}': 'Could not list: {e}',
    'Actualizado {t}  ·  cada {n} s': 'Updated {t}  ·  every {n} s',
    'Actualizado {t}': 'Updated {t}',
    '{name}: {level}%. Conviene ponerlo a cargar.': '{name}: {level}%. You should plug it in.',
    '{t} restantes': '{t} left',
    'Actualizaciones': 'Updates',
    'Versión instalada: {v}': 'Installed version: {v}',
    'Buscar actualizaciones automáticamente': 'Check for updates automatically',
    'Buscar ahora': 'Check now',
    'Buscando…': 'Checking…',
    'Tenés la última versión.': 'You have the latest version.',
    'Hay una versión nueva: {v}': 'A new version is available: {v}',
    'No se pudo buscar: {e}': 'Could not check: {e}',
    'No se pudo actualizar: {e}': 'Could not update: {e}',
    'Descargando {v}…': 'Downloading {v}…',
    'Instalando {v}…': 'Installing {v}…',
    'Instalar {v}': 'Install {v}',
    'Ver {v} en GitHub': 'View {v} on GitHub',
    '⬆ Instalar actualización {v}': '⬆ Install update {v}',
    'Hay una versión nueva ({v}). Instalala desde el menú de la bandeja o desde Ajustes.': 'A new version ({v}) is available. Install it from the tray menu or from Settings.',
    'BateryPeek se actualizó a la versión {v}.': 'BateryPeek was updated to version {v}.',
    'CONECTADOS': 'CONNECTED',
    'Iconos y animaciones': 'Icons and animations',
    'Estilo de iconos': 'Icon style',
    'Línea moderna': 'Modern line',
    'Sólido': 'Solid',
    'Minimalista': 'Minimal',
    'Efecto al conectar o retirar un dispositivo': 'Effect when a device connects or leaves',
    'Destello de luz': 'Light flash',
    'Parpadeo': 'Blink',
    'Ninguno': 'None',
    'Sonido al conectar o retirar un dispositivo': 'Sound when a device connects or leaves',
    'Luz animada: respira mientras algo carga': 'Animated light: breathes while something charges',
    'Luz roja cuando hay una batería baja': 'Red light when a battery is low',
    'Animaciones de la ventana': 'Window animations',
    'Evitar tapar los íconos de las apps de la barra de tareas': 'Avoid covering the taskbar app icons',
    'Colores del nivel de batería': 'Battery level colors',
    'Alta': 'High',
    'Media': 'Medium',
    'Baja': 'Low',
    'Restablecer colores': 'Reset colors',
    'Elegí un color': 'Choose a color',
    'Copiar datos de la barra de tareas': 'Copy taskbar data',
    'Datos de la barra copiados.': 'Taskbar data copied.',
    'Agregar dispositivo': 'Add device',
    'Agregar dispositivo  ›': 'Add device  ›',
    'Agregar dispositivo…': 'Add device…',
    'Mostrar todos los dispositivos USB': 'Show all USB devices',
    'Nombre': 'Name',
    'Marca y modelo': 'Brand and model',
    'Importar un perfil (.json)…': 'Import a profile (.json)…',
    'Pedir que lo agreguen': 'Ask for it to be added',
    'Cerrar': 'Close',
    'Elegí un perfil': 'Choose a profile',
    'ya tiene perfil': 'already has a profile',
    'Dispositivo sin nombre': 'Unnamed device',
    'Teclado': 'Keyboard',
    'Otro': 'Other',
    'Elegí el dispositivo de la lista o escribí su nombre.': 'Pick the device from the list or type its name.',
    'No se pudo importar: {e}': 'Could not import: {e}',
    'Listo: {n} quedó agregado. Si el dispositivo está encendido, aparece en unos segundos.': 'Done: {n} was added. If the device is on, it will show up in a few seconds.',
    'Se copió el informe. Pegalo con Ctrl+V en la página que se abrió y envialo.': 'Report copied. Paste it with Ctrl+V on the page that opened and send it.',
    'Elegí tu dispositivo de la lista. Aparecen los que tienen una parte de fabricante, que es donde suele estar la batería. Los Bluetooth se muestran solos cuando Windows informa su batería.': 'Pick your device from the list. It shows those with a vendor part, where the battery usually is. Bluetooth devices appear on their own when Windows reports their battery.',
    'No se encontró ningún dispositivo con parte de fabricante. Probá con "Mostrar todos" o encendelo y movelo para que despierte.': 'No device with a vendor part was found. Try "Show all", or turn it on and move it to wake it up.',
    'Desconectados ({n})': 'Disconnected ({n})',
    '¿No aparece algún dispositivo?': "Can't see a device?",
    'Desconectado': 'Disconnected',
    '1 dispositivo conectado': '1 device connected',
    '{n} dispositivos conectados': '{n} devices connected',
    'General': 'General',
    'Diseño': 'Design',
    'Abrir Ayuda  ›': 'Open Help  ›',
    'Encendé el dispositivo y movelo o tocá una tecla para que despierte. Los de 2,4 GHz necesitan un perfil en la carpeta de perfiles; los Bluetooth tienen que estar emparejados en Windows.': 'Turn the device on and move it or press a key to wake it. 2.4 GHz devices need a profile in the profiles folder; Bluetooth ones must be paired in Windows.',
}


def tr(text):
    return EN.get(text, text) if LANG == "en" else text


EN.update({"‹  Volver": "‹  Back", "Cargando": "Charging", "Carga completa": "Fully charged",
           "{name} está cargando ({level}%).": "{name} is charging ({level}%).",
           "{name} ya está al 100%. Podés desenchufarlo.": "{name} is at 100%. You can unplug it.",
           "{t} para llenarse": "{t} until full", "Mínimo {a}%  ·  Máximo {b}%  ·  Cargas: {c}": "Min {a}%  ·  Max {b}%  ·  Charges: {c}",
           "¿Borrar el historial de este dispositivo?": "Delete this device's history?"})

EN.update({"✓ Aviso enviado": "✓ Alert sent", "sin conexión a internet": "no internet connection", "tardó demasiado": "it took too long", "↻ Buscar actualización": "↻ Check for updates", "⬆ Instalar {v}": "⬆ Install {v}", "Buscando…": "Checking…"})

EN.update({"★ Conseguir Premium": "★ Get Premium", "Estilo de la pastilla": "Pill style", "Anillos": "Rings",
           "Neón": "Neon", "Cristal": "Glass", "Aurora": "Aurora", "Aviso al 80% (cuida la batería)": "Alert at 80% (battery care)",
           "Tus beneficios Premium": "Your Premium benefits", "Batería al 80%": "Battery at 80%",
           "{name} llegó al 80%. Podés desenchufarlo.": "{name} reached 80%. You can unplug it.",
           "Autonomía: ≈ {t} por carga": "Battery life: ≈ {t} per charge"})
DISCORD_URL = "https://discord.gg/QkJ8VeuRYm"
PILL_STYLES = (("anillos", "Anillos"), ("neon", "Neón"), ("cristal", "Cristal"), ("aurora", "Aurora"),
               ("bloque", "Bloque"), ("hud", "HUD"), ("franja", "Franja"),
               ("oceano", "Océano"), ("atardecer", "Atardecer"), ("carbono", "Carbono"), ("doble", "Doble"),
               ("invisible", "Invisible"),
               ("galaxia", "Galaxia"), ("arcoiris", "Arcoíris"), ("fuego", "Fuego"), ("cyber", "Cyber"), ("lima", "Lima"),
               ("hielo", "Hielo"), ("sakura", "Sakura"), ("matrix", "Matrix"), ("retro", "Retro"), ("oro", "Oro"), ("dual", "Dual"),
               ("lava", "Lava"), ("rayo", "Rayo"), ("cometa", "Cometa"), ("terminal", "Terminal"), ("pulso", "Pulso"), ("bruma", "Bruma"),
               ("grafito", "Grafito"), ("liquido", "Líquido"), ("alba", "Alba"), ("menta", "Menta"), ("lavanda", "Lavanda"),
               ("zafiro", "Zafiro"), ("perla", "Perla"), ("sombra", "Sombra"))
GRATIS = ("anillos", "bloque", "invisible")
RECTOS = ("bloque", "hud", "franja")
BENEFICIOS = ("Todos los estilos de pastilla", "Colores y temas de la pastilla y la app",
              "Modo compacto: solo íconos y porcentaje")
EN.update(dict(zip(BENEFICIOS, ("Pill styles: Neon, Glass and animated Aurora", "Colors and themes for pill and app",
                                "Compact mode: icons and percentage only"))))

EN.update({"Arrastrá ⠿ para ordenar. El ojo muestra u oculta.": "Drag ⠿ to reorder. The eye shows or hides.",
           "Desbloqueá Premium": "Unlock Premium", "Sos Premium": "You're Premium", "Hacé tuya la pastilla.": "Make the pill yours.",
           "Conseguir en Discord": "Get it on Discord", "Genial": "Great", "Ahora no": "Not now"})

EN.update({"Bloque": "Block", "HUD": "HUD", "Franja": "Stripe",
           "Estilos de pastilla: Neón, Cristal, Aurora, HUD y Franja": "Pill styles: Neon, Glass, Aurora, HUD and Stripe"})

EN.update({"Claves": "Keys", "Generar clave Premium": "Create Premium key", "Nombre del comprador": "Buyer name",
           "Código de PC del comprador": "Buyer's PC code", "Días (0 = para siempre)": "Days (0 = forever)",
           "Generar y copiar": "Create and copy", "Completá el nombre y un código de PC válido.": "Enter a name and a valid PC code.",
           "Clave copiada. Solo funciona en esa PC.": "Key copied. It only works on that PC.",
           "Ojo: ya le habías generado una clave a esa PC.": "Note: you had already created a key for that PC.",
           "Tu código de PC: {c}": "Your PC code: {c}", "Copiar": "Copy",
           "Esa clave es para otra PC.": "That key is for another PC.",
           "Copiar mi código e ir a Discord": "Copy my code and open Discord"})

EN.update({"Océano": "Ocean", "Atardecer": "Sunset", "Carbono": "Carbon", "Doble": "Double", "Invisible": "Invisible",
           "Alto": "Height", "Separación": "Spacing", "Margen": "Padding", "Redondeo": "Roundness", "Opacidad del fondo": "Background opacity",
           "Restablecer medidas": "Reset sizes", "Todos los estilos de pastilla": "All pill styles",
           "La pastilla nunca pasa el alto de tu barra de tareas.": "The pill never gets taller than your taskbar."})
# clave, texto, mínimo, máximo, por defecto
MEDIDAS = (("pill_alto", "Alto", 30, 46, 36), ("pill_sep", "Separación", 8, 56, 26), ("pill_margen", "Margen", 6, 40, 16),
           ("pill_radio", "Redondeo", 0, 23, 18), ("pill_opac", "Opacidad del fondo", 20, 100, 100))

EN.update({"  ·  más bajo: {n} {p}%": "  ·  lowest: {n} {p}%", "Copia de seguridad": "Backup",
           "Guardá tus nombres, orden y diseño en un archivo.": "Save your names, order and design to a file.",
           "Guardar copia": "Save backup", "Cargar copia": "Load backup", "Copia guardada.": "Backup saved.",
           "Copia cargada. Cerrá y volvé a abrir BateryPeek.": "Backup loaded. Close and reopen BateryPeek.",
           "Ese archivo no es una copia válida.": "That file is not a valid backup."})

SECCIONES = {
    "Mis dispositivos": ("Nombres, orden y avisos de cada uno.", "Names, order and alerts for each one.", True),
    "Estilo de la pastilla": ("Cómo se ve y qué tamaño tiene en la barra.", "How it looks and how big it is.", False),
    "Iconos y animaciones": ("Íconos, efectos, sonidos y colores de batería.", "Icons, effects, sounds and battery colors.", False),
    "Pastilla en la barra de tareas": ("Dónde aparece y qué muestra.", "Where it sits and what it shows.", True),
    "Idioma / Language": ("El idioma de toda la app.", "The language of the whole app.", False),
    "Alertas de batería baja": ("A partir de qué porcentaje te avisa.", "At what percentage you get notified.", False),
    "Actualizaciones": ("Buscar e instalar versiones nuevas.", "Check for and install new versions.", False),
    "Colores y temas": ("Tu licencia Premium y el color de la app.", "Your Premium license and the app color.", False),
    "Modo de pastilla": ("Elegí qué muestra la pastilla y cómo se ve.", "Choose what the pill shows and how it looks.", False),
    "Extras": ("Recordatorio para cargar y atajo de teclado.", "Charging reminder and keyboard shortcut.", True),
    "Copia de seguridad": ("Guardá o recuperá tu configuración.", "Save or restore your settings.", False),
}
EN["Tocá una sección para abrirla. Los cambios se guardan solos."] = "Tap a section to open it. Changes are saved automatically."
EN.update({es: en for es, en, _a in SECCIONES.values()})
EN.update({"Batería alta": "Good battery", "Batería media": "Medium battery", "Cargalo pronto": "Charge it soon",
           "Con batería": "On battery"})

EN["Todo a la vista. Los cambios se guardan solos."] = "Everything in sight. Changes are saved automatically."

EN.update({"Galaxia": "Galaxy", "Arcoíris": "Rainbow", "Fuego": "Fire", "Cyber": "Cyber", "Lima": "Lime"})

EN.update({"Silenciar 1 h": "Mute 1 h", "Silenciado": "Muted", "Copiar resumen": "Copy summary", "Copiado": "Copied",
           "Exportar historial (CSV)": "Export history (CSV)", "Últimas 24 h": "Last 24 h", "Juntando datos…": "Collecting data…"})

EN.update({"Desarrollado por Pek": "Developed by Pek", "Extras": "Extras",
           "Recordatorio para cargar y atajo de teclado.": "Charging reminder and keyboard shortcut.",
           "Recordarme cargar a las": "Remind me to charge at", "Ctrl+Alt+B abre BateryPeek": "Ctrl+Alt+B opens BateryPeek",
           "Antes de que te vayas": "Before you go", "Conviene cargar: {lista}": "Worth charging: {lista}"})

EN.update({"Hielo": "Ice", "Sakura": "Sakura", "Matrix": "Matrix", "Retro": "Retro", "Oro": "Gold", "Dual": "Dual",
           "Atajos de estilo": "Style presets", "Gamer": "Gamer", "Minimal": "Minimal", "Elegante": "Elegant", "Sorpresa": "Surprise me",
           "Mostrar solo el dispositivo más bajo": "Show only the lowest device"})

EN.update({"Lava": "Lava", "Rayo": "Lightning", "Cometa": "Comet", "Terminal": "Terminal", "Pulso": "Pulse", "Bruma": "Mist",
           "Ver todos los estilos": "Browse all styles", "Estilo actual: {n}": "Current style: {n}",
           "Estilos de la pastilla": "Pill styles", "Cerrar": "Close", "Premium": "Premium"})

EN.update({"Grafito": "Graphite", "Líquido": "Liquid", "Alba": "Dawn", "Menta": "Mint", "Lavanda": "Lavender",
           "Zafiro": "Sapphire", "Sombra": "Float", "Perla": "Pearl"})
# estilos suaves de una sola mezcla: (color 1, color 2, borde)
SUAVES = {"grafito": ("#2c2c2e", "#1c1c1e", "#48484a"), "alba": ("#5b2a4a", "#a8552f", "#ffb98a"),
          "menta": ("#0f3b33", "#14574a", "#63e6be"), "lavanda": ("#2e2552", "#4a3a85", "#b9a6ff"),
          "zafiro": ("#0a2a5e", "#0a4aa8", "#6aa8ff"), "perla": ("#4a4a50", "#7a7a84", "#e5e5ea")}

EN.update({"Conseguir Premium": "Get Premium", "Sos Premium": "You're Premium",
           "Actualizar dispositivos": "Refresh devices",
           "Ocultar dispositivos apagados o inactivos": "Hide devices that are off or inactive",
           "Transparencia de la pastilla": "Pill transparency",
           "Ocultar la pastilla (queda solo el ícono de la bandeja)": "Hide the pill (tray icon only)",
           "Más opciones para la pastilla de la barra de tareas.": "More options for the taskbar pill.",
           "Otro color…": "Custom color…",
           "Cómo se usa": "How to use it",
           "Clic en la pastilla: abre el panel rápido con todos los dispositivos.":
               "Click the pill: opens the quick panel with all devices.",
           "Arrastrala para moverla a lo largo de la barra de tareas.":
               "Drag it to move it along the taskbar.",
           "Ctrl + rueda del mouse sobre la pastilla cambia el tamaño.":
               "Ctrl + mouse wheel over the pill changes its size.",
           "Clic derecho en la pastilla o en la bandeja: menú rápido.":
               "Right-click the pill or the tray icon: quick menu.",
           "Un dispositivo atenuado está apagado o dormido: se muestra su último valor.":
               "A dimmed device is off or asleep: its last value is shown.",
           "¿Algo no funciona?": "Something not working?",
           "Contanos qué pasa y qué dispositivo es. Se abre la página de reportes.":
               "Tell us what happens and which device it is. The report page will open.",
           "Reportar un problema": "Report a problem",
           "Buscar actualización": "Check for updates",
           "Ayuda": "Help"})

VERSION = "3.0.1"
REFRESH_MS = 1_000      # cada cuánto se actualiza la pastilla
BT_EVERY_S = 15         # cada cuánto se vuelve a preguntar a Windows por el Bluetooth
STALE_AFTER_S = 30      # sin respuesta desde hace más que esto: se muestra atenuado como "inactivo"
CHARGE_HOLD_S = 12      # sin contestar más que esto: ya no se muestra como "cargando"
HOLD_S = 10             # si un dispositivo falla una lectura, se muestra el último valor este tiempo
HISTORY_KEEP_S = 14 * 86400   # cuánto historial se guarda (14 días)
HISTORY_REPEAT_S = 600        # con el nivel sin cambios, se anota una muestra cada 10 minutos
HISTORY_SAVE_S = 60           # cada cuánto se guarda el historial en el disco
HISTORY_GAP_S = 3 * 3600      # un hueco mayor que esto corta la línea del gráfico y la estimación

CYAN = QColor("#c6f432")
BG = QColor(15, 14, 21, 238)
TEXT = QColor("#e8f7fb")
LOW = QColor("#f87171")
MID = QColor("#fbbf24")
OK = QColor("#4ade80")

ICONS = {"keyboard": "⌨", "mouse": "🖱", "headset": "🎧", "gamepad": "🎮", "other": "🔋"}
KIND_LABEL = {"keyboard": tr("Teclado"), "mouse": tr("Mouse"), "headset": tr("Auriculares"), "gamepad": "Joystick", "other": tr("Batería")}
DIM = QColor(232, 247, 251, 150)
BG_PANEL = QColor(15, 14, 21, 247)

# Temas (Premium): el color de acento tiñe la pastilla, el panel y la ventana.
DEFAULT_ACCENT = "#c6f432"
THEMES = [
    ("lima", "Lima", "#c6f432"),
    ("cian", "Cian", "#22d3ee"),
    ("verde", "Verde", "#4ade80"),
    ("ambar", "Ámbar", "#fbbf24"),
    ("rojo", "Rojo", "#f87171"),
    ("violeta", "Violeta", "#a78bfa"),
    ("rosa", "Rosa", "#f472b6"),
]


def tint(alpha):
    """El color de acento con transparencia (para bordes y fondos suaves)."""
    return QColor(CYAN.red(), CYAN.green(), CYAN.blue(), alpha)


def apply_theme(accent_hex):
    """Cambia el acento en el lugar: todo lo que dibuja con CYAN / BG / BG_PANEL toma el color nuevo."""
    c = QColor(accent_hex or DEFAULT_ACCENT)
    if not c.isValid():
        c = QColor(DEFAULT_ACCENT)
    CYAN.setRgb(c.red(), c.green(), c.blue())
    if c.name().lower() == DEFAULT_ACCENT:
        BG.setRgb(15, 14, 21, 238)
        BG_PANEL.setRgb(15, 14, 21, 247)
    else:  # fondo muy oscuro con el mismo tono del acento
        base = QColor.fromHsl(max(0, c.hslHue()), 107, 15)
        BG.setRgb(base.red(), base.green(), base.blue(), 238)
        BG_PANEL.setRgb(base.red(), base.green(), base.blue(), 247)


def level_color(level):
    if level is None:
        return DIM
    return LOW if level <= 15 else MID if level <= 30 else OK


NIVELES_DEF = {"alta": "#4ade80", "media": "#fbbf24", "baja": "#f87171"}


def apply_level_colors(cfg):
    """Colores de la batería alta / media / baja (se pueden cambiar en Diseño)."""
    for k, col in (("alta", OK), ("media", MID), ("baja", LOW)):
        c = QColor(cfg.get("col_" + k, NIVELES_DEF[k]))
        if not c.isValid():
            c = QColor(NIVELES_DEF[k])
        col.setRgb(c.red(), c.green(), c.blue())


# Un dispositivo con su estado. estado: "ok" | "apagado" (el dispositivo informa que está apagado)
# | "sin_respuesta" (no contesta; se muestra el último valor).
# key: nombre original que informa el dispositivo (name puede ser el apodo que eligió la persona).
Dev = namedtuple("Dev", "name kind level charging estado key via", defaults=(False, "ok", None, None))


def level_text(d):
    return "—" if d.level is None else f"{d.level}%"


def status_suffix(d, short=False):
    parts = []
    if d.charging:
        parts.append(tr("⚡ Cargando"))
    if d.estado == "apagado":
        parts.append(tr("Apagado"))
    elif d.estado == "sin_respuesta":
        parts.append(tr("Inactivo") if short else tr("Inactivo · último valor"))
    return " · ".join(parts)


def bolt_path(r):
    """Rayito de carga dentro del rectángulo r."""
    pts = [(0.58, 0.0), (0.12, 0.56), (0.46, 0.56), (0.36, 1.0), (0.88, 0.40), (0.52, 0.40)]
    path = QPainterPath()
    for i, (px, py) in enumerate(pts):
        pt = (r.left() + px * r.width(), r.top() + py * r.height())
        path.moveTo(*pt) if i == 0 else path.lineTo(*pt)
    path.closeSubpath()
    return path

ZOOM_LEVELS = [
    (0.70, tr("Muy chico (70%)")),
    (0.85, tr("Chico (85%)")),
    (1.00, tr("Normal (100%)")),
    (1.20, tr("Grande (120%)")),
    (1.40, tr("Muy grande (140%)")),
]


# ---------------------------------------------------------------- lectores

def guess_kind(name: str) -> str:
    n = name.lower()
    if any(k in n for k in ("head", "auric", "buds", "airpods", "v9")):
        return "headset"
    if any(k in n for k in ("mouse", "mx ", "atk", "g pro")):
        return "mouse"
    if any(k in n for k in ("key", "tecl", "aula", "f75")):
        return "keyboard"
    return "other"


def read_bluetooth():
    """Dispositivos Bluetooth cuya batería Windows ya conoce."""
    ps = (
        "Get-PnpDevice -PresentOnly -Class Bluetooth -ErrorAction SilentlyContinue | "
        "ForEach-Object { "
        "$p = Get-PnpDeviceProperty -InstanceId $_.InstanceId "
        "-KeyName '{104EA319-6EE2-4701-BD47-8DDBF425BBE5} 2' -ErrorAction SilentlyContinue; "
        "if ($p -and $p.Data -ne $null) { "
        "[pscustomobject]@{ name = $_.FriendlyName; level = [int]$p.Data } } } "
        "| ConvertTo-Json -Compress"
    )
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        out = subprocess.run(
            ["powershell", "-NoProfile", "-Command", ps],
            capture_output=True, text=True, timeout=40, creationflags=flags,
        ).stdout.strip()
        if not out:
            return []
        data = json.loads(out)
        if isinstance(data, dict):
            data = [data]
        return [(d["name"], guess_kind(d["name"]), int(d["level"])) for d in data]
    except Exception:
        return []


# ------------------------------------------------- perfiles de dispositivos 2,4 GHz
#
# Cada dispositivo 2,4 GHz es un archivo .json (ver perfiles/LEEME.txt). Se leen de:
#   1) la carpeta "perfiles" que viene con el programa (los de fábrica)
#   2) %APPDATA%\BateryPeek\perfiles (los que agregue o corrija el usuario)
# Si el nombre del archivo se repite, gana el de la carpeta del usuario.

RETRY_S = 5          # si un dispositivo está pero no contesta, se vuelve a intentar a los N s

_profiles = None
_next_try = {}
_logged = set()
_unexpected = {}
_hold_s = {}         # nombre -> segundos que se conserva el último valor si falla la lectura
_last_when_charging = set()   # nombres que al cargar informan un valor fijo: se muestra el último real
_last_level = {}     # nombre -> último nivel real (no cargando)


def log(msg):
    """Anota errores en %APPDATA%\\BateryPeek\\errores.log (una vez por mensaje)."""
    if msg in _logged:
        return
    _logged.add(msg)
    try:
        f = CFG_PATH.parent / "errores.log"
        f.parent.mkdir(parents=True, exist_ok=True)
        if f.exists() and f.stat().st_size > 200_000:
            f.unlink()
        with f.open("a", encoding="utf-8") as fh:
            fh.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')}  {msg}\n")
    except Exception:
        pass


def _int(v):
    return int(v, 0) if isinstance(v, str) else int(v)


def _as_list(v):
    return v if isinstance(v, list) else [v]


def _hex_bytes(s):
    return bytes.fromhex(str(s).replace(" ", "").replace(",", ""))


def base_dir():
    if getattr(sys, "frozen", False):  # corriendo como .exe (PyInstaller)
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
    return Path(__file__).resolve().parent


def profile_dirs():
    return [base_dir() / "perfiles", CFG_PATH.parent / "perfiles_en_linea", CFG_PATH.parent / "perfiles"]


def profile_pids(p):
    """Lista de PID del perfil: 'pid' puede ser uno solo o una lista (un perfil para toda una familia)."""
    return [_int(x) for x in _as_list(p["pid"])]


def validate_profile(p):
    """Lanza ValueError con un mensaje claro si el perfil está mal armado."""
    for k in ("nombre", "tipo", "vid", "pid", "pedido", "respuesta"):
        if k not in p:
            raise ValueError(f"falta el campo '{k}'")
    if p["tipo"] not in KIND_LABEL:
        raise ValueError(f"tipo '{p['tipo']}' no válido (usá: {', '.join(KIND_LABEL)})")
    _int(p["vid"])
    if not profile_pids(p):
        raise ValueError("'pid' está vacío")
    [_int(x) for x in p.get("usage_pages", [])]
    for k in ("timeout_ms", "lecturas", "espera_total_ms", "conservar_s"):
        if k in p and int(p[k]) < 1:
            raise ValueError(f"'{k}' tiene que ser mayor que 0")
    size = int(p.get("report_size", 64))
    ped, resp = p["pedido"], p["respuesta"]
    _int(ped.get("report_id", 0))
    data = _hex_bytes(ped["datos"])
    off = int(ped.get("offset_datos", 2))
    if off < 1 or off + len(data) > size:
        raise ValueError("el pedido no entra en report_size")
    cs = ped.get("checksum")
    if cs:
        tipo_cs = cs.get("tipo", "suma")
        if tipo_cs not in ("suma", "suma16"):
            raise ValueError("checksum: los tipos soportados son 'suma' y 'suma16'")
        ancho = 2 if tipo_cs == "suma16" else 1
        if not 0 <= int(cs["offset"]) <= size - ancho:
            raise ValueError("checksum: 'offset' fuera del paquete")
        int(cs.get("desde", off))
    if ped.get("tipo", "output") not in ("output", "feature"):
        raise ValueError("pedido: 'tipo' tiene que ser 'output' o 'feature'")
    if int(ped.get("espera_ms", 0)) < 0:
        raise ValueError("pedido: 'espera_ms' no puede ser negativo")
    if resp.get("lectura", "input") not in ("input", "feature"):
        raise ValueError("respuesta: 'lectura' tiene que ser 'input' o 'feature'")
    volt = resp.get("voltaje")
    if volt:
        bs = volt.get("bytes")
        if not isinstance(bs, list) or len(bs) != 2 or not all(0 <= int(b) < size for b in bs):
            raise ValueError("respuesta: 'voltaje.bytes' son dos posiciones dentro del paquete, ej. [4, 5]")
        if volt.get("orden", "grande") not in ("grande", "chico"):
            raise ValueError("respuesta: 'voltaje.orden' es 'grande' o 'chico'")
        curva = volt.get("curva")
        if not isinstance(curva, list) or len(curva) < 2:
            raise ValueError("respuesta: 'voltaje.curva' necesita al menos 2 puntos [mV, %]")
        for a, b in zip(curva, curva[1:]):
            if not int(a[0]) > int(b[0]) or not int(a[1]) >= int(b[1]):
                raise ValueError("respuesta: 'voltaje.curva' va de mayor a menor voltaje (y de mayor a menor porcentaje)")
        if not all(0 <= int(pt[1]) <= 100 for pt in curva):
            raise ValueError("respuesta: los porcentajes de 'voltaje.curva' van de 0 a 100")
    elif not 0 <= int(resp["bateria_byte"]) < size:
        raise ValueError("respuesta: 'bateria_byte' fuera del paquete")
    for k, v in (resp.get("ausente") or {}).items():
        if not 0 <= int(k) < size:
            raise ValueError(f"respuesta: posición {k} de 'ausente' fuera del paquete")
        [_int(x) for x in _as_list(v)]
    if "presencia_byte" in resp and not 0 <= int(resp["presencia_byte"]) < size:
        raise ValueError("respuesta: 'presencia_byte' fuera del paquete")
    if "mascara" in resp:
        _int(resp["mascara"])
    esc = resp.get("escala")
    if esc and not float(esc["max"]) > float(esc["min"]):
        raise ValueError("respuesta: 'escala' necesita max mayor que min")
    tabla = resp.get("tabla")
    if tabla is not None:
        if not isinstance(tabla, dict) or not tabla:
            raise ValueError("respuesta: 'tabla' tiene que ser { \"valor\": porcentaje, ... }")
        for k, v in tabla.items():
            _int(k)
            if not 0 <= int(v) <= 100:
                raise ValueError("respuesta: los porcentajes de 'tabla' van de 0 a 100")
    for k, v in (resp.get("coincide") or {}).items():
        if not 0 <= int(k) < size:
            raise ValueError(f"respuesta: posición {k} de 'coincide' fuera del paquete")
        [_int(x) for x in _as_list(v)]
    carga = p.get("carga")
    if carga:
        if not 0 <= int(carga["byte"]) < size:
            raise ValueError("carga: 'byte' fuera del paquete")
        if "valores" in carga:
            [_int(x) for x in _as_list(carga["valores"])]
        else:
            _int(carga.get("mascara", 0x80))
    if p.get("nivel_al_cargar", "ultimo") != "ultimo":
        raise ValueError("'nivel_al_cargar' solo puede ser 'ultimo'")


def get_profiles():
    global _profiles
    if _profiles is None:
        found = {}
        for d in profile_dirs():
            if not d.is_dir():
                continue
            for f in sorted(d.glob("*.json")):
                try:
                    p = json.loads(f.read_text(encoding="utf-8"))
                    if p.get("activo", True) is False:
                        found.pop(f.stem, None)
                        continue
                    validate_profile(p)
                    # un perfil bajado más viejo no tiene que borrar la detección por cable
                    previo = found.get(f.stem, {})
                    for k in ("pid_cable", "nivel_al_cargar"):
                        if k in previo:
                            p.setdefault(k, previo[k])
                    found[f.stem] = p
                except Exception as e:
                    log(f"perfil {f.name}: {e}")
        _hold_s.clear()
        _last_when_charging.clear()
        for p in found.values():
            if "conservar_s" in p:
                _hold_s[p["nombre"]] = int(p["conservar_s"])
            if p.get("nivel_al_cargar") == "ultimo":
                _last_when_charging.add(p["nombre"])
        _profiles = found
    return _profiles


def reload_profiles():
    global _profiles
    _profiles = None
    _next_try.clear()
    _logged.clear()
    _unexpected.clear()
    especiales.reiniciar()


def build_request(p):
    size = int(p.get("report_size", 64))
    ped = p["pedido"]
    buf = bytearray(size)
    buf[0] = _int(ped.get("report_id", 0))
    data = _hex_bytes(ped["datos"])
    off = int(ped.get("offset_datos", 2))
    buf[off:off + len(data)] = data
    cs = ped.get("checksum")
    if cs:
        desde = int(cs.get("desde", off))
        o = int(cs["offset"])
        if cs.get("tipo", "suma") == "suma16":   # suma de 16 bits, guardada en dos bytes (el bajo primero)
            total = sum(buf[desde:]) & 0xFFFF
            buf[o], buf[o + 1] = total & 0xFF, total >> 8
        else:
            buf[o] = sum(buf[desde:]) & 0xFF
    return bytes(buf)


def _is_charging(p, resp):
    c = p.get("carga")
    if not c:
        return False
    i = int(c["byte"])
    if i >= len(resp):
        return False
    if "valores" in c:
        return resp[i] in {_int(x) for x in _as_list(c["valores"])}
    return bool(resp[i] & _int(c.get("mascara", 0x80)))


def volt_to_percent(curva, mv):
    """Porcentaje a partir de una curva [[mV, %], ...] ordenada de mayor a menor (interpolación lineal
    entre puntos, igual que HeadsetControl)."""
    pts = [(int(a), int(b)) for a, b in curva]
    if mv >= pts[0][0]:
        return pts[0][1]
    for (v0, p0), (v1, p1) in zip(pts, pts[1:]):
        if mv >= v1:
            return p1 + int((mv - v1) / (v0 - v1) * (p0 - p1))
    return pts[-1][1]


def parse_reply(p, resp):
    """None si no es la respuesta esperada; si lo es: (nivel o None, cargando, presente)."""
    r = p["respuesta"]
    volt = r.get("voltaje")
    idx = max(int(b) for b in volt["bytes"]) if volt else int(r["bateria_byte"])
    if len(resp) <= idx:
        return None
    for k, v in (r.get("coincide") or {}).items():
        i = int(k)
        if i >= len(resp) or resp[i] not in {_int(x) for x in _as_list(v)}:
            return None
    aus = r.get("ausente")   # si TODAS estas posiciones valen eso, el dispositivo está apagado o fuera de alcance
    if aus and all(int(k) < len(resp) and resp[int(k)] in {_int(x) for x in _as_list(v)} for k, v in aus.items()):
        return (None, False, False)
    if "presencia_byte" in r:  # 0 = el dispositivo está apagado o dormido
        i = int(r["presencia_byte"])
        if i >= len(resp):
            return None
        if resp[i] == 0:
            return (None, False, False)
    if volt:   # el equipo informa el voltaje de la batería: se pasa a % con la curva del perfil
        hi, lo = (int(b) for b in volt["bytes"])
        if volt.get("orden", "grande") == "chico":
            hi, lo = lo, hi
        mv = (resp[hi] << 8) | resp[lo]
        if mv > int(volt.get("max_mv", 5000)):    # no es un voltaje de batería: es otro paquete
            return None
        if mv < int(volt["curva"][-1][0]):        # por debajo de la curva: apagado o sin lectura válida
            return (None, False, False)
        return (volt_to_percent(volt["curva"], mv), _is_charging(p, resp), True)
    lvl = int(resp[idx]) & _int(r.get("mascara", 0xFF))
    if not int(r.get("min", 0)) <= lvl <= int(r.get("max", 100)):
        return None
    if r.get("tabla") is not None:    # valor crudo -> porcentaje (ej. niveles 0 a 4 -> 0, 25, 50, 75, 100)
        tabla = {_int(k): int(v) for k, v in r["tabla"].items()}
        if lvl not in tabla:
            return None
        lvl = tabla[lvl]
    elif r.get("escala"):             # el equipo informa en otra escala (ej. 0x64 a 0x9A): se pasa a 0-100
        lo, hi = float(r["escala"]["min"]), float(r["escala"]["max"])
        lvl = int(round(max(0.0, min(1.0, (lvl - lo) / (hi - lo))) * 100))
    return (lvl, _is_charging(p, resp), True)


def read_profile(hid, p, candidates):
    """Prueba cada interfaz del dongle que coincida con el perfil. Devuelve un Dev o None.
    Si el dongle manda otros paquetes antes de la respuesta, lee hasta 'lecturas' veces."""
    iface = p.get("interfaz")
    pages = {_int(x) for x in p.get("usage_pages", [])}
    size = int(p.get("report_size", 64))
    timeout = int(p.get("timeout_ms", 1500))
    reads = int(p.get("lecturas", 1))
    total = int(p.get("espera_total_ms", timeout * reads)) / 1000.0
    req = build_request(p)
    feature_tx = p["pedido"].get("tipo", "output") == "feature"      # pedido por feature report (SET_FEATURE)
    feature_rx = p["respuesta"].get("lectura", "input") == "feature"  # respuesta por feature report (GET_FEATURE)
    espera = int(p["pedido"].get("espera_ms", 0)) / 1000.0
    rid = _int(p["pedido"].get("report_id", 0))
    extra = []
    for d in candidates:
        if iface is not None and d["interface_number"] != int(iface):
            continue
        if pages and d["usage_page"] not in pages:
            continue
        dev = hid.device()
        try:
            dev.open_path(d["path"])
            if (dev.send_feature_report(req) if feature_tx else dev.write(req)) < 0:
                continue
            if espera:
                time.sleep(espera)
            end = time.monotonic() + total
            for _ in range(reads):
                left = int((end - time.monotonic()) * 1000)
                if left <= 0:
                    break
                if feature_rx:
                    try:
                        resp = dev.get_feature_report(rid, size)
                    except Exception:
                        resp = None
                    if not resp:
                        time.sleep(min(0.1, left / 1000.0))
                        continue
                else:
                    resp = dev.read(size, min(timeout, left))
                if not resp:
                    continue
                r = parse_reply(p, resp)
                if r is not None:
                    lvl, charging, present = r
                    if not present:
                        return Dev(p["nombre"], p["tipo"], None, False, "apagado")
                    return Dev(p["nombre"], p["tipo"], lvl, charging, "ok")
                extra.append(bytes(resp[:16]).hex(" "))
        except Exception as e:
            log(f"{p['nombre']}: {e}")
        finally:
            try:
                dev.close()
            except Exception:
                pass
    if extra:  # contestó, pero no como dice el perfil: dejar el último paquete para diagnosticar
        n = _unexpected.get(p["nombre"], 0)
        if n < 3:
            _unexpected[p["nombre"]] = n + 1
            log(f"{p['nombre']}: respuesta que no encaja con el perfil: {extra[-1]}")
    return None


_cable_logged = set()


def read_hid():
    try:
        import hid
    except ImportError:
        log("falta hidapi (pip install hidapi): no se leen los dispositivos 2,4 GHz")
        return []
    try:
        devices = hid.enumerate()
    except Exception as e:
        log(f"enumerate: {e}")
        return []
    now = time.monotonic()
    due, por_cable = [], []
    for pid_, p in get_profiles().items():
        # con el cable puesto algunos equipos aparecen con otro PID y el dongle deja de contestar
        cable = p.get("pid_cable")
        if cable and any(d["vendor_id"] == _int(p["vid"]) and d["product_id"] == _int(cable) for d in devices):
            if p["nombre"] not in _cable_logged:
                _cable_logged.add(p["nombre"])
                log(f"{p['nombre']}: cable detectado")
            por_cable.append(Dev(p["nombre"], p["tipo"], None, True, "ok"))
            _next_try.pop(pid_, None)
            continue
        if now < _next_try.get(pid_, 0):
            continue
        vid, pids = _int(p["vid"]), set(profile_pids(p))
        cands = [d for d in devices if d["vendor_id"] == vid and d["product_id"] in pids]
        if cands:  # si el dongle no está conectado, no hay nada que hacer
            due.append((pid_, p, cands))
    if not due:
        return por_cable

    def work(item):
        _, p, cands = item
        try:
            return read_profile(hid, p, cands)
        except Exception as e:
            log(f"perfil {item[0]}: {e}")
            return None

    # en paralelo: un dispositivo dormido que tarda en contestar no frena a los demás
    with ThreadPoolExecutor(max_workers=len(due)) as ex:
        results = list(ex.map(work, due))
    out = por_cable
    for (pid_, _, _), r in zip(due, results):
        if r:
            out.append(r)
            _next_try.pop(pid_, None)
        else:
            _next_try[pid_] = now + RETRY_S  # está pero no contesta: no insistir cada segundo
    return out


def read_demo():
    return [Dev(tr("Teclado") + " (demo)", "keyboard", 100, True), Dev(tr("Mouse") + " (demo)", "mouse", 74), Dev(tr("Auriculares") + " (demo)", "headset", 58)]


_bt = {"t": 0.0, "data": [], "busy": False}
_last_seen = {}  # nombre -> (item, momento)


def bluetooth_cached():
    """Devuelve el último resultado de Bluetooth y, si está viejo, lo renueva en segundo plano
    (PowerShell tarda unos segundos y no debe frenar la actualización de los demás)."""
    if not _bt["busy"] and time.monotonic() - _bt["t"] >= BT_EVERY_S:
        _bt["busy"] = True

        def work():
            try:
                _bt["data"] = read_bluetooth()
            finally:
                _bt["t"] = time.monotonic()
                _bt["busy"] = False

        threading.Thread(target=work, daemon=True).start()
    return _bt["data"]


def collect(demo=False):
    if demo:
        return read_demo()
    now = time.monotonic()
    seen, result = set(), []
    # los Logitech que ya tienen perfil .json no se leen dos veces
    con_perfil = {pid for p in get_profiles().values() if _int(p["vid"]) == especiales.LOGI for pid in profile_pids(p)}
    fuentes = ([(i, "Bluetooth") for i in bluetooth_cached()] + [(i, "2.4 GHz") for i in read_hid()]
               + [(i, None) for i in especiales.leer(con_perfil, log)] + [(i, None) for i in joysticks.leer(log)])
    for item, via in fuentes:
        d = Dev(*item)
        if via and d.via is None:
            d = d._replace(via=via)
        if d.name in seen:
            continue
        seen.add(d.name)
        if d.estado == "apagado":
            d = d._replace(level=_last_level.get(d.name))  # apagado: el último valor conocido, atenuado
        elif d.charging and d.name in _last_when_charging and d.name in _last_level:
            d = d._replace(level=_last_level[d.name])      # cargando informa un valor fijo: usar el último real
        elif not d.charging and d.level is not None:
            _last_level[d.name] = d.level
        result.append(d)
        _last_seen[d.name] = (d, now)
    # una lectura fallida no tiene que hacer parpadear la pastilla
    for name, (d, t) in list(_last_seen.items()):
        if name in seen:
            continue
        age = now - t
        if age < _hold_s.get(name, HOLD_S):
            if age > CHARGE_HOLD_S and d.charging:
                d = d._replace(charging=False)
            result.append(d._replace(estado="sin_respuesta") if age > STALE_AFTER_S and d.estado == "ok" else d)
        else:
            del _last_seen[name]
    return result


# ---------------------------------------------------------------- historial

def fmt_remaining(hours):
    """Texto corto para el tiempo restante, ej. '≈ 45 min', '≈ 7 h 30 min', '≈ 2 d 4 h'."""
    m = int(round(hours * 60))
    if m < 60:
        return f"≈ {max(m, 1)} min"
    if m < 10 * 60:
        h, mm = divmod(m, 60)
        mm = int(round(mm / 5.0)) * 5
        if mm == 60:
            h, mm = h + 1, 0
        return f"≈ {h} h {mm} min" if mm else f"≈ {h} h"
    if m < 48 * 60:
        return f"≈ {int(round(m / 60.0))} h"
    d, rest = divmod(m, 24 * 60)
    hh = int(round(rest / 60.0))
    if hh == 24:
        d, hh = d + 1, 0
    return f"≈ {d} d {hh} h" if hh else f"≈ {d} d"


class HistoryStore:
    """Guarda cómo va bajando (y subiendo) la batería de cada dispositivo.

    Por dispositivo es una lista de muestras [segundos_epoch, nivel, cargando(0/1)]. Solo se anota
    cuando cambia el nivel o el estado de carga (y cada tanto aunque no cambie, para que el gráfico
    muestre una línea plana). Se guardan los últimos 14 días en %APPDATA%\\BateryPeek\\historial.json.
    """

    def __init__(self, path, persist=True):
        self.path, self.persist = path, persist
        self.data = {}        # nombre -> lista de muestras
        self._est = {}        # nombre -> horas restantes (o None)
        self._dirty = False
        self._last_save = time.monotonic()
        self.version = 0      # sube cuando cambia alguna estimación (para repintar las tarjetas)
        self._load()

    # ---- disco
    def _load(self):
        if not self.persist:
            return
        try:
            raw = json.loads(Path(self.path).read_text(encoding="utf-8"))
            cutoff = time.time() - HISTORY_KEEP_S
            for name, pts in raw.get("dispositivos", {}).items():
                clean = []
                for p in pts:
                    try:
                        t, lv, ch = float(p[0]), int(p[1]), int(bool(p[2]))
                    except Exception:
                        continue
                    if t >= cutoff and 0 <= lv <= 100 and (not clean or t >= clean[-1][0]):
                        clean.append([t, lv, ch])
                if clean:
                    self.data[str(name)] = clean
        except FileNotFoundError:
            pass
        except Exception as e:
            log(f"No se pudo leer el historial: {e}")
        for name in self.data:
            self._est[name] = self._compute(self.data[name])

    def save(self, force=False):
        if not self.persist or not (self._dirty or force):
            return
        try:
            p = Path(self.path)
            p.parent.mkdir(parents=True, exist_ok=True)
            tmp = p.with_suffix(".tmp")
            tmp.write_text(json.dumps({"v": 1, "dispositivos": self.data}, separators=(",", ":")),
                           encoding="utf-8")
            os.replace(tmp, p)
            self._dirty = False
        except Exception as e:
            log(f"No se pudo guardar el historial: {e}")
        self._last_save = time.monotonic()

    # ---- datos
    def record(self, items, now=None):
        """Se llama con la lista de dispositivos de cada actualización."""
        now = time.time() if now is None else now
        cutoff = now - HISTORY_KEEP_S
        for d in items:
            if d.estado != "ok" or d.level is None:
                continue  # apagado o sin respuesta: el valor puede ser viejo, no se anota
            pts = self.data.setdefault(d.name, [])
            ch = int(bool(d.charging))
            last = pts[-1] if pts else None
            if last and last[1] == d.level and last[2] == ch and now - last[0] < HISTORY_REPEAT_S:
                continue
            pts.append([now, int(d.level), ch])
            while pts and pts[0][0] < cutoff:
                pts.pop(0)
            self._dirty = True
            new = self._compute(pts)
            if new != self._est.get(d.name):
                self._est[d.name] = new
                self.version += 1
        if self._dirty and time.monotonic() - self._last_save >= HISTORY_SAVE_S:
            self.save()

    def names(self):
        return sorted(self.data)

    def series(self, name, hours):
        """Muestras de las últimas `hours` horas (más una anterior, para que la línea llegue al borde)."""
        pts = self.data.get(name, [])
        t0 = time.time() - hours * 3600
        out = [p for p in pts if p[0] >= t0 - HISTORY_GAP_S]
        return out

    def time_to_full(self, name):
        """Horas para llegar a 100% según cómo viene subiendo en esta carga."""
        run = []
        for q in reversed(self.data.get(name, [])):
            if not q[2] or (run and run[-1][0] - q[0] > HISTORY_GAP_S):
                break
            run.append(q)
        if len(run) < 2 or run[0][1] >= 100:
            return None
        rise, span = run[0][1] - run[-1][1], run[0][0] - run[-1][0]
        return (100 - run[0][1]) / rise * span / 3600 if rise >= 2 and span >= 120 else None

    def clear(self, name=None):
        if name:
            self.data.pop(name, None)
            self._est.pop(name, None)
        else:
            self.data.clear()
            self._est.clear()
        self.version += 1
        self._dirty = True
        self.save(force=True)

    def estimate(self, name):
        """Horas que le quedan al dispositivo según cómo viene bajando, o None si todavía no se sabe."""
        return self._est.get(name)

    @staticmethod
    def _compute(pts):
        if not pts or pts[-1][2]:
            return None  # sin datos, o cargando
        run = [pts[-1]]
        for p in reversed(pts[:-1]):
            if p[2]:
                break                              # antes estaba cargando: ahí empieza esta bajada
            if run[-1][0] - p[0] > HISTORY_GAP_S:
                break                              # hueco largo: el ritmo de gasto ya no es confiable
            if p[1] < run[-1][1] - 1:
                break                              # el nivel era más bajo antes: hubo una recarga
            if pts[-1][0] - p[0] > 48 * 3600:
                break                              # alcanza con las últimas 48 horas
            run.append(p)
        run.reverse()
        span, drop = run[-1][0] - run[0][0], run[0][1] - run[-1][1]
        if len(run) < 3 or span < 900 or drop < 2:
            return None
        # regresión lineal (nivel vs. horas): más estable que usar solo los extremos
        xs = [(p[0] - run[0][0]) / 3600.0 for p in run]
        ys = [float(p[1]) for p in run]
        mx, my = sum(xs) / len(xs), sum(ys) / len(ys)
        var = sum((x - mx) ** 2 for x in xs)
        if var <= 0:
            return None
        slope = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / var  # % por hora
        if slope >= -0.05:
            return None
        hours = run[-1][1] / -slope
        return hours if hours <= 24 * 30 else None


HISTORY_PATH = APP_DIR / "historial.json"


# ---------------------------------------------------------------- ajustes

CFG_PATH = APP_DIR / "config.json"
DEFAULT_OFFSET_RIGHT = 330  # si no se puede leer la bandeja: se supone que ocupa hasta esto desde el final de la barra
DEFAULT_GAP = 8            # separación entre la pastilla y la bandeja del sistema
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"


def load_cfg():
    try:
        return json.loads(CFG_PATH.read_text(encoding="utf-8"))
    except Exception:
        return {}


def save_cfg(cfg):
    try:
        CFG_PATH.parent.mkdir(parents=True, exist_ok=True)
        CFG_PATH.write_text(json.dumps(cfg), encoding="utf-8")
    except Exception:
        pass


def autostart_enabled():
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
            winreg.QueryValueEx(k, APP_NAME)
        return True
    except Exception:
        return False


def set_autostart(on):
    try:
        import winreg
        exe = sys.executable
        if getattr(sys, "frozen", False):  # corriendo como .exe
            cmd = f'"{exe}"'
        else:
            pyw = exe.replace("python.exe", "pythonw.exe")
            if not os.path.exists(pyw):
                pyw = exe
            cmd = f'"{pyw}" "{os.path.abspath(__file__)}"'
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as k:
            if on:
                winreg.SetValueEx(k, APP_NAME, 0, winreg.REG_SZ, cmd)
            else:
                winreg.DeleteValue(k, APP_NAME)
    except Exception:
        pass


class DevicePrefs:
    """Preferencias por dispositivo: nombre propio, si se muestra, avisos propios y orden.
    Se guardan en config.json y todo se identifica por el nombre original que informa el dispositivo."""

    def __init__(self, cfg):
        self.cfg = cfg
        if not isinstance(cfg.get("devices"), dict):
            cfg["devices"] = {}
        if not isinstance(cfg.get("device_order"), list):
            cfg["device_order"] = []
        self.data = cfg["devices"]
        self.order = cfg["device_order"]

    def info(self, name):
        v = self.data.get(name)
        return v if isinstance(v, dict) else {}

    def alias(self, name):
        return str(self.info(name).get("alias") or "").strip() or name

    def hidden(self, name):
        return bool(self.info(name).get("hidden"))

    def set(self, name, key, value):
        d = self.data.get(name)
        if not isinstance(d, dict):
            d = self.data[name] = {}
        if value in (None, "", False, 0):
            d.pop(key, None)
        else:
            d[key] = value
        if not d:
            self.data.pop(name, None)
        save_cfg(self.cfg)

    def _pos(self):
        return {n: i for i, n in enumerate(self.order)}

    def view(self, items):
        """Lo que se muestra: sin los ocultos, con los apodos y en el orden elegido."""
        out = [d._replace(name=self.alias(d.name), key=d.name) for d in items if not self.hidden(d.name)]
        pos = self._pos()
        out.sort(key=lambda d: pos.get(d.key, len(pos)))
        return out

    def known(self, items):
        """Nombres originales de los dispositivos que se pueden configurar, en el orden elegido."""
        names = list(dict.fromkeys([d.name for d in items] + list(self.data)))
        pos = self._pos()
        names.sort(key=lambda n: pos.get(n, len(pos)))
        return names

    def move(self, name, delta, names):
        names = list(names)
        if name not in names:
            return
        i = names.index(name)
        j = i + delta
        if not 0 <= j < len(names):
            return
        names[i], names[j] = names[j], names[i]
        self.order[:] = names
        save_cfg(self.cfg)


class Premium:
    """Estado de la licencia. La clave se guarda en config.json y se vuelve a comprobar en cada inicio."""

    def __init__(self, cfg):
        self.cfg = cfg
        self.active, self.info, self.reason = False, {}, None
        self.refresh()

    def refresh(self):
        key = self.cfg.get("license")
        if not key:
            self.active, self.info, self.reason = False, {}, None
            return
        ok, res = licencia.check(key)
        self.active = ok
        self.info = res if ok else {}
        self.reason = None if ok else res

    def activate(self, key):
        ok, res = licencia.check(key)
        if ok:
            self.cfg["license"] = "".join(str(key).split())
            save_cfg(self.cfg)
        self.refresh()
        return ok, res

    def remove(self):
        self.cfg.pop("license", None)
        save_cfg(self.cfg)
        self.refresh()


# ---------------------------------------------------------------- interfaz

class UpdateManager(QObject):
    """Busca versiones nuevas en GitHub Releases y las instala con un clic (solo en el .exe instalado)."""
    changed = pyqtSignal()        # cambió el estado: repintar Ajustes y el menú
    found = pyqtSignal(dict)      # apareció una versión que todavía no se avisó
    _checked = pyqtSignal(object, str, bool)   # info, error, fue_manual
    _downloaded = pyqtSignal(str, str)         # ruta, error

    CHECK_EVERY_S = 6 * 3600

    def __init__(self, cfg):
        super().__init__()
        self.cfg = cfg
        self.info = None
        self.status = ""
        self.busy = False
        self._checked.connect(self._on_checked)
        self._downloaded.connect(self._on_downloaded)

    @property
    def auto(self):
        return bool(self.cfg.get("auto_update", True))

    def set_auto(self, on):
        self.cfg["auto_update"] = bool(on)
        save_cfg(self.cfg)

    @property
    def can_install(self):
        """Solo el .exe instalado se puede reemplazar solo; desde el código se abre la página de la versión."""
        return getattr(sys, "frozen", False) and sys.platform == "win32"

    def due(self):
        return time.time() - float(self.cfg.get("last_update_check", 0)) >= self.CHECK_EVERY_S

    def check(self, manual=False):
        if self.busy:
            return
        self.busy = True
        if manual:
            self.status = tr("Buscando…")
        self.changed.emit()

        def work():
            info, err = None, ""
            try:
                info = actualizador.check(VERSION)
            except actualizador.UpdateError as e:
                err = str(e)
            except Exception as e:
                err = str(e)
            self._checked.emit(info, err, manual)

        threading.Thread(target=work, daemon=True).start()

    def _on_checked(self, info, err, manual):
        self.busy = False
        if err:
            log(f"Actualización: {err}")
            self.status = tr("No se pudo buscar: {e}").format(e=self._error_corto(err)) if manual else ""
        else:
            self.cfg["last_update_check"] = time.time()
            self.info = info
            if info:
                self.status = tr("Hay una versión nueva: {v}").format(v="v" + info["version"])
                if self.cfg.get("update_notified") != info["version"]:
                    self.cfg["update_notified"] = info["version"]
                    self.found.emit(info)
            else:
                self.status = tr("Tenés la última versión.") if manual else ""
            save_cfg(self.cfg)
        self.changed.emit()
        if manual and not self.info:   # el mensaje de "última versión" / error se borra solo
            QTimer.singleShot(7000, self._limpiar_estado)

    @staticmethod
    def _error_corto(err):
        """Los errores de red de Python son larguísimos y técnicos; acá van resumidos."""
        e = str(err).lower()
        if any(k in e for k in ("getaddrinfo", "11001", "unreachable", "refused", "no route", "sin conexión", "reset")):
            return tr("sin conexión a internet")
        if "timed out" in e or "timeout" in e:
            return tr("tardó demasiado")
        e = str(err).replace("\n", " ").strip()
        return e if len(e) <= 48 else e[:45] + "…"

    def _limpiar_estado(self):
        if not self.busy and not self.info and self.status:
            self.status = ""
            self.changed.emit()

    def install(self):
        info = self.info
        if not info or self.busy:
            return
        if not (self.can_install and info.get("url")):
            webbrowser.open(info.get("page") or f"https://github.com/{actualizador.REPO}/releases/latest")
            return
        self.busy = True
        self.status = tr("Descargando {v}…").format(v="v" + info["version"])
        self.changed.emit()

        def work():
            try:
                self._downloaded.emit(actualizador.download(info), "")
            except Exception as e:
                self._downloaded.emit("", str(e))

        threading.Thread(target=work, daemon=True).start()

    def _on_downloaded(self, path, err):
        if err:
            log(f"Actualización: {err}")
            self.busy = False
            self.status = tr("No se pudo actualizar: {e}").format(e=err)
            self.changed.emit()
            return
        self.status = tr("Instalando {v}…").format(v="v" + self.info["version"])
        self.changed.emit()
        try:
            actualizador.launch_installer(path)   # cierra esta app, reemplaza el .exe y la vuelve a abrir
        except Exception as e:
            log(f"Actualización: {e}")
            self.busy = False
            self.status = tr("No se pudo actualizar: {e}").format(e=e)
            self.changed.emit()
            return
        QTimer.singleShot(800, QApplication.quit)


TBInfo = namedtuple("TBInfo", "rect borde visible bandeja")   # barra de tareas en coordenadas de Qt


class Pill(QWidget):
    refresh_requested = pyqtSignal()
    clicked = pyqtSignal()

    PAD, GAP = 16, 26
    LH = 36  # alto "lógico" de la pastilla (antes de aplicar el zoom)
    LW_V, PAD_V, GAP_V, BLOCK_V = 56, 8, 8, 54   # barra vertical (izquierda/derecha): una columna
    MIN_EFF, MARGEN = 0.6, 4   # escala mínima antes de mostrar '+N'; margen contra los bordes
    ZONA_MIN, ESPERA_APPS_S = 90, 6   # hueco mínimo a la izquierda de las apps; segundos esperando leer los íconos
    BAT_W = 28   # ancho de la batería dibujada
    RADIO = 18   # esquinas: rectangular, con las puntas apenas redondeadas

    def __init__(self):
        super().__init__()
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowDoesNotAcceptFocus
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.items = []
        self.menu = None
        self.cfg = load_cfg()
        self.premium = Premium(self.cfg)
        apply_theme(self.cfg.get("accent") if self.premium.active else None)
        apply_level_colors(self.cfg)
        ICON_STYLE["v"] = self.cfg.get("estilo_iconos", "linea")
        self._fs_hidden = False   # oculta por haber un juego a pantalla completa
        self.zoom = float(self.cfg.get("zoom", 1.0))
        self.aplicar_medidas()
        self.set_opacidad(int(self.cfg.get("pill_opacidad", 100)), guardar=False)
        self.eff = self.zoom   # zoom realmente aplicado (puede ser menor por la barra)
        self.LW = 100          # ancho lógico
        self.lh = self.LH      # alto lógico (en barras verticales cambia)
        self.vertical = False
        self.shown, self._extra = [], 0   # dispositivos dibujados y cuántos quedaron en '+N'
        self._m_compact, self._m_labels = False, True
        self._ah_hidden, self._shown_once, self._info_key = False, False, None
        self.font_main = QFont("Segoe UI", 10, QFont.Weight.DemiBold)
        self.font_icon = QFont("Segoe UI Emoji", 11)
        self.font_label = QFont("Segoe UI", 9)
        self.show_labels = bool(self.cfg.get("show_labels", True))
        self._moved = False
        self.on_zoom_changed = None  # lo usa el menú para marcar la opción
        self._drag = None
        self._free_moved = False
        self._zona = self.cfg.get("zona", "der")   # hueco donde vive: derecha (junto a la bandeja) o izquierda de las apps
        self._zona_ef = "der"
        self._esperando = False
        self._t0 = time.monotonic()
        self.history = None   # lo asigna main(): sirve para el tiempo restante del cursor
        self._prev, self._respira, self._bajo, self._fx = None, False, False, 0.0
        self._fx_anim = QVariantAnimation(self)
        self._fx_anim.setDuration(1100)
        self._fx_anim.setStartValue(0.0)
        self._fx_anim.setEndValue(1.0)
        self._fx_anim.valueChanged.connect(self._on_fx)
        self._tick = QTimer(self)   # repinta mientras la luz respira
        self._tick.setInterval(40)
        self._tick.timeout.connect(self.update)
        self._anim = QPropertyAnimation(self, b"pos")   # deslizar la pastilla a su lugar al soltarla
        self._anim.setDuration(220)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._borde = "bottom"      # de qué lado de la pantalla está la barra (ahí va la luz)
        self._claro, self._claro_t = False, 0.0   # la barra de Windows usa el tema claro
        apps_barra.iniciar()
        self.place()

    # ---- geometría de la barra de tareas
    def taskbar_info(self):
        """La barra de tareas en coordenadas de Qt: TBInfo(rect, borde, visible, bandeja),
        o None si no hay forma de saber dónde está."""
        b = barra.leer()
        if b is not None:   # Windows: datos reales de la barra
            if b.rect is None:   # el Explorador se está reiniciando
                return TBInfo(None, None, False, None)
            dpr = QApplication.primaryScreen().devicePixelRatio() or 1.0

            def cv(r):   # píxeles físicos -> píxeles de Qt
                l, t, rr, bb = (round(v / dpr) for v in r)
                return QRect(l, t, rr - l, bb - t)
            return TBInfo(cv(b.rect), b.borde, b.visible, cv(b.bandeja) if b.bandeja else None)
        s = QApplication.primaryScreen()   # sin Windows (pruebas): se deduce de la zona útil
        full, avail = s.geometry(), s.availableGeometry()
        if avail.bottom() < full.bottom():
            return TBInfo(QRect(full.left(), avail.bottom() + 1, full.width(), full.bottom() - avail.bottom()),
                          "bottom", True, None)
        if avail.top() > full.top():
            return TBInfo(QRect(full.left(), full.top(), full.width(), avail.top() - full.top()), "top", True, None)
        if avail.left() > full.left():
            return TBInfo(QRect(full.left(), full.top(), avail.left() - full.left(), full.height()), "left", True, None)
        if avail.right() < full.right():
            return TBInfo(QRect(avail.right() + 1, full.top(), full.right() - avail.right(), full.height()),
                          "right", True, None)
        return None

    @staticmethod
    def _key(info):
        if info is None:
            return None
        r = info.rect.getRect() if info.rect is not None else None
        t = info.bandeja.getRect() if info.bandeja is not None else None
        return (r, info.borde, info.visible, t, Pill._rango_apps(info))

    @staticmethod
    def _rango_apps(info):
        """(dónde empieza, dónde termina) el grupo de íconos de las apps en la barra (coordenadas de Qt), o (None, None)."""
        if info is None or info.rect is None:
            return None, None
        vertical = info.borde in ("left", "right")
        dpr = QApplication.primaryScreen().devicePixelRatio() or 1.0
        tb, ban = info.rect, info.bandeja
        ini = tb.top() if vertical else tb.left()
        lim = (tb.bottom() if vertical else tb.right()) + 1
        if ban is not None:
            lim = ban.top() if vertical else ban.left()
        btn = apps_barra.botones()
        a = apps_barra.inicio_de_apps(btn, round(ini * dpr), round(lim * dpr), vertical)
        b = apps_barra.fin_de_apps(btn, round(ini * dpr), round(lim * dpr), vertical)
        return (None if a is None else round(a / dpr)), (None if b is None else round(b / dpr))

    @staticmethod
    def _fin_apps(info):
        return Pill._rango_apps(info)[1]

    def _eje(self, info, completo=False):
        """(vertical, inicio, fin, limite, grosor): el hueco libre de la barra, recorrido a lo largo.
        Normal: entre el último ícono y la bandeja (o, si la pastilla vive a la izquierda, entre el borde de la
        barra y el primer ícono). completo=True: toda la barra hasta la bandeja (para poder arrastrarla por arriba
        de las apps)."""
        tb = info.rect
        if info.borde in ("left", "right"):
            ini, fin, grosor, vertical = tb.top(), tb.bottom() + 1, tb.width(), True
            ban = info.bandeja.top() if info.bandeja is not None else None
        else:
            ini, fin, grosor, vertical = tb.left(), tb.right() + 1, tb.height(), False
            ban = info.bandeja.left() if info.bandeja is not None else None
        if ban is None:
            ban = fin - min(DEFAULT_OFFSET_RIGHT, int((fin - ini) * 0.4))
        self._zona_ef = "der"
        if completo or not self.evitar:
            return vertical, ini, fin, int(ban), grosor
        a_ini, a_fin = Pill._rango_apps(info)
        if self._zona == "izq" and a_ini is not None and a_ini - ini >= self.ZONA_MIN:
            self._zona_ef = "izq"
            return vertical, ini, fin, int(a_ini), grosor
        if a_fin is not None:   # el lugar libre empieza después del último ícono
            ini = max(ini, a_fin)
        return vertical, ini, fin, int(ban), grosor

    # ---- tamaño: la pastilla se achica sola para entrar en la barra
    def _label_w(self, kind):
        if not self._m_labels:
            return 0
        fm = QFontMetrics(self.font_label)
        return fm.horizontalAdvance(KIND_LABEL.get(kind, tr("Batería"))) + 8

    @property
    def evitar(self):
        """No taparle los íconos a las apps (se puede apagar en Diseño)."""
        return bool(self.cfg.get("evitar_apps", True))

    def _on_fx(self, v):
        self._fx = float(v)
        self.update()

    @property
    def compact(self):
        return self.premium.active and bool(self.cfg.get("compact", False))

    @property
    def hide_fullscreen(self):
        return bool(self.cfg.get("hide_fullscreen", True))   # gratis, activado por defecto

    def _block_w(self, d):
        tw = QFontMetrics(self.font_main).horizontalAdvance("100%")
        label = 0 if self._m_compact else self._label_w(d.kind)
        return 26 + 8 + label + tw

    def _ancho(self, items, modo):
        """Ancho lógico (horizontal) con esos dispositivos. modo: full (con nombre), short, compact."""
        self._m_compact, self._m_labels = modo == "compact", modo == "full"
        if not items:
            return self.PAD * 2 + QFontMetrics(self.font_main).horizontalAdvance(tr("Sin dispositivos"))
        return self.PAD * 2 + sum(self._block_w(d) for d in items) + (len(items) - 1) * self.GAP

    def _extra_w(self, n):
        """Lo que ocupa el '+N' cuando no entran todos los dispositivos."""
        return 0 if n <= 0 else self.GAP + QFontMetrics(self.font_main).horizontalAdvance(f"+{n}")

    def _alto_v(self, n, extra):
        if n == 0:
            return 44
        return self.PAD_V * 2 + n * self.BLOCK_V + (n - 1) * self.GAP_V + (self.GAP_V + 16 if extra else 0)

    def _set(self, modo, shown, extra, w, h, eff):
        self._m_compact, self._m_labels = modo == "compact", modo == "full"
        self.shown, self._extra = shown, extra
        self.LW, self.lh = w, h
        self.eff = max(0.4, eff)
        self.setFixedSize(max(1, int(w * self.eff)), max(1, int(h * self.eff)))

    def _ajustar(self, info):
        """Elige el diseño (con nombre -> sin nombre -> compacto -> '+N') y la escala para que la pastilla
        entre en el grosor y en el largo libre de la barra."""
        items = self.items
        if self.cfg.get("ocultar_apagados"):
            activos = [d for d in items if d.estado == "ok"]
            items = activos or items   # si todos están apagados, se muestran igual
        if self.cfg.get("solo_bajo") and len(items) > 1:
            items = [min(items, key=lambda d: 101 if d.level is None else d.level)]
        if info is None or info.rect is None:
            self.vertical = False
            modo = "compact" if self.compact else ("full" if self.show_labels else "short")
            return self._set(modo, items, 0, self._ancho(items, modo), self.LH, self.zoom)
        vertical, ini, _fin, limite, grosor = self._eje(info)
        disp = max(40, limite - ini - 2 * self.MARGEN)   # largo libre
        z = max(0.4, min(self.zoom, (grosor - 4) / (self.LW_V if vertical else self.LH)))
        self.vertical = vertical
        if vertical:
            h = self._alto_v(len(items), 0)
            if h * z <= disp:
                return self._set("compact", items, 0, self.LW_V, h, z)
            if disp / h >= self.MIN_EFF:
                return self._set("compact", items, 0, self.LW_V, h, min(z, disp / h))
            e = min(z, 0.7)
            for n in range(len(items) - 1, 0, -1):
                h = self._alto_v(n, len(items) - n)
                if h * e <= disp:
                    return self._set("compact", items[:n], len(items) - n, self.LW_V, h, e)
            h = self._alto_v(min(1, len(items)), len(items) - 1)
            return self._set("compact", items[:1], max(0, len(items) - 1), self.LW_V, h, min(e, disp / h))
        modos = ["compact"] if self.compact else (["full", "short", "compact"] if self.show_labels
                                                  else ["short", "compact"])
        base = (self.GAP, self.PAD)
        junto = (min(base[0], 12), min(base[1], 8))
        for modo in modos:
            for self.GAP, self.PAD in (base, junto):
                w = self._ancho(items, modo)
                if w * z <= disp:
                    return self._set(modo, items, 0, w, self.LH, z)
        modo = modos[-1]   # ya quedó con la separación junta
        w = self._ancho(items, modo)
        if disp / w >= self.MIN_EFF:
            return self._set(modo, items, 0, w, self.LH, min(z, disp / w))
        e = min(z, 0.7)
        orden = sorted(items, key=lambda d: 101 if d.level is None else d.level)   # primero los más bajos
        for n in range(len(items) - 1, 0, -1):
            w = self._ancho(orden[:n], modo) + self._extra_w(len(items) - n)
            if w * e <= disp:
                return self._set(modo, orden[:n], len(items) - n, w, self.LH, e)
        w = self._ancho(orden[:1], modo) + self._extra_w(len(items) - 1)
        return self._set(modo, orden[:1], max(0, len(items) - 1), w, self.LH, min(e, disp / w))

    def place(self):
        """Coloca la pastilla DENTRO de la barra de tareas, pegada a la bandeja del sistema.
        Si la barra se oculta sola (autoocultar), la pastilla se esconde con ella."""
        if self._drag is not None:   # no pelear con la mano mientras se arrastra
            return
        self._anim.stop()
        info = self.taskbar_info()
        self._info_key = self._key(info)
        self._borde = info.borde if info is not None and info.borde else "bottom"
        if info is None:   # no se puede saber dónde está la barra: esquina inferior derecha
            self._ah_hidden = False
            self._ajustar(None)
            if not self._free_moved:
                geo = QApplication.primaryScreen().availableGeometry()
                self.move(geo.right() - self.width() - 16, geo.bottom() - self.height() - 8)
            self._sync_visibility()
            return
        if not info.visible or info.rect is None:   # barra oculta: la pastilla también
            self._ah_hidden = True
            self._sync_visibility()
            return
        self._ah_hidden = False
        # recién iniciada la app, se espera a conocer dónde están los íconos para no taparlos
        self._esperando = (self.evitar and sys.platform == "win32" and not apps_barra.botones()
                           and time.monotonic() - self._t0 < self.ESPERA_APPS_S)
        if self._esperando:
            self._sync_visibility()
            return
        antes_t = self.size()
        self._ajustar(info)
        tb = info.rect
        vertical, ini, _fin, limite, _g = self._eje(info)
        largo = self.height() if vertical else self.width()
        if self._zona_ef == "izq":
            pos = ini + max(0, int(self.cfg.get("off_izq", DEFAULT_GAP)))
            pos = max(ini + 2, min(pos, limite - largo))
        else:
            gap = max(0, int(self.cfg.get("gap", DEFAULT_GAP)))
            pos = min(limite - gap - largo, limite - largo)
            pos = max(pos, ini + 2)
        if vertical:
            x, y = tb.left() + (tb.width() - self.width()) // 2, pos
        else:
            x, y = pos, tb.top() + (tb.height() - self.height()) // 2
        x = max(tb.left(), min(x, tb.right() + 1 - self.width()))   # nunca fuera de la barra
        y = max(tb.top(), min(y, tb.bottom() + 1 - self.height()))
        lejos = abs(x - self.x()) + abs(y - self.y())
        if self.isVisible() and self.size() == antes_t and 3 < lejos < 900 and not getattr(self, "_sin_anim", False):
            self._anim.setStartValue(self.pos())
            self._anim.setEndValue(QPoint(x, y))
            self._anim.setDuration(380)
            self._anim.setEasingCurve(QEasingCurve.Type.InOutCubic)
            self._anim.start()
        else:
            self.move(x, y)
        self._sync_visibility()

    def follow(self):
        """Corre varias veces por segundo: si la barra se movió, cambió de tamaño, se ocultó o apareció,
        acomoda la pastilla enseguida."""
        if self._drag is not None:
            return
        self._leer_tema()
        self._sync_fullscreen()
        if self._key(self.taskbar_info()) != self._info_key:
            self.place()

    def _sync_visibility(self):
        hide = self._fs_hidden or self._ah_hidden or self._esperando or bool(self.cfg.get("pill_oculta"))
        if hide and self.isVisible():
            self.hide()
        elif not hide and self._shown_once and not self.isVisible():
            self.show()

    def set_labels(self, on):
        self.show_labels = bool(on)
        self.cfg["show_labels"] = self.show_labels
        save_cfg(self.cfg)
        self.place()
        self.update()

    def set_compact(self, on):
        self.cfg["compact"] = bool(on)
        save_cfg(self.cfg)
        self.place()
        self.update()

    def set_opacidad(self, pct, guardar=True):
        """Transparencia de toda la pastilla (30 a 100 %)."""
        pct = max(30, min(100, int(pct)))
        self.setWindowOpacity(pct / 100.0)
        if guardar:
            self.cfg["pill_opacidad"] = pct
            save_cfg(self.cfg)

    def set_ocultar_pastilla(self, on):
        self.cfg["pill_oculta"] = bool(on)
        save_cfg(self.cfg)
        self._sync_visibility()

    def set_ocultar_apagados(self, on):
        self.cfg["ocultar_apagados"] = bool(on)
        save_cfg(self.cfg)
        self.place()
        self.update()

    def set_solo_bajo(self, on):
        self.cfg["solo_bajo"] = bool(on)
        save_cfg(self.cfg)
        self.place()
        self.update()

    def set_hide_fullscreen(self, on):
        self.cfg["hide_fullscreen"] = bool(on)
        save_cfg(self.cfg)

    @staticmethod
    def _fullscreen_busy():
        """True si hay algo a pantalla completa: un juego, un video (también en el navegador con F11 o el
        botón de pantalla completa), una presentación."""
        if sys.platform != "win32":
            return False
        try:
            import ctypes
            from ctypes import wintypes
            st = ctypes.c_int(0)
            if ctypes.windll.shell32.SHQueryUserNotificationState(ctypes.byref(st)) == 0 \
                    and st.value in (2, 3, 4):   # ocupado a pantalla completa / juego Direct3D / presentación
                return True
            user32 = ctypes.windll.user32
            user32.GetForegroundWindow.restype = wintypes.HWND
            user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
            user32.MonitorFromWindow.argtypes = [wintypes.HWND, wintypes.DWORD]
            user32.MonitorFromWindow.restype = wintypes.HANDLE
            user32.GetMonitorInfoW.argtypes = [wintypes.HANDLE, ctypes.c_void_p]
            user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
            user32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
            user32.IsIconic.argtypes = [wintypes.HWND]
            hwnd = user32.GetForegroundWindow()
            if not hwnd or user32.IsIconic(hwnd):
                return False
            cls = ctypes.create_unicode_buffer(64)
            user32.GetClassNameW(hwnd, cls, 64)
            if cls.value in ("Progman", "WorkerW", "Shell_TrayWnd", "Shell_SecondaryTrayWnd"):
                return False   # el escritorio y la barra no cuentan
            if (user32.GetWindowLongW(hwnd, -16) & 0x00C00000) == 0x00C00000:
                return False   # tiene barra de título: es una ventana común (aunque esté maximizada)

            class MONITORINFO(ctypes.Structure):
                _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT),
                            ("rcWork", wintypes.RECT), ("dwFlags", wintypes.DWORD)]
            r, mi = wintypes.RECT(), MONITORINFO()
            mi.cbSize = ctypes.sizeof(MONITORINFO)
            user32.GetWindowRect(hwnd, ctypes.byref(r))
            if not user32.GetMonitorInfoW(user32.MonitorFromWindow(hwnd, 2), ctypes.byref(mi)):
                return False
            m = mi.rcMonitor   # sin barra de título y tapando todo el monitor = pantalla completa
            return r.left <= m.left and r.top <= m.top and r.right >= m.right and r.bottom >= m.bottom
        except Exception:
            return False

    def set_zoom(self, z):
        self.zoom = max(0.5, min(2.0, float(z)))
        self.cfg["zoom"] = round(self.zoom, 2)
        save_cfg(self.cfg)
        self.place()
        self.update()
        if self.on_zoom_changed:
            self.on_zoom_changed(self.zoom)

    def _sync_fullscreen(self):
        fs = self.hide_fullscreen and self._fullscreen_busy()
        if fs != self._fs_hidden:
            self._fs_hidden = fs
            self._sync_visibility()

    def keep_on_top(self):
        """La barra de tareas también es 'siempre visible': se la gana de nuevo cada tanto."""
        self._sync_fullscreen()
        if self._drag is None:
            self.place()
        if self._fs_hidden or self._ah_hidden:
            return
        if sys.platform == "win32":
            try:
                import ctypes
                from ctypes import wintypes
                f = ctypes.windll.user32.SetWindowPos
                f.argtypes = [wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int,
                              ctypes.c_int, ctypes.c_int, ctypes.c_uint]
                f(int(self.winId()), wintypes.HWND(-1), 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0010 | 0x0040)
            except Exception:
                pass

    def set_items(self, items):
        if items == self.items and self.isVisible():
            return  # nada cambió: no hace falta redibujar
        self._detectar_cambio(items)
        self.items = items
        self._estado_luz()
        self._shown_once = True
        self.place()
        self.update()
        self._tooltip()

    def reset_position(self):
        self.cfg.pop("gap", None)
        self.cfg.pop("offset_right", None)
        self.cfg.pop("off_izq", None)
        self.cfg.pop("zona", None)
        self._zona = "der"
        save_cfg(self.cfg)
        self._free_moved = False
        self.place()

    def _leer_tema(self):
        """Mira cada 3 s si la barra de tareas de Windows está en tema claro u oscuro (la luz se ajusta)."""
        ahora = time.monotonic()
        if ahora - self._claro_t < 3.0:
            return
        self._claro_t = ahora
        claro = False
        if sys.platform == "win32":
            try:
                import winreg
                with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                                    r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize") as k:
                    claro = winreg.QueryValueEx(k, "SystemUsesLightTheme")[0] == 1
            except Exception:
                pass
        if claro != self._claro:
            self._claro = claro
            self.update()

    def _glow(self):
        """Cuánto brilla la luz ahora (0 = normal): destello al conectar/desconectar + 'respiración'."""
        g = 0.0
        if self._fx_anim.state() == QVariantAnimation.State.Running and self.cfg.get("efecto", "destello") == "destello":
            g += math.sin(math.pi * self._fx)
        if self._respira:
            g += 0.35 * (0.5 + 0.5 * math.sin(time.monotonic() * 2.6))
        return min(1.4, g)

    def _op(self):
        """Opacidad del contenido: en el efecto 'parpadeo' titila al conectar o retirar un dispositivo."""
        if self._fx_anim.state() == QVariantAnimation.State.Running and self.cfg.get("efecto", "destello") == "parpadeo":
            return 1.0 - 0.65 * abs(math.sin(self._fx * 3 * math.pi))
        return 1.0

    def _paint_luz(self, p, rect, radio):
        """La luz de la pastilla: un resplandor que entra desde el borde del lado de la pantalla, un halo
        fino por dentro del contorno y una línea brillante. Todo se dibuja DENTRO de la pastilla, así que
        se adapta solo a su tamaño y nunca se sale de la barra de tareas. Con la barra clara, más intensa.
        Se pone roja si hay una batería baja y respira mientras algo carga."""
        claro, g = self._claro, self._glow()
        acento = QColor(LOW) if self._bajo else QColor(CYAN)

        def t(a):
            c = QColor(acento)
            c.setAlpha(max(0, min(255, int(a))))
            return c
        if self.vertical:
            der = self._borde == "right"
            a = QPointF(rect.right() if der else rect.left(), rect.center().y())
            o = QPointF(rect.left() if der else rect.right(), rect.center().y())
        else:
            abajo = self._borde != "top"
            a = QPointF(rect.center().x(), rect.bottom() if abajo else rect.top())
            o = QPointF(rect.center().x(), rect.top() if abajo else rect.bottom())
        fondo = QLinearGradient(a, o)
        fondo.setColorAt(0.0, t((95 if claro else 62) + 120 * g))
        fondo.setColorAt(1.0, t(0))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(fondo))
        p.drawRoundedRect(rect, radio, radio)
        p.setBrush(Qt.BrushStyle.NoBrush)
        base = (90 if claro else 55) + 80 * g
        for i, alpha in enumerate((base, base / 2, base / 4)):
            d = 1.2 * (i + 1)
            r = max(1.0, radio - d)
            p.setPen(QPen(t(alpha), 1.2))
            p.drawRoundedRect(rect.adjusted(d, d, -d, -d), r, r)
        luz = QColor(acento) if claro else acento.lighter(135)
        luz.setAlpha(255 if claro else 235)
        corte = radio * 0.6
        if self.vertical:
            x = a.x() + (-1.6 if self._borde == "right" else 1.6)
            p1, p2 = QPointF(x, rect.top() + corte), QPointF(x, rect.bottom() - corte)
        else:
            y = a.y() + (-1.6 if self._borde != "top" else 1.6)
            p1, p2 = QPointF(rect.left() + corte, y), QPointF(rect.right() - corte, y)
        gr = QLinearGradient(p1, p2)
        gr.setColorAt(0.0, t(0))
        gr.setColorAt(0.5, luz)
        gr.setColorAt(1.0, t(0))
        pen = QPen(QBrush(gr), 2.0 + 1.2 * g)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(pen)
        p.drawLine(p1, p2)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.scale(self.eff, self.eff)  # de acá en adelante dibujamos en coordenadas lógicas
        if self.vertical:
            return self._paint_vertical(p)

        LH, LW = self.lh, self.LW
        rect = QRectF(1, 1, LW - 2, LH - 2)
        p.setOpacity(self.medida("pill_opac") / 100)
        paint_pill_bg(p, rect, self.radio(), self.estilo())
        p.setOpacity(1.0)
        self._paint_luz(p, rect, self.radio())

        cy = LH / 2
        p.setFont(self.font_main)
        if not self.items:
            p.setPen(TEXT)
            p.drawText(rect, Qt.AlignmentFlag.AlignCenter, tr("Sin dispositivos"))
            return

        x = self.PAD
        fm = QFontMetrics(self.font_main)
        tw = fm.horizontalAdvance("100%")
        op = self._op()
        for i, d in enumerate(self.shown):
            if i:
                p.setOpacity(1.0)
                p.setPen(QPen(tint(70), 1))
                sx = x - self.GAP / 2
                p.drawLine(int(sx), int(cy - 9), int(sx), int(cy + 9))
            p.setOpacity((1.0 if d.estado == "ok" else 0.45) * op)  # apagado / inactivo: atenuado
            draw_ring(p, QRectF(x, cy - 13, 26, 26), d)
            x += 34
            if self._m_labels:
                lw = self._label_w(d.kind)
                p.setFont(self.font_label)
                p.setPen(DIM)
                p.drawText(QRectF(x, 0, lw, LH),
                           Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                           KIND_LABEL.get(d.kind, tr("Batería")))
                x += lw
            col = level_color(d.level)
            col = OK if d.charging else level_color(d.level)
            p.setFont(self.font_main)
            p.setPen(col if d.charging or (d.level is not None and d.level <= 30) else TEXT)
            p.drawText(QRectF(x, 0, tw, LH),
                       Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, level_text(d))
            x += tw + self.GAP
        self._paint_extra_h(p, x, cy)
        p.setOpacity(1.0)

    def _paint_extra_h(self, p, x, cy):
        if not self._extra:
            return
        p.setOpacity(1.0)
        p.setPen(QPen(tint(70), 1))
        p.drawLine(int(x - self.GAP / 2), int(cy - 9), int(x - self.GAP / 2), int(cy + 9))
        p.setFont(self.font_main)
        p.setPen(DIM)
        w = QFontMetrics(self.font_main).horizontalAdvance(f"+{self._extra}")
        p.drawText(QRectF(x, 0, w, self.lh), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                   f"+{self._extra}")

    def medida(self, key):
        lo, hi, base = next((m[2], m[3], m[4]) for m in MEDIDAS if m[0] == key)
        try:
            return max(lo, min(hi, int(self.cfg.get(key, base))))
        except (TypeError, ValueError):
            return base

    def radio(self):
        if "pill_radio" not in self.cfg and self.estilo() in RECTOS:
            return 4
        return self.medida("pill_radio")

    def aplicar_medidas(self):
        self.LH, self.GAP, self.PAD = self.medida("pill_alto"), self.medida("pill_sep"), self.medida("pill_margen")

    def estilo(self):
        e = self.cfg.get("pill_estilo", "anillos")
        return e if self.premium.active or e in GRATIS else "anillos"

    def _paint_vertical(self, p):
        """Barra de tareas a la izquierda o a la derecha: una columna (ícono, batería y porcentaje)."""
        LW, LH = self.LW, self.lh
        rect = QRectF(1, 1, LW - 2, LH - 2)
        p.setOpacity(self.medida("pill_opac") / 100)
        paint_pill_bg(p, rect, self.radio(), self.estilo())
        p.setOpacity(1.0)
        self._paint_luz(p, rect, self.radio())
        if not self.shown:
            draw_kind_icon(p, "other", QRectF(LW / 2 - 9, LH / 2 - 9, 18, 18), DIM)
            return
        op = self._op()
        y = self.PAD_V
        for i, d in enumerate(self.shown):
            if i:
                p.setOpacity(1.0)
                p.setPen(QPen(tint(70), 1))
                sy = int(y - self.GAP_V / 2)
                p.drawLine(int(LW / 2 - 9), sy, int(LW / 2 + 9), sy)
            p.setOpacity((1.0 if d.estado == "ok" else 0.45) * op)
            col = level_color(d.level)
            draw_ring(p, QRectF(LW / 2 - 15, y + 1, 30, 30), d)
            p.setFont(self.font_main)
            p.setPen(col if d.level is not None and d.level <= 30 else TEXT)
            p.drawText(QRectF(0, y + 33, LW, 18), Qt.AlignmentFlag.AlignCenter, level_text(d))
            y += self.BLOCK_V + self.GAP_V
        if self._extra:
            p.setOpacity(1.0)
            p.setPen(QPen(tint(70), 1))
            sy = int(y - self.GAP_V / 2)
            p.drawLine(int(LW / 2 - 9), sy, int(LW / 2 + 9), sy)
            p.setFont(self.font_main)
            p.setPen(DIM)
            p.drawText(QRectF(0, y, LW, 16), Qt.AlignmentFlag.AlignCenter, f"+{self._extra}")
        p.setOpacity(1.0)

    # ---- efectos al conectar / retirar, luz que respira, aviso en el cursor
    def set_cfg(self, key, value):
        """Cambia un ajuste de la pastilla (estilo, colores, efectos…) y lo aplica al instante."""
        self.cfg[key] = value
        save_cfg(self.cfg)
        if key.startswith("col_"):
            apply_level_colors(self.cfg)
        elif key == "estilo_iconos":
            ICON_STYLE["v"] = value
        elif key == "sonido" and value:
            self._sonido(True)
        self._estado_luz()
        self.place()
        self.update()

    def _detectar_cambio(self, items):
        act = {d.key or d.name: d.estado != "apagado" for d in items}
        if self._prev is not None and time.monotonic() - self._t0 > 20:   # no al arrancar
            nuevos = [n for n, on in act.items() if on and not self._prev.get(n, False)]
            idos = [n for n, on in self._prev.items() if on and not act.get(n, False)]
            if nuevos or idos:
                self._efecto(bool(nuevos))
        self._prev = act

    def _efecto(self, conectado):
        if self.cfg.get("efecto", "destello") != "ninguno" and self.isVisible():
            self._fx_anim.stop()
            self._fx_anim.start()
        if self.cfg.get("sonido", False):
            self._sonido(conectado)

    @staticmethod
    def _sonido(conectado):
        try:
            import winsound
            winsound.PlaySound("DeviceConnect" if conectado else "DeviceDisconnect",
                               winsound.SND_ALIAS | winsound.SND_ASYNC)
        except Exception:
            QApplication.beep()

    def _estado_luz(self):
        carga = any(d.charging for d in self.items)
        self._bajo = bool(self.cfg.get("luz_baja", True)) and any(
            d.level is not None and d.level <= 15 and not d.charging and d.estado == "ok" for d in self.items)
        self._respira = bool(self.cfg.get("luz_animada", True)) and (carga or self._bajo)
        if self._respira and not self._tick.isActive():
            self._tick.start()
        elif not self._respira and self._tick.isActive():
            self._tick.stop()

    def _tooltip(self):
        lineas = []
        for d in self.items:
            s = f"{d.name}: {level_text(d)}" + (" ⚡" if d.charging else "")
            if self.history is not None and d.estado == "ok" and not d.charging:
                rem = self.history.estimate(d.key or d.name)
                if rem:
                    s += "  ·  " + tr("{t} restantes").format(t=fmt_remaining(rem))
            lineas.append(s)
        self.setToolTip("\n".join(lineas))

    # ---- tamaño con Ctrl + rueda
    def wheelEvent(self, e):
        if e.modifiers() & Qt.KeyboardModifier.ControlModifier:
            step = 0.05 if e.angleDelta().y() > 0 else -0.05
            self.set_zoom(self.zoom + step)
            e.accept()

    # ---- arrastrar (solo a lo largo de la barra) y menú
    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self._press = e.globalPosition().toPoint()
            self._moved = False
            self._drag = e.globalPosition().toPoint() - self.frameGeometry().topLeft()
            self._anim.stop()
            self._info_drag = self.taskbar_info()   # se consulta una sola vez: hacerlo en cada movimiento traba

    def _deslizar(self):
        """Resorte amortiguado hacia el mouse, a ~120 cuadros por segundo."""
        ahora = time.perf_counter()
        dt = min(0.03, ahora - self._t_suave)
        self._t_suave = ahora
        self._vx += ((self._meta.x() - self._fx) * 520 - self._vx * 42) * dt
        self._vy += ((self._meta.y() - self._fy) * 520 - self._vy * 42) * dt
        self._fx += self._vx * dt
        self._fy += self._vy * dt
        self.move(round(self._fx), round(self._fy))

    def _ir_a(self, punto):
        if not hasattr(self, "_suave"):
            self._suave = QTimer(self)
            self._suave.setTimerType(Qt.TimerType.PreciseTimer)
            self._suave.timeout.connect(self._deslizar)
        self._meta = punto
        if not self._suave.isActive():
            self._fx, self._fy, self._t_suave = float(self.x()), float(self.y()), time.perf_counter()
            self._vx = self._vy = 0.0
            self._suave.start(8)

    def mouseMoveEvent(self, e):
        if self._drag is None or not (e.buttons() & Qt.MouseButton.LeftButton):
            return
        gp = e.globalPosition().toPoint()
        if (gp - self._press).manhattanLength() > 4 and not self._moved:
            self._moved = True
            self.setWindowOpacity(0.8)   # se nota que se está moviendo
        pos = gp - self._drag
        info = self._info_drag
        if info is None or info.rect is None:
            self._ir_a(pos)
            self._free_moved = True
            return
        vertical, ini, _fin, limite, _g = self._eje(info, completo=True)
        largo = self.height() if vertical else self.width()
        a = pos.y() if vertical else pos.x()
        a = max(ini + 2, min(a, limite - largo))   # por toda la barra (también por arriba de las apps), sin pasar a la bandeja
        self._ir_a(QPoint(self.x(), a) if vertical else QPoint(a, self.y()))

    def mouseReleaseEvent(self, e):
        self.setWindowOpacity(1.0)
        if hasattr(self, "_suave") and self._suave.isActive():
            self._suave.stop()
            self.move(self._meta)
        if self._drag is not None and self._moved:
            self._drag = None
            self._soltar()
            return
        if self._drag is not None and not self._moved and e.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit()
        self._drag = None

    def _soltar(self):
        """Al soltar: si la pastilla quedó encima de las apps, no se queda ahí; pasa al hueco libre más cercano
        (junto a la bandeja o, si hay lugar, a la izquierda de las apps). Si quedó en un hueco, se queda donde está."""
        info = self.taskbar_info()
        if info is None or info.rect is None:
            save_cfg(self.cfg)
            return
        vertical, ini, _f, tray, _g = self._eje(info, completo=True)
        a_ini, a_fin = self._rango_apps(info)
        largo = self.height() if vertical else self.width()
        pos = self.y() if vertical else self.x()
        if not self.evitar:   # libre: se queda donde la soltás
            self.cfg["zona"], self.cfg["gap"] = "der", max(0, int(tray - (pos + largo)))
            self._zona = "der"
            save_cfg(self.cfg)
            self.place()
            return
        izq_ok = a_ini is not None and a_ini - ini >= self.ZONA_MIN
        solapa = a_ini is not None and a_fin is not None and pos < a_fin and pos + largo > a_ini
        if solapa:
            izq = izq_ok and pos + largo / 2 < (a_ini + a_fin) / 2
        else:
            izq = izq_ok and pos + largo <= a_ini
        if izq:
            off = (a_ini - self.MARGEN - largo - ini) if solapa else (pos - ini)
            self.cfg["zona"], self.cfg["off_izq"] = "izq", max(0, int(off))
        else:
            gap = (tray - (a_fin + self.MARGEN + largo)) if solapa else (tray - (pos + largo))
            self.cfg["zona"], self.cfg["gap"] = "der", max(DEFAULT_GAP if solapa else 0, int(gap))
        self._zona = self.cfg["zona"]
        save_cfg(self.cfg)
        antes = self.pos()
        self._sin_anim = True
        self.place()
        self._sin_anim = False
        despues = self.pos()
        if antes != despues:   # desliza hasta su lugar en vez de saltar
            self.move(antes)
            self._anim.stop()
            self._anim.setStartValue(antes)
            self._anim.setEndValue(despues)
            self._anim.setDuration(450)
            self._anim.setEasingCurve(QEasingCurve.Type.OutBack)
            self._anim.start()

    def contextMenuEvent(self, e):
        if self.menu:
            self.menu.exec(e.globalPos())


class Panel(QWidget):
    """Ventana tipo UI con el detalle de cada dispositivo. Se cierra sola al hacer clic afuera."""
    W, ROW, HEAD, FOOT, PAD = 300, 46, 8, 26, 14
    open_app = pyqtSignal()

    def __init__(self):
        super().__init__()
        self.setWindowFlags(Qt.WindowType.Popup | Qt.WindowType.FramelessWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.items = []
        self.updated_at = ""
        self._anchor = None
        self.f_title = QFont("Segoe UI", 10, QFont.Weight.DemiBold)
        self.f_name = QFont("Segoe UI", 10, QFont.Weight.DemiBold)
        self.f_sub = QFont("Segoe UI", 8)
        self.f_icon = QFont("Segoe UI Emoji", 14)
        self._resize()

    def _resize(self):
        rows = max(1, len(self.items))
        self.setFixedSize(self.W, self.HEAD + rows * self.ROW + self.FOOT)

    def set_items(self, items):
        self.items = items
        self.updated_at = time.strftime("%H:%M:%S")
        self._resize()
        if self.isVisible():
            self._reposition()
        self.update()

    def _reposition(self):
        a = self._anchor
        if a is None:
            return
        g = a.frameGeometry()
        scr = QApplication.screenAt(g.center()) or QApplication.primaryScreen()
        full = scr.geometry()
        if getattr(a, "vertical", False):   # barra a la izquierda o a la derecha: el panel se abre al costado
            x = g.right() + 8 if g.center().x() < full.center().x() else g.left() - self.width() - 8
            y = max(full.top() + 8, min(g.center().y() - self.height() // 2, full.bottom() + 1 - self.height() - 8))
            self.move(x, y)
            return
        x = g.center().x() - self.width() // 2
        x = max(full.left() + 8, min(x, full.right() + 1 - self.width() - 8))
        y = g.top() - self.height() - 8          # arriba de la pastilla
        if y < full.top() + 8:                   # barra arriba: abre hacia abajo
            y = g.bottom() + 8
        self.move(x, y)

    def show_near(self, widget):
        self._anchor = widget
        self._reposition()
        self.show()

    def toggle_near(self, widget):
        if self.isVisible():
            self.hide()
        else:
            self.show_near(widget)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        W, PAD = self.W, self.PAD

        p.setBrush(BG_PANEL)
        p.setPen(QPen(tint(60), 1))
        p.drawRoundedRect(QRectF(1, 1, self.width() - 2, self.height() - 2), 14, 14)

        y = self.HEAD
        if not self.items:
            p.setFont(self.f_sub)
            p.setPen(DIM)
            p.drawText(QRectF(0, y, W, self.ROW), Qt.AlignmentFlag.AlignCenter, tr("Sin dispositivos"))
            y += self.ROW
        fm = QFontMetrics(self.f_name)
        fs = QFontMetrics(self.f_sub)
        for d in self.items:
            p.setOpacity(1.0 if d.estado == "ok" else 0.5)
            draw_kind_icon(p, d.kind, QRectF(PAD + 2, y + self.ROW / 2 - 11, 22, 22), CYAN)

            p.setFont(self.f_name)
            p.setPen(TEXT)
            p.drawText(QRectF(PAD + 36, y + 5, 125, 18),
                       Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                       fm.elidedText(d.name, Qt.TextElideMode.ElideRight, 125))
            sub = KIND_LABEL.get(d.kind, tr("Batería"))
            if sub == d.name:
                sub = ""
            suf = status_suffix(d, short=True)
            if suf:
                sub = sub + " · " + suf if sub else suf
            p.setFont(self.f_sub)
            p.setPen(DIM)
            p.drawText(QRectF(PAD + 36, y + 23, 125, 16),
                       Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                       fs.elidedText(sub, Qt.TextElideMode.ElideRight, 125))

            bx, bw, bh = 180, 60, 10
            lc = level_color(d.level)
            draw_battery(p, QRectF(bx + 12, y + self.ROW / 2 - 7, 46, 14), d.level, d.charging, lc,
                         lc if d.level is not None else DIM)

            p.setFont(self.f_name)
            p.setPen(TEXT)
            p.drawText(QRectF(bx + bw + 4, y, W - PAD - (bx + bw + 4), self.ROW),
                       Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight, level_text(d))
            y += self.ROW
        p.setOpacity(1.0)

        p.setFont(self.f_sub)
        p.setPen(DIM)
        p.drawText(QRectF(PAD, y, W - 2 * PAD, self.FOOT),
                   Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                   "")
        p.setPen(CYAN)
        p.drawText(QRectF(PAD, y, W - 2 * PAD, self.FOOT),
                   Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight, tr("Abrir app  ›"))

    def mousePressEvent(self, e):
        if e.position().y() >= self.height() - self.FOOT and e.position().x() > self.W / 2:
            self.hide()
            self.open_app.emit()


class AlertManager:
    """Avisos de batería baja por notificación de Windows. Avisa una vez por umbral y se vuelve a
    armar cuando la batería sube 5 puntos por encima del umbral o el dispositivo se pone a cargar."""
    HYST = 5

    def __init__(self, cfg, notify, prefs=None):
        self.cfg, self.notify, self.prefs = cfg, notify, prefs
        self._fired = {}  # nombre -> umbrales ya avisados
        self._chg = {}    # nombre -> (cargando, ya avisó carga completa)
        self._prev80 = {}  # nombre -> nivel anterior mientras cargaba
        self.mudo_hasta = 0.0

    @property
    def enabled(self):
        return bool(self.cfg.get("alerts_on", True))

    @property
    def low(self):
        return max(2, int(self.cfg.get("alert_low", 20)))

    @property
    def crit(self):
        return max(1, min(int(self.cfg.get("alert_crit", 10)), self.low - 1))

    def set(self, key, value):
        self.cfg[key] = value
        save_cfg(self.cfg)

    def thresholds(self, name):
        """(aviso, urgente) de un dispositivo: los suyos si los configuró, si no los globales."""
        low, crit = self.low, self.crit
        if self.prefs is not None:
            p = self.prefs.info(name)
            if p.get("low"):
                low = max(2, int(p["low"]))
            if p.get("crit"):
                crit = int(p["crit"])
        return low, max(1, min(crit, low - 1))

    def _label(self, name):
        return self.prefs.alias(name) if self.prefs is not None else name

    def check(self, items):
        if time.time() < self.mudo_hasta:
            return
        if not self.enabled:
            return
        for d in items:
            if self.prefs is not None and self.prefs.hidden(d.name):
                continue  # dispositivo oculto: sin avisos
            low, crit = self.thresholds(d.name)
            fired = self._fired.setdefault(d.name, set())
            if d.estado == "ok":
                antes, lleno = self._chg.get(d.name, (None, False))
                if d.charging and antes is False:
                    self.notify(tr("Cargando"), tr("{name} está cargando ({level}%).").format(name=self._label(d.name), level=d.level if d.level is not None else "?"))
                if d.charging and d.level == 100 and not lleno:
                    if antes is not None:
                        self.notify(tr("Carga completa"), tr("{name} ya está al 100%. Podés desenchufarlo.").format(name=self._label(d.name)))
                    lleno = True
                self._chg[d.name] = (bool(d.charging), lleno and bool(d.charging))
            antes80 = self._prev80.pop(d.name, None)
            if d.charging and d.level is not None:
                self._prev80[d.name] = d.level
                if self.cfg.get("aviso_80") and antes80 is not None and antes80 < 80 <= d.level:
                    self.notify(tr("Batería al 80%"), tr("{name} llegó al 80%. Podés desenchufarlo.").format(name=self._label(d.name)))
            if d.charging:
                fired.clear()
                continue
            if d.level is None or d.estado != "ok":
                continue  # apagado o sin respuesta: el valor puede ser viejo
            for t in list(fired):
                if d.level >= t + self.HYST:
                    fired.discard(t)
            if d.level <= crit and crit not in fired:
                fired.update({crit, low})
                self.notify(tr("Batería muy baja"), tr("{name}: {level}%. Conviene ponerlo a cargar.").format(name=self._label(d.name), level=d.level))
            elif d.level <= low and low not in fired and crit not in fired:
                fired.add(low)
                self.notify(tr("Batería baja"), f"{self._label(d.name)}: {d.level}%.")


def paint_pill_bg(p, rect, radio, estilo):
    t = time.time()
    if estilo in RECTOS:
        p.setPen(Qt.PenStyle.NoPen if estilo != "franja" else QPen(QColor(255, 255, 255, 30), 1))
        p.setBrush(QColor(12, 12, 17, 248))
        p.drawRoundedRect(rect, radio, radio)
        if estilo == "bloque":       # barra de color a la izquierda
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(CYAN)
            p.drawRect(QRectF(rect.left(), rect.top(), 5, rect.height()))
        elif estilo == "hud":        # esquinas de mira
            p.setPen(QPen(CYAN, 2))
            for x, dx in ((rect.left(), 9), (rect.right(), -9)):
                for y, dy in ((rect.top(), 9), (rect.bottom(), -9)):
                    p.drawLine(int(x), int(y), int(x + dx), int(y))
                    p.drawLine(int(x), int(y), int(x), int(y + dy))
        else:                        # línea que recorre el borde de abajo
            ancho = rect.width() * 0.35
            x = rect.left() + (t * 0.35 % 1.0) * (rect.width() + ancho) - ancho
            x0, x1 = max(rect.left() + 2, x), min(rect.right() - 2, x + ancho)
            if x1 > x0:
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(CYAN)
                p.drawRect(QRectF(x0, rect.bottom() - 2.5, x1 - x0, 2.5))
        return
    if estilo == "invisible":
        return
    if estilo in SUAVES or estilo in ("liquido", "sombra"):
        camino = QPainterPath()
        camino.addRoundedRect(rect, radio, radio)
        if estilo == "sombra":   # flota con una sombra suave
            for n in range(6, 0, -1):
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QColor(0, 0, 0, 14))
                p.drawRoundedRect(rect.adjusted(-n, -n + 3, n, n + 3), radio + n, radio + n)
        c1, c2, bd = SUAVES.get(estilo, ("#26262b", "#18181c", "#ffffff"))
        g = QLinearGradient(rect.topLeft(), rect.bottomLeft())
        g.setColorAt(0, QColor(c1))
        g.setColorAt(1, QColor(c2))
        borde = QColor(bd)
        borde.setAlpha(110 if estilo in SUAVES else 45)
        p.setPen(QPen(borde, 1))
        p.setBrush(QBrush(g))
        p.drawPath(camino)
        p.save()
        p.setClipPath(camino)
        p.setPen(Qt.PenStyle.NoPen)
        if estilo == "liquido":   # manchas de luz que se mezclan
            for n, col in enumerate(("#5ac8fa", "#bf5af2", "#ff9f0a")):
                cx = rect.left() + rect.width() * (0.5 + 0.4 * math.sin(t * (0.45 + n * 0.2) + n * 2.1))
                cy = rect.top() + rect.height() * (0.5 + 0.4 * math.cos(t * (0.5 + n * 0.15) + n))
                rg = QRadialGradient(cx, cy, rect.height() * 1.3)
                c = QColor(col)
                c.setAlpha(110)
                rg.setColorAt(0, c)
                c.setAlpha(0)
                rg.setColorAt(1, c)
                p.setBrush(QBrush(rg))
                p.drawRect(rect)
        else:   # reflejo superior, como el vidrio de Apple
            brillo = QLinearGradient(rect.topLeft(), rect.center())
            brillo.setColorAt(0, QColor(255, 255, 255, 38))
            brillo.setColorAt(1, QColor(255, 255, 255, 0))
            p.setBrush(QBrush(brillo))
            p.drawRect(QRectF(rect.left(), rect.top(), rect.width(), rect.height() / 2))
        p.restore()
        p.setBrush(Qt.BrushStyle.NoBrush)   # repasa el borde: tapa el dentado del recorte
        p.setPen(QPen(borde, 1))
        p.drawPath(camino)
        return
    if estilo in ("lava", "rayo", "cometa", "terminal", "pulso", "bruma"):
        camino = QPainterPath()
        camino.addRoundedRect(rect, radio, radio)
        base = {"lava": "#1c0a18", "rayo": "#070b1c", "cometa": "#05060d", "terminal": "#020402",
                "pulso": "#0b0b10", "bruma": "#34344a"}[estilo]
        fondo = QColor(base)
        fondo.setAlpha(205 if estilo == "bruma" else 250)
        borde = {"lava": QColor("#ff5a3c"), "rayo": QColor("#6aa8ff"), "cometa": QColor(255, 255, 255, 60),
                 "terminal": QColor("#2dff6a"), "pulso": QColor(255, 70, 90, 120), "bruma": QColor(255, 255, 255, 80)}[estilo]
        p.setPen(QPen(borde, 1.5))
        p.setBrush(fondo)
        p.drawPath(camino)
        p.save()
        p.setClipPath(camino)
        p.setPen(Qt.PenStyle.NoPen)
        w, h = rect.width(), rect.height()
        if estilo in ("lava", "bruma"):
            for n in range(3):
                cx = rect.left() + w * (0.5 + 0.42 * math.sin(t * (0.5 + n * 0.23) + n * 2))
                cy = rect.top() + h * (0.5 + 0.35 * math.cos(t * (0.6 + n * 0.17) + n))
                g = QRadialGradient(cx, cy, h * 1.1)
                c = QColor("#ff6a3c" if estilo == "lava" else "#ffffff")
                c.setAlpha(120 if estilo == "lava" else 38)
                g.setColorAt(0, c)
                c.setAlpha(0)
                g.setColorAt(1, c)
                p.setBrush(QBrush(g))
                p.drawRect(rect)
        elif estilo == "rayo":
            fase = (t * 0.7) % 1.0
            if fase < 0.12:   # destello
                p.fillRect(rect, QColor(160, 200, 255, int(90 * (1 - fase / 0.12))))
                p.setPen(QPen(QColor(230, 240, 255, 220), 1.6))
                x, y = rect.left() + w * (0.2 + 0.6 * ((t * 3) % 1.0)), rect.top()
                for _n in range(5):
                    nx, ny = x + (8 if _n % 2 else -8), y + h / 5
                    p.drawLine(int(x), int(y), int(nx), int(ny))
                    x, y = nx, ny
        elif estilo == "cometa":
            f = (t * 0.45) % 1.0
            cx, cy = rect.left() - 30 + f * (w + 60), rect.top() + h * (0.3 + 0.4 * f)
            for n in range(14):
                p.setBrush(QColor(150, 200, 255, int(160 * (1 - n / 14))))
                r = 3.2 * (1 - n / 16)
                p.drawEllipse(QRectF(cx - n * 5 - r, cy - n * 1.6 * 0.5 - r, r * 2, r * 2))
            p.setBrush(QColor(255, 255, 255))
            p.drawEllipse(QRectF(cx - 3, cy - 3, 6, 6))
        elif estilo == "terminal":
            if int(t * 2) % 2 == 0:
                p.setBrush(QColor(45, 255, 106, 200))
                p.drawRect(QRectF(rect.right() - 12, rect.bottom() - 9, 7, 3))
            p.setBrush(QColor(45, 255, 106, 25))
            for y in range(int(rect.top()), int(rect.bottom()), 4):
                p.drawRect(QRectF(rect.left(), y, w, 1))
        elif estilo == "pulso":
            camino_e = QPainterPath()
            for n in range(0, int(w) + 4, 3):
                u = ((n + t * 60) % 90) / 90
                y = rect.bottom() - 6 - (0 if u < 0.6 else (-14 * math.sin((u - 0.6) / 0.4 * 6.28)) * (1 if u < 0.95 else 0))
                camino_e.moveTo(rect.left() + n, y) if n == 0 else camino_e.lineTo(rect.left() + n, y)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(QColor(255, 70, 90, 110), 1.4))
            p.drawPath(camino_e)
        p.restore()
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(borde, 1.5))
        p.drawPath(camino)
        return
    if estilo in ("hielo", "sakura", "matrix", "retro", "oro", "dual"):
        camino = QPainterPath()
        camino.addRoundedRect(rect, radio, radio)
        g = QLinearGradient(rect.topLeft(), rect.bottomRight())
        borde = QPen(QColor(255, 255, 255, 50), 1)
        pinturas = {"hielo": ("#3b6a9c", "#16304d", 235), "sakura": ("#3a1428", "#6b2146", 255),
                    "matrix": ("#020a04", "#04200c", 255), "retro": ("#1d1304", "#2c1c06", 255),
                    "oro": ("#2b2006", "#4a3608", 255), "dual": ("#07070d", "#07070d", 255)}
        a, b, alfa = pinturas[estilo]
        ca, cb = QColor(a), QColor(b)
        ca.setAlpha(alfa)
        cb.setAlpha(alfa)
        g.setColorAt(0, ca)
        g.setColorAt(1, cb)
        if estilo == "retro":
            borde = QPen(QColor("#ffb000"), 1.6)
        elif estilo == "oro":
            borde = QPen(QColor(255, 205, 80, int(170 + 80 * math.sin(t * 2.5))), 1.8)
        elif estilo == "matrix":
            borde = QPen(QColor(0, 255, 90, 110), 1)
        elif estilo == "sakura":
            borde = QPen(QColor("#ff8fb8"), 1.4)
        elif estilo == "dual":
            borde = QPen(QColor("#00e5ff") if math.sin(t * 3) > 0 else QColor("#ff2fb3"), 2)
        p.setPen(borde)
        p.setBrush(QBrush(g))
        p.drawPath(camino)
        p.save()
        p.setClipPath(camino)
        p.setPen(Qt.PenStyle.NoPen)
        if estilo == "hielo":
            x = rect.left() - 60 + (t * 0.4 % 1.0) * (rect.width() + 120)
            p.fillRect(QRectF(x, rect.top(), 26, rect.height()), QColor(255, 255, 255, 70))
        elif estilo == "sakura":
            for n in range(8):
                f = (t * 0.12 + n * 0.131) % 1.0
                p.setBrush(QColor(255, 175, 205, 190))
                p.drawEllipse(QRectF(rect.left() + (n * 61 + 18 * math.sin(t + n)) % rect.width(),
                                     rect.top() - 4 + f * (rect.height() + 8), 4, 3))
        elif estilo == "matrix":
            for n in range(int(rect.width() // 12)):
                f = (t * (0.5 + n % 4 * 0.2) + n * 0.37) % 1.0
                p.setBrush(QColor(0, 255, 100, int(140 * (1 - f))))
                p.drawRect(QRectF(rect.left() + n * 12 + 4, rect.top() + f * rect.height(), 3, 7))
        elif estilo == "retro":
            p.setBrush(QColor(0, 0, 0, 55))
            for y in range(int(rect.top()), int(rect.bottom()), 3):
                p.drawRect(QRectF(rect.left(), y, rect.width(), 1))
        elif estilo == "oro":
            x = rect.left() - 80 + (t * 0.35 % 1.0) * (rect.width() + 160)
            p.fillRect(QRectF(x, rect.top(), 40, rect.height()), QColor(255, 215, 110, 55))
        p.restore()
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(borde)
        p.drawPath(camino)
        return
    if estilo in ("galaxia", "arcoiris", "fuego", "cyber", "lima"):
        camino = QPainterPath()
        if estilo == "cyber":   # esquinas cortadas
            x0, y0, x1, y1, c = rect.left(), rect.top(), rect.right(), rect.bottom(), 11
            camino.moveTo(x0 + c, y0)
            for x, y in ((x1, y0), (x1, y1 - c), (x1 - c, y1), (x0, y1), (x0, y0 + c)):
                camino.lineTo(x, y)
            camino.closeSubpath()
        else:
            camino.addRoundedRect(rect, radio, radio)
        g = QLinearGradient(rect.topLeft(), rect.topRight())
        borde = QPen(QColor(255, 255, 255, 40), 1)
        if estilo == "galaxia":
            g.setColorAt(0, QColor("#0b0822"))
            g.setColorAt(0.5, QColor("#2a1256"))
            g.setColorAt(1, QColor("#081a33"))
        elif estilo == "fuego":
            g.setColorAt(0, QColor("#2a0802"))
            g.setColorAt(0.5 + 0.3 * math.sin(t * 2), QColor("#8a2806"))
            g.setColorAt(1, QColor("#2a0802"))
            borde = QPen(QColor(255, 140, 40, int(160 + 80 * math.sin(t * 5))), 1.5)
        elif estilo == "lima":
            g.setColorAt(0, QColor("#2c3a05"))
            g.setColorAt(1, QColor("#141a04"))
            borde = QPen(CYAN, 1.8)
        else:
            g.setColorAt(0, QColor(10, 10, 16))
            g.setColorAt(1, QColor(10, 10, 16))
            if estilo == "cyber":
                borde = QPen(QColor("#fcee0a"), 1.8)
            else:
                arco = QConicalGradient(rect.center(), (t * 90) % 360)
                for n in range(7):
                    arco.setColorAt(n / 6, QColor.fromHsv((n * 60) % 360, 220, 255))
                borde = QPen(QBrush(arco), 2.4)
        p.setPen(borde)
        p.setBrush(QBrush(g))
        p.drawPath(camino)
        if estilo == "galaxia":
            p.setPen(Qt.PenStyle.NoPen)
            for n in range(26):
                p.setBrush(QColor(255, 255, 255, int(70 + 70 * math.sin(t * 3 + n))))
                p.drawEllipse(QRectF(rect.left() + 6 + (n * 53) % max(1, int(rect.width() - 12)),
                                     rect.top() + 4 + (n * 17) % max(1, int(rect.height() - 8)), 1.6, 1.6))
        elif estilo == "cyber":
            p.fillRect(QRectF(rect.left() + 14, rect.bottom() - 3, 30, 3), QColor("#ff2a6d"))
        return
    if estilo in ("oceano", "atardecer"):
        g = QLinearGradient(rect.topLeft(), rect.topRight())
        a, b = ("#0b2a4a", "#0f6b78") if estilo == "oceano" else ("#4a1942", "#a8481f")
        g.setColorAt(0, QColor(a))
        g.setColorAt(1, QColor(b))
        p.setPen(QPen(QColor(255, 255, 255, 60), 1))
        p.setBrush(QBrush(g))
        p.drawRoundedRect(rect, radio, radio)
        return
    if estilo == "carbono":
        camino = QPainterPath()
        camino.addRoundedRect(rect, radio, radio)
        p.save()
        p.setClipPath(camino, Qt.ClipOperation.IntersectClip)
        p.fillRect(rect, QColor(18, 18, 20))
        p.setPen(QPen(QColor(255, 255, 255, 18), 2))
        for x in range(int(rect.left() - rect.height()), int(rect.right()), 7):
            p.drawLine(x, int(rect.bottom()), int(x + rect.height()), int(rect.top()))
        p.restore()
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor(255, 255, 255, 45), 1))
        p.drawRoundedRect(rect, radio, radio)
        return
    if estilo == "doble":
        p.setBrush(BG)
        p.setPen(QPen(CYAN, 1.2))
        p.drawRoundedRect(rect, radio, radio)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(tint(80), 1))
        p.drawRoundedRect(rect.adjusted(3, 3, -3, -3), max(0, radio - 3), max(0, radio - 3))
        return
    if estilo == "neon":
        fondo, borde = QColor(6, 6, 10, 250), QColor(CYAN)
        halo = QColor(CYAN)
        halo.setAlpha(int(55 + 45 * math.sin(t * 3)))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(halo, 4))
        p.drawRoundedRect(rect.adjusted(1, 1, -1, -1), radio, radio)
        p.setPen(QPen(borde, 1.3))
    elif estilo == "cristal":
        fondo = QLinearGradient(rect.topLeft(), rect.bottomLeft())
        fondo.setColorAt(0, QColor(105, 105, 130, 215))
        fondo.setColorAt(0.5, QColor(45, 45, 62, 205))
        fondo.setColorAt(1, QColor(30, 30, 44, 225))
        p.setPen(QPen(QColor(255, 255, 255, 95), 1))
    elif estilo == "aurora":
        fondo = BG
        g = QConicalGradient(rect.center(), (t * 70) % 360)
        for pos, c in ((0, CYAN), (0.33, QColor("#8b5cf6")), (0.66, QColor("#22d3ee")), (1, CYAN)):
            g.setColorAt(pos, c)
        p.setPen(QPen(QBrush(g), 2.2))
    else:
        fondo = BG
        p.setPen(QPen(tint(60), 1))
    p.setBrush(QBrush(fondo))
    p.drawRoundedRect(rect, radio, radio)


def draw_ring(p, r, d):
    """Anillo de nivel con el ícono adentro; si carga, destello que gira y rayito."""
    p.save()
    t = time.time()
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.setPen(QPen(QColor(255, 255, 255, 35), 3))
    p.drawEllipse(r)
    col = OK if d.charging else level_color(d.level)
    if d.level is not None:
        p.setPen(QPen(col, 3, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawArc(r, 90 * 16, int(-d.level * 3.6 * 16))
    if d.charging:
        p.setPen(QPen(QColor(255, 255, 255, 220), 2.4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawArc(r, int(-t * 260 % 360) * 16, 50 * 16)
    m = r.width() * 0.25
    draw_kind_icon(p, d.kind, r.adjusted(m, m, -m, -m), CYAN)
    if d.charging:
        b = QRectF(r.right() - 8, r.bottom() - 9, 11, 11)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(OK)
        p.drawEllipse(b)
        p.setBrush(QColor("#0f0e15"))
        p.drawPath(bolt_path(b.adjusted(3, 2, -3, -2)))
    p.restore()


def draw_battery(p, r, level, charging, color, outline=None):
    """Batería dibujada: contorno, relleno según el nivel y rayito si está cargando."""
    p.save()
    outline = outline or color
    body = QRectF(r.left(), r.top(), r.width() - 4, r.height())
    rad = r.height() * 0.28
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.setPen(QPen(outline, 1.6))
    p.drawRoundedRect(body, rad, rad)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(outline)
    p.drawRoundedRect(QRectF(body.right() + 1.6, r.center().y() - r.height() * 0.18, 2.4, r.height() * 0.36), 1, 1)
    if level is not None:
        inner = body.adjusted(2.6, 2.6, -2.6, -2.6)
        p.setBrush(color)
        p.drawRoundedRect(QRectF(inner.left(), inner.top(), max(2.0, inner.width() * level / 100), inner.height()),
                          1.8, 1.8)
    if charging:
        inner = body.adjusted(2.6, 2.6, -2.6, -2.6)
        fase = (time.time() * 0.8) % 1.0
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(255, 255, 255, int(150 * (1 - fase))))
        p.drawRoundedRect(QRectF(inner.left(), inner.top(), max(2.0, inner.width() * fase), inner.height()), 1.8, 1.8)
        c, h = body.center(), body.height() * 0.8
        p.setPen(QPen(QColor(6, 20, 26, 220), 1.0))
        p.setBrush(QColor("#ffffff"))
        p.drawPath(bolt_path(QRectF(c.x() - h * 0.33, c.y() - h / 2, h * 0.66, h)))
    p.restore()


ICON_STYLE = {"v": "linea"}   # linea | solido | minimal


def draw_kind_icon(p, kind, r, color):
    """Ícono del tipo de dispositivo (teclado, mouse, auriculares, joystick) en el estilo elegido."""
    estilo = ICON_STYLE["v"]
    solido = estilo == "solido"
    p.save()
    pen = QPen(color, 1.2 if estilo == "minimal" else 1.7)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    det = QPen(QColor(8, 18, 24), 1.7)   # detalles oscuros sobre el ícono sólido
    det.setCapStyle(Qt.PenCapStyle.RoundCap)
    p.setPen(pen)
    p.setBrush(QBrush(color) if solido else Qt.BrushStyle.NoBrush)
    s = min(r.width(), r.height()) / 24.0
    cx, cy = r.center().x(), r.center().y()

    def X(v):
        return cx + (v - 12) * s

    def Y(v):
        return cy + (v - 12) * s

    def R(x, y, w, h, rad):
        p.drawRoundedRect(QRectF(X(x), Y(y), w * s, h * s), rad * s, rad * s)

    def L(x1, y1, x2, y2, detalle=True):
        if solido and detalle:
            p.setPen(det)
        p.drawLine(QPointF(X(x1), Y(y1)), QPointF(X(x2), Y(y2)))
        p.setPen(pen)

    if kind == "keyboard":
        R(2.5, 6, 19, 12, 3)
        L(7, 10.2, 7.2, 10.2)
        L(11.9, 10.2, 12.1, 10.2)
        L(16.8, 10.2, 17, 10.2)
        L(8, 14.2, 16, 14.2)
    elif kind == "mouse":
        R(6.5, 2.5, 11, 19, 5.5)
        L(12, 6.5, 12, 10)
    elif kind == "headset":
        p.drawArc(QRectF(X(4), Y(3.5), 16 * s, 16 * s), 0, 180 * 16)
        R(3, 11.5, 4.2, 7.5, 2)
        R(16.8, 11.5, 4.2, 7.5, 2)
    elif kind == "gamepad":
        R(2, 6.5, 20, 11.5, 5.5)
        L(7, 10.3, 7, 14.3)
        L(5, 12.3, 9, 12.3)
        L(15.5, 10.8, 15.7, 10.8)
        L(18, 13.4, 18.2, 13.4)
    else:
        R(3, 7, 16, 10, 2.5)
        L(21, 10.5, 21, 13.5, detalle=False)
    p.restore()


class CardsView(QWidget):
    """Lista de la ventana principal: CONECTADOS (tarjetas), Desconectados (plegable) y ayuda (plegable).

    Animación pensada para que no se trabe:
    - nada de escalar el texto (el escalado con subpíxeles hace temblar las letras): el efecto de pasar el mouse
      es de color, borde, brillo y foco de luz;
    - todo el suavizado depende del tiempo real (no de los cuadros), con un temporizador preciso;
    - solo se repinta la tarjeta que se mueve, no toda la lista;
    - los recortes redondeados se hacen con rutas antialias (intersección), no con setClipPath (que sale dentado);
    - el gráfico de 24 h se arma una sola vez y se reutiliza.
    """
    CARD_H, GAP, PAD = 84, 12, 4
    ORB_H = 186
    RADIO = 22
    device_clicked = pyqtSignal(str)
    help_requested = pyqtSignal()
    add_requested = pyqtSignal()

    def __init__(self):
        super().__init__()
        self.items = []
        self.f_name = QFont("Segoe UI", 11, QFont.Weight.DemiBold)
        self.f_sub = QFont("Segoe UI", 9)
        self.f_pct = QFont("Segoe UI", 12, QFont.Weight.Bold)
        self.f_big = QFont("Segoe UI", 24, QFont.Weight.DemiBold)
        self.f_sec = QFont("Segoe UI", 8, QFont.Weight.Bold)
        self.f_sec.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 1.2)
        self.f_tog = QFont("Segoe UI", 10)
        self._fm_name = QFontMetrics(self.f_name)
        self.history = None   # lo asigna la ventana principal
        self._hv = -1
        self.open_disc, self.open_help = True, False
        self._rows = []
        self._hover = -1
        self.setMouseTracking(True)
        self._t_show = time.time()
        self._lift, self._pz, self._disp, self._brillo = {}, {}, {}, {}
        self._sparks, self._sp_path, self._elide = {}, {}, {}
        self._pz_idx = -1
        self._mpos = None
        self._col = {}
        self._last = time.perf_counter()
        self._ivl = 0
        self._timer = QTimer(self)
        self._timer.setTimerType(Qt.TimerType.PreciseTimer)
        self._timer.timeout.connect(self._tick)
        self._set_ivl(16)
        self._fit()

    def _set_ivl(self, ms):
        if ms != self._ivl:
            self._ivl = ms
            self._timer.start(ms)

    @staticmethod
    def _off(d):
        return d.estado == "apagado"

    def _fit(self):
        conn = [d for d in self.items if not self._off(d)]
        desc = [d for d in self.items if self._off(d)]
        rows, self._col, y = [], {}, self.PAD

        def grilla(lista, y):
            cols = max(1, min(len(lista), max(2, self.width() // 300)))
            ancho = (self.width() - 2 * self.PAD) / cols
            for n, d in enumerate(lista):
                self._col[len(rows)] = (self.PAD + (n % cols) * ancho, ancho)
                rows.append(("card", y + (n // cols) * self.ORB_H, self.ORB_H, d))
            return y + ((len(lista) + cols - 1) // cols) * self.ORB_H

        if conn:
            y = grilla(conn, y + 8)
        elif not desc:
            rows.append(("empty", y, 80, None))
            y += 90
        if desc:
            rows.append(("toggle", y, 30, ("disc", tr("Desconectados ({n})").format(n=len(desc)), self.open_disc)))
            y += 34
            if self.open_disc:
                y = grilla(desc, y)
        rows.append(("toggle", y, 30, ("help", tr("¿No aparece algún dispositivo?"), self.open_help)))
        y += 34
        if self.open_help:
            rows.append(("helpbody", y, 112, None))
            y += 116
        self._rows = rows
        self._sp_path.clear()
        self._elide.clear()
        self.setMinimumHeight(y + self.PAD)

    def resizeEvent(self, e):
        self._fit()
        super().resizeEvent(e)

    def _en(self, idx, x):
        if idx not in self._col:
            return True
        x0, w = self._col[idx]
        return x0 <= x < x0 + w

    def _card_rect(self, idx):
        """Zona que ocupa una tarjeta (con margen para el brillo), para repintar solo eso."""
        _k, y, h, _d = self._rows[idx]
        x0, ancho = self._col.get(idx, (0, self.width()))
        return QRect(int(x0) - 2, int(y) - 2, int(ancho) + 5, int(h) + 5)

    def set_items(self, items):
        hv = self.history.version if self.history else 0
        if list(items) != self.items or hv != self._hv:
            self.items = list(items)
            self._hv = hv
            self._fit()
            self.update()

    # ---- clics: plegar / desplegar
    def _hit(self, pos):
        for idx, (kind, y, h, data) in enumerate(self._rows):
            if y <= pos.y() <= y + h and self._en(idx, pos.x()):
                if kind == "card":
                    return ("dev", data.key or data.name)
                if kind == "toggle":
                    return data[0]
                if kind == "helpbody" and pos.y() >= y + h - 28:
                    return "add" if pos.x() < self.width() / 2 else "link"
        return None

    def mouseMoveEvent(self, e):
        self._mpos = e.position()
        self.setCursor(Qt.CursorShape.PointingHandCursor if self._hit(e.position()) else Qt.CursorShape.ArrowCursor)
        h = -1
        for i, (kind, y, hh, _d) in enumerate(self._rows):
            if kind == "card" and y <= e.position().y() <= y + hh and self._en(i, e.position().x()):
                h = i
        if h != self._hover:
            antes = self._hover
            self._hover = h
            if h >= 0:
                self._brillo[h] = time.time()
            self._set_ivl(16)
            for i in (antes, h):
                if 0 <= i < len(self._rows):
                    self.update(self._card_rect(i))
        elif h >= 0:   # el foco de luz sigue al cursor
            self.update(self._card_rect(h))

    def leaveEvent(self, e):
        if self._hover != -1:
            antes, self._hover = self._hover, -1
            self._set_ivl(16)
            if 0 <= antes < len(self._rows):
                self.update(self._card_rect(antes))
        super().leaveEvent(e)

    def mousePressEvent(self, e):
        self._pz_idx = self._hover
        self._set_ivl(16)
        QTimer.singleShot(140, lambda: setattr(self, "_pz_idx", -1))
        if e.button() != Qt.MouseButton.LeftButton:
            return
        hit = self._hit(e.position())
        if isinstance(hit, tuple):
            self.device_clicked.emit(hit[1])
            return
        if hit == "disc":
            self.open_disc = not self.open_disc
        elif hit == "help":
            self.open_help = not self.open_help
        elif hit == "link":
            self.help_requested.emit()
            return
        elif hit == "add":
            self.add_requested.emit()
            return
        else:
            return
        self._fit()
        self.update()

    # ---- dibujo
    def paintEvent(self, ev):
        p = QPainter(self)
        p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.TextAntialiasing
                         | QPainter.RenderHint.SmoothPixmapTransform)
        W = self.width()
        sucio = ev.rect()
        ahora = time.time()
        for idx, (kind, y, h, data) in enumerate(self._rows):
            if y + h + 40 < sucio.top() or y - 40 > sucio.bottom():   # fuera de la zona a repintar
                continue
            p.setOpacity(1.0)
            if kind == "label":
                p.setFont(self.f_sec)
                p.setPen(DIM)
                p.drawText(QRectF(6, y, W - 12, h), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, data)
            elif kind == "empty":
                p.setFont(self.f_sub)
                p.setPen(DIM)
                p.drawText(QRectF(0, y, W, h), Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap,
                           tr("No se encontró ningún dispositivo.\nEncendelo, o revisá la pestaña Ayuda."))
            elif kind == "card":
                x = max(0.0, min(1.0, (ahora - self._t_show - idx * 0.10) / 0.7))
                a = 1 - (1 - x) ** 3   # entra deslizándose y apareciendo (sin escalar el texto)
                x0, ancho = self._col.get(idx, (0, W))
                r = QRectF(round(x0), round(y), round(ancho), h)
                p.save()
                p.translate(0, round((1 - a) * 26))
                self._paint_card(p, r, data, idx, a, ahora)
                p.restore()
            elif kind == "toggle":
                _k, text, abierto = data
                p.setFont(self.f_tog)
                p.setPen(TEXT)
                p.drawText(QRectF(8, y, W - 16, h), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                           ("▾  " if abierto else "▸  ") + text)
            elif kind == "helpbody":
                p.setFont(self.f_sub)
                p.setPen(DIM)
                p.drawText(QRectF(26, y, W - 40, h - 30), Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft
                           | Qt.TextFlag.TextWordWrap,
                           tr("Encendé el dispositivo y movelo o tocá una tecla para que despierte. Los de 2,4 GHz "
                              "necesitan un perfil en la carpeta de perfiles; los Bluetooth tienen que estar "
                              "emparejados en Windows."))
                p.setPen(CYAN)
                p.drawText(QRectF(26, y + h - 26, W / 2 - 26, 22), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                           tr("Agregar dispositivo  ›"))
                p.drawText(QRectF(W / 2, y + h - 26, W / 2 - 14, 22), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight,
                           tr("Abrir Ayuda  ›"))
        p.setOpacity(1.0)

    def _spark(self, key):
        c = self._sparks.get(key)
        if c is None or time.time() - c[0] > 5:
            pts = [q for q in (self.history.series(key, 24) if self.history else []) if q[0] >= time.time() - 86400]
            if len(pts) > 160:   # con 160 puntos el trazo se ve igual
                paso = len(pts) / 160
                pts = [pts[int(i * paso)] for i in range(160)] + [pts[-1]]
            c = self._sparks[key] = (time.time(), pts)
            self._sp_path.pop(key, None)
        return c[1]

    def _spark_paths(self, key, g):
        """Línea suave + área del gráfico de 24 h; se arma una vez y se reutiliza hasta que cambien los datos."""
        pts = self._spark(key)
        cache = self._sp_path.get(key)
        if cache is not None and cache[0] == (round(g.left()), round(g.width()), round(g.top())):
            return cache[1]
        res = None
        if len(pts) > 1 and pts[-1][0] > pts[0][0]:
            t0, span = pts[0][0], pts[-1][0] - pts[0][0]
            xy = [(g.left() + g.width() * (q[0] - t0) / span, g.bottom() - g.height() * max(0, min(100, q[1])) / 100)
                  for q in pts]
            linea = QPainterPath()
            linea.moveTo(*xy[0])
            if len(xy) > 2:   # curva suave por los puntos medios: sin escalones ni dientes de sierra
                for i in range(1, len(xy) - 1):
                    mx, my = (xy[i][0] + xy[i + 1][0]) / 2, (xy[i][1] + xy[i + 1][1]) / 2
                    linea.quadTo(xy[i][0], xy[i][1], mx, my)
            linea.lineTo(*xy[-1])
            area = QPainterPath(linea)
            area.lineTo(xy[-1][0], g.bottom())
            area.lineTo(xy[0][0], g.bottom())
            area.closeSubpath()
            res = (linea, area, xy[-1])
        self._sp_path[key] = ((round(g.left()), round(g.width()), round(g.top())), res)
        return res

    def _texto_corto(self, texto, ancho):
        k = (texto, ancho)
        v = self._elide.get(k)
        if v is None:
            if len(self._elide) > 200:
                self._elide.clear()
            v = self._elide[k] = self._fm_name.elidedText(texto, Qt.TextElideMode.ElideRight, ancho)
        return v

    def _paint_card(self, p, r, d, idx, a, t):
        col = QColor(OK) if d.charging else level_color(d.level)
        key = d.key or d.name
        nivel = self._disp.get(key, d.level) if d.level is not None else None
        hover_v = self._lift.get(idx, 0.0)     # 0..1 suavizado por tiempo real
        press_v = self._pz.get(idx, 0.0)
        base_op = (1.0 if d.estado == "ok" else 0.45) * a
        p.setOpacity(base_op)
        r = r.adjusted(6, 6, -6, -6)
        rr = QPainterPath()
        rr.addRoundedRect(r, self.RADIO, self.RADIO)

        # halo suave por fuera cuando el mouse está encima
        if hover_v > 0.01:
            for n in range(4, 0, -1):
                halo = QColor(col)
                halo.setAlpha(int(10 * hover_v / n * 2))
                p.setPen(QPen(halo, n * 2.2))
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawRoundedRect(r.adjusted(-0.5, -0.5, 0.5, 0.5), self.RADIO, self.RADIO)

        # fondo y borde
        p.setBrush(QColor(255, 255, 255, int(12 + 12 * hover_v - 6 * press_v)))
        borde = QColor(col)
        if d.charging:
            borde.setAlpha(max(int(60 + 60 * math.sin(t * 4)), int(150 * hover_v)))
        else:
            borde.setAlpha(int(150 * hover_v))
        p.setPen(QPen(borde, 1.4))
        p.drawRoundedRect(r, self.RADIO, self.RADIO)
        x, y, w = r.left() + 20, r.top() + 16, r.width() - 36

        chip = QRectF(x, y, 40, 40)
        fondo = QColor(col)
        fondo.setAlpha(int(45 + 30 * math.sin(t * 4)) if d.charging else int(38 + 14 * hover_v))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(fondo)
        p.drawRoundedRect(chip, 12, 12)
        draw_kind_icon(p, d.kind, chip.adjusted(9, 9, -9, -9), col)

        texto, color = KIND_LABEL.get(d.kind, tr("Batería")), DIM
        est = self.history.estimate(key) if self.history else None
        if d.estado == "apagado":
            texto = tr("Desconectado")
        elif d.estado == "sin_respuesta":
            texto = tr("Inactivo · último valor")
        elif d.charging:
            texto, color = tr("⚡ Cargando"), col
        elif est:
            texto = tr("{t} restantes").format(t=fmt_remaining(est))
        elif d.level is not None and d.level <= 20:
            texto, color = tr("Cargalo pronto"), col
        ancho_t = int(w - 150)
        p.setFont(self.f_name)
        p.setPen(TEXT)
        p.drawText(QRectF(x + 52, y, ancho_t, 21), Qt.AlignmentFlag.AlignVCenter, self._texto_corto(d.name, ancho_t))
        p.setFont(self.f_sub)
        p.setPen(color)
        p.drawText(QRectF(x + 52, y + 21, ancho_t, 19), Qt.AlignmentFlag.AlignVCenter, texto)
        p.setFont(self.f_big)
        p.setPen(col)
        p.drawText(QRectF(x, y - 2, w, 44), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight,
                   level_text(d) if nivel is None else f"{round(nivel * a)}%")

        # barra de nivel continua
        barra = QRectF(x, y + 54, w, 8)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(255, 255, 255, 28))
        p.drawRoundedRect(barra, 4, 4)
        if nivel is not None and nivel > 0:
            lleno = QRectF(x, barra.top(), max(8.0, w * nivel / 100 * a), 8)
            g = QLinearGradient(lleno.left(), 0, lleno.right(), 0)
            g.setColorAt(0, col.darker(130))
            g.setColorAt(1, col.lighter(115))
            p.setBrush(QBrush(g))
            p.drawRoundedRect(lleno, 4, 4)
            if d.charging:   # brillo suave que recorre la barra (ruta antialias, sin recortes dentados)
                forma = QPainterPath()
                forma.addRoundedRect(lleno, 4, 4)
                bx = lleno.left() - 50 + (t * 0.6 % 1.0) * (lleno.width() + 100)
                gb = QLinearGradient(bx, 0, bx + 50, 0)
                gb.setColorAt(0, QColor(255, 255, 255, 0))
                gb.setColorAt(0.5, QColor(255, 255, 255, 120))
                gb.setColorAt(1, QColor(255, 255, 255, 0))
                p.fillPath(forma, QBrush(gb))

        # mini gráfico de las últimas 24 horas
        g = QRectF(x, y + 80, w, 56)
        p.setFont(self.f_sub)
        sp = self._spark_paths(key, g)
        if sp is not None:
            linea, area, ultimo = sp
            p.save()
            p.setClipRect(QRectF(g.left() - 4, g.top() - 10, g.width() * a + 8, g.height() + 20))   # se revela de izquierda a derecha
            sombra = QLinearGradient(0, g.top(), 0, g.bottom())
            s1, s0 = QColor(col), QColor(col)
            s1.setAlpha(60)
            s0.setAlpha(4)
            sombra.setColorAt(0, s1)
            sombra.setColorAt(1, s0)
            p.fillPath(area, QBrush(sombra))
            lapiz = QPen(col, 2)
            lapiz.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
            lapiz.setCapStyle(Qt.PenCapStyle.RoundCap)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(lapiz)
            p.drawPath(linea)
            p.restore()
            if a > 0.97:
                latido = 3 + 1.2 * math.sin(t * 4)
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(col)
                p.drawEllipse(QRectF(ultimo[0] - latido, ultimo[1] - latido, latido * 2, latido * 2))
        else:
            p.setPen(DIM)
            p.drawText(g, Qt.AlignmentFlag.AlignCenter, tr("Juntando datos…"))
        p.setPen(DIM)
        p.drawText(QRectF(x, r.bottom() - 24, w, 18), Qt.AlignmentFlag.AlignVCenter, tr("Últimas 24 h"))

        # foco de luz bajo el cursor (se rellena la propia ruta redondeada: borde perfecto)
        if hover_v > 0.01 and self._mpos is not None:
            off_y = round((1 - a) * 26)
            foco = QRadialGradient(self._mpos.x(), self._mpos.y() - off_y, 190)
            foco.setColorAt(0, QColor(255, 255, 255, int(40 * hover_v)))
            foco.setColorAt(1, QColor(255, 255, 255, 0))
            p.fillPath(rr, QBrush(foco))

        # destello diagonal suave al entrar el mouse
        f = (t - self._brillo.get(idx, 0)) / 0.8
        if 0 <= f < 1:
            f = 1 - (1 - f) ** 2    # arranca rápido y frena
            h_ = r.height()
            skew = 46.0
            cx = r.left() - 70 + f * (r.width() + 140)
            norma = math.hypot(h_, skew)
            nx, ny = h_ / norma, skew / norma    # perpendicular a la banda inclinada
            mitad = 38.0
            c = QPointF(cx, r.center().y())
            gb = QLinearGradient(c.x() - nx * mitad, c.y() - ny * mitad, c.x() + nx * mitad, c.y() + ny * mitad)
            alfa = int(46 * math.sin(math.pi * min(1.0, f)))
            gb.setColorAt(0, QColor(255, 255, 255, 0))
            gb.setColorAt(0.5, QColor(255, 255, 255, alfa))
            gb.setColorAt(1, QColor(255, 255, 255, 0))
            p.fillPath(rr, QBrush(gb))
        p.setOpacity(1.0)

    def showEvent(self, e):
        self._t_show = time.time()
        self._last = time.perf_counter()
        self._set_ivl(16)
        super().showEvent(e)

    def _tick(self):
        ahora = time.perf_counter()
        dt = max(0.001, min(0.05, ahora - self._last))
        self._last = ahora
        if not self.isVisible() or not self.window().isVisible():
            return
        k_hover = 1 - math.exp(-16 * dt)
        k_press = 1 - math.exp(-30 * dt)
        k_nivel = 1 - math.exp(-9 * dt)
        entrando = time.time() - self._t_show < 0.7 + 0.10 * max(1, len(self._rows)) + 0.1
        mover = set()

        for i, (kind, _y, _h, _d) in enumerate(self._rows):
            if kind != "card":
                continue
            h_ = self._lift.get(i, 0.0)
            nuevo = h_ + ((1.0 if i == self._hover else 0.0) - h_) * k_hover
            if abs(nuevo - (1.0 if i == self._hover else 0.0)) < 0.004:
                nuevo = 1.0 if i == self._hover else 0.0
            if nuevo != h_:
                mover.add(i)
            self._lift[i] = nuevo
            z_ = self._pz.get(i, 0.0)
            nz = z_ + ((1.0 if i == self._pz_idx else 0.0) - z_) * k_press
            if abs(nz - (1.0 if i == self._pz_idx else 0.0)) < 0.004:
                nz = 1.0 if i == self._pz_idx else 0.0
            if nz != z_:
                mover.add(i)
            self._pz[i] = nz
            f = (time.time() - self._brillo.get(i, 0)) / 0.8
            if 0 <= f < 1:
                mover.add(i)

        # número y barra se deslizan hasta el valor nuevo
        for i, (kind, _y, _h, d) in enumerate(self._rows):
            if kind != "card" or d.level is None:
                continue
            key = d.key or d.name
            actual = self._disp.get(key, d.level)
            if actual != d.level:
                actual += (d.level - actual) * k_nivel
                if abs(d.level - actual) < 0.1:
                    actual = d.level
                self._disp[key] = actual
                mover.add(i)
            else:
                self._disp[key] = actual

        activo = entrando or bool(mover) or self._hover >= 0 or self._pz_idx >= 0
        pulsa = [i for i, (kind, _y, _h, d) in enumerate(self._rows)
                 if kind == "card" and (d.charging or (d.level is not None and d.level <= 15))]
        if entrando:
            self.update()
        else:
            for i in mover:
                self.update(self._card_rect(i))
            if pulsa:   # tarjetas con algo vivo (carga, batería baja)
                for i in pulsa:
                    self.update(self._card_rect(i))
        self._set_ivl(16 if (activo or pulsa) else 60)


class Toast(QWidget):
    """Aviso flotante propio, abajo a la derecha. Se ve aunque Windows tenga silenciadas las notificaciones."""
    _vivos = []

    def __init__(self, titulo, texto):
        super().__init__(None, Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint
                         | Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.titulo, self.texto = titulo, texto
        self.setFixedSize(340, 86)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._cerrando = False
        self._t0 = time.time()
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._paso)

    @classmethod
    def mostrar(cls, titulo, texto, ms=5000):
        for t in list(cls._vivos):   # un solo aviso a la vez
            t.close()
        t = cls(titulo, texto)
        cls._vivos.append(t)
        t.destroyed.connect(lambda _o=None, x=t: cls._vivos.remove(x) if x in cls._vivos else None)
        pantalla = QApplication.primaryScreen().availableGeometry()
        t._fin = QPoint(pantalla.right() - t.width() - 16, pantalla.bottom() - t.height() - 16)
        t._dur = ms / 1000.0
        t.move(t._fin.x() + 30, t._fin.y())
        t.setWindowOpacity(0.0)
        t.show()
        t._t0 = time.time()
        t._timer.start(16)

    def _paso(self):
        e = time.time() - self._t0
        if e < 0.25:
            a = 1 - (1 - e / 0.25) ** 3
        elif e < self._dur:
            a = 1.0
        else:
            a = max(0.0, 1 - (e - self._dur) / 0.3)
            if a <= 0:
                self._timer.stop()
                self.close()
                return
        self.setWindowOpacity(a)
        self.move(round(self._fin.x() + (1 - min(1.0, e / 0.25)) ** 3 * 30), self._fin.y())

    def mousePressEvent(self, e):
        self._timer.stop()
        self.close()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.TextAntialiasing)
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        p.setBrush(QColor(16, 16, 22, 245))
        p.setPen(QPen(QColor(255, 255, 255, 34), 1))
        p.drawRoundedRect(r, 16, 16)
        chip = QRectF(16, 20, 46, 46)
        c = QColor(CYAN)
        c.setAlpha(40)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(c)
        p.drawRoundedRect(chip, 13, 13)
        draw_battery(p, chip.adjusted(11, 14, -11, -14), 20, False, QColor("#f5c542"))
        p.setFont(QFont("Segoe UI", 11, QFont.Weight.DemiBold))
        p.setPen(TEXT)
        p.drawText(QRectF(76, 16, r.width() - 90, 24), Qt.AlignmentFlag.AlignVCenter, self.titulo)
        p.setFont(QFont("Segoe UI", 9))
        p.setPen(DIM)
        p.drawText(QRectF(76, 40, r.width() - 90, 36), Qt.AlignmentFlag.AlignTop | Qt.TextFlag.TextWordWrap, self.texto)


class HistoryChart(QWidget):
    """Gráfico de la batería de un dispositivo en las últimas horas/días."""

    def __init__(self):
        super().__init__()
        self.pts, self.hours = [], 24
        self.f = QFont("Segoe UI", 9)
        self.setMinimumHeight(240)

    def set_data(self, pts, hours):
        self.pts, self.hours = list(pts), hours
        self.update()

    def animar(self):
        a = QVariantAnimation(self)
        a.setDuration(900)
        a.setStartValue(0.0)
        a.setEndValue(1.0)
        a.setEasingCurve(QEasingCurve.Type.OutCubic)
        a.valueChanged.connect(self._avance)
        a.start(QVariantAnimation.DeletionPolicy.DeleteWhenStopped)

    def _avance(self, v):
        self._k = v
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        W, H = self.width(), self.height()
        card = QRectF(0.5, 0.5, W - 1, H - 1)
        p.setBrush(QColor("#191822"))
        p.setPen(QPen(QColor("#2e2c3d"), 1))
        p.drawRoundedRect(card, 14, 14)
        plot = QRectF(46, 16, W - 46 - 18, H - 16 - 32)
        if plot.width() < 40 or plot.height() < 40:
            return
        now = time.time()
        t0 = now - self.hours * 3600
        span = float(self.hours * 3600)

        def X(t):
            return plot.left() + getattr(self, "_k", 1.0) * (t - t0) / span * plot.width()

        def Y(v):
            return plot.bottom() - v / 100.0 * plot.height()

        p.setFont(self.f)
        for v in (0, 25, 50, 75, 100):
            y = Y(v)
            p.setPen(QPen(QColor("#2e2c3d"), 1))
            p.drawLine(int(plot.left()), int(y), int(plot.right()), int(y))
            p.setPen(DIM)
            p.drawText(QRectF(4, y - 9, plot.left() - 10, 18),
                       Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight, f"{v}%")
        fmt = "%H:%M" if self.hours <= 24 else "%d/%m"
        for i in range(5):
            t = t0 + span * i / 4
            x = X(t)
            p.setPen(DIM)
            align = (Qt.AlignmentFlag.AlignLeft if i == 0 else Qt.AlignmentFlag.AlignRight if i == 4
                     else Qt.AlignmentFlag.AlignHCenter)
            box = QRectF(x - 40 if i not in (0, 4) else (x if i == 0 else x - 80), plot.bottom() + 8, 80, 18)
            p.drawText(box, align | Qt.AlignmentFlag.AlignVCenter, time.strftime(fmt, time.localtime(t)))

        pts = [q for q in self.pts if q[0] >= t0 - HISTORY_GAP_S]
        visible = [q for q in pts if q[0] >= t0]
        if not visible:
            p.setPen(DIM)
            p.drawText(plot, Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap,
                       tr("Todavía no hay datos en este período.\nDejá la app abierta y el gráfico se va armando solo."))
            return
        p.setClipRect(plot.adjusted(-2, -4, 2, 4))
        for a, b in zip(pts, pts[1:]):
            if b[0] - a[0] > HISTORY_GAP_S:
                continue  # hueco largo (PC apagada, dispositivo apagado): no se une con una línea
            p.setPen(QPen(OK if b[2] else CYAN, 2.4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.drawLine(int(X(a[0])), int(Y(a[1])), int(X(b[0])), int(Y(b[1])))
        last = pts[-1]
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(OK if last[2] else level_color(last[1]))
        p.drawEllipse(QRectF(X(last[0]) - 4, Y(last[1]) - 4, 8, 8))
        p.setClipping(False)


APP_QSS = r"""
#appwin { background: transparent; }
QFrame#shell { background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #1b1a24, stop:1 #0f0e15);
               border: 1px solid rgba(34,211,238,150); border-radius: 8px; }
#apptitle { font-size: 17px; font-weight: 700; }
QFrame#tabs { background: rgba(255,255,255,8); border: 1px solid #2e2c3d; border-radius: 12px; }
QPushButton#tab { background: transparent; border: 1px solid transparent; border-radius: 9px;
                  padding: 8px 4px; color: rgba(232,247,251,190); font-size: 13px; }
QPushButton#tab:hover { background: #221f2e; }
QPushButton#tab:checked { border: 1px solid #22d3ee; color: #e8f7fb; background: rgba(34,211,238,30); }
QPushButton#chip { color: #2b1d00; border: 1px solid #ffe9a3; border-radius: 10px; padding: 3px 12px;
              font-size: 12px; font-weight: 700;
              background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #ffe58a, stop:0.5 #f5c542, stop:1 #c8901a); }
QPushButton#iconbtn { background: transparent; border: none; padding: 0; font-size: 18px; color: #e8f7fb;
                      min-width: 28px; max-width: 28px; min-height: 28px; max-height: 28px; border-radius: 14px; }
QPushButton#iconbtn:hover { background: #282536; }
QPushButton#helpbtn { background: transparent; border: 2px solid #e8f7fb; padding: 0; font-size: 13px;
                      font-weight: 700; color: #e8f7fb; min-width: 24px; max-width: 24px; min-height: 24px;
                      max-height: 24px; border-radius: 13px; }
QPushButton#helpbtn:hover { background: #282536; }
QSizeGrip { background: transparent; width: 14px; height: 14px; }
QLabel { color: #e8f7fb; font-family: "Segoe UI"; font-size: 13px; }
#brand { font-size: 17px; font-weight: 600; }
#h1 { font-size: 22px; font-weight: 600; }
#dim { color: rgba(232,247,251,150); font-size: 12px; }
#card { background: #191822; border: 1px solid #2e2c3d; border-radius: 14px; }
#cardtitle { font-size: 14px; font-weight: 600; color: #22d3ee; }
#badge { color: #fbbf24; font-size: 11px; font-weight: 600; }
QPushButton { font-family: "Segoe UI"; font-size: 13px; color: #e8f7fb; background: #282536;
              border: 1px solid #2e2c3d; border-radius: 8px; padding: 8px 14px; }
QPushButton:hover { background: #332f45; }
QPushButton:disabled { color: rgba(232,247,251,90); background: #16151e; }
#primary { background: #22d3ee; color: #06222a; border: none; font-weight: 600; }
#primary:hover { background: #4fe0f3; }
#nav { text-align: left; background: transparent; border: none; padding: 10px 12px;
       color: rgba(232,247,251,170); }
#nav:hover { background: #221f2e; }
#nav:checked { background: #282536; color: #22d3ee; font-weight: 600; }
QCheckBox { color: #e8f7fb; font-family: "Segoe UI"; font-size: 13px; spacing: 10px; }
QCheckBox::indicator { width: 18px; height: 18px; border-radius: 5px;
                       border: 1px solid #423e57; background: #13121a; }
QCheckBox::indicator:checked { background: #22d3ee; border: 1px solid #22d3ee; }
QCheckBox:disabled { color: rgba(232,247,251,90); }
QCheckBox::indicator:disabled { background: #0e0d13; border: 1px solid #2e2c3d; }
QSlider::groove:horizontal { height: 6px; background: #2e2c3d; border-radius: 3px; }
QSlider::sub-page:horizontal { background: #22d3ee; border-radius: 3px; }
QSlider::handle:horizontal { width: 16px; height: 16px; margin: -5px 0; border-radius: 8px; background: #e8f7fb; }
QSpinBox { background: #13121a; color: #e8f7fb; border: 1px solid #423e57; border-radius: 6px;
           padding: 4px 8px; font-family: "Segoe UI"; font-size: 13px; min-width: 56px; }
QLineEdit { background: #13121a; color: #e8f7fb; border: 1px solid #423e57; border-radius: 6px;
            padding: 6px 8px; font-family: "Segoe UI"; font-size: 13px; }
QLineEdit:focus { border: 1px solid #22d3ee; }
QComboBox { background: #13121a; color: #e8f7fb; border: 1px solid #423e57; border-radius: 6px;
            padding: 5px 10px; font-family: "Segoe UI"; font-size: 13px; min-width: 150px; }
QComboBox::drop-down { border: none; width: 22px; }
QComboBox QAbstractItemView { background: #13121a; color: #e8f7fb; border: 1px solid #423e57;
                              selection-background-color: #282536; outline: 0; }
#big { font-size: 20px; font-weight: 600; color: #22d3ee; }
QScrollArea { background: transparent; border: none; }
QListWidget { background: #13121a; border: 1px solid #423e57; border-radius: 8px; color: #e8f7fb;
              font-family: "Segoe UI"; font-size: 13px; outline: 0; }
QListWidget::item { padding: 8px 10px; }
QListWidget::item:selected { background: #282536; color: #22d3ee; }
QScrollBar:vertical { background: transparent; width: 10px; }
QScrollBar::handle:vertical { background: #3a364c; border-radius: 5px; min-height: 30px; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
QScrollBar:horizontal { background: transparent; height: 8px; }
QScrollBar::handle:horizontal { background: #3a364c; border-radius: 4px; min-width: 30px; }
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal { width: 0; }
QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal { background: transparent; }
"""


APP_QSS += r"""
#card { background: rgba(255,255,255,9); border: none; border-radius: 18px; }
#cardtitle { font-size: 12px; font-weight: 700; color: rgba(232,247,251,150); }
QFrame#tabs { background: rgba(255,255,255,10); border: none; border-radius: 19px; }
QPushButton#tab { border: none; border-radius: 15px; }
QPushButton#tab:checked { background: #22d3ee; color: #0f0e15; font-weight: 700; border: none; }
QPushButton { background: rgba(255,255,255,14); border: none; border-radius: 12px; }
QPushButton:hover { background: rgba(255,255,255,28); }
QPushButton#primary { background: #22d3ee; color: #0f0e15; font-weight: 700; }
QLineEdit, QComboBox, QSpinBox { background: rgba(255,255,255,10); border: 1px solid transparent; border-radius: 10px; }
QLineEdit:focus, QComboBox:hover, QSpinBox:focus { border: 1px solid #22d3ee; }
QCheckBox::indicator { border-radius: 9px; }
QListWidget { background: transparent; border: none; }
QListWidget::item { background: rgba(255,255,255,10); border-radius: 14px; margin: 3px 0; }
QListWidget::item:selected { background: rgba(34,211,238,40); }
QScrollBar:vertical { width: 6px; background: transparent; }
QMenu { background: #191822; color: #e8f7fb; border: 1px solid #332f45; padding: 6px; }
QMenu::item { padding: 7px 26px; border-radius: 8px; }
QMenu::item:selected { background: rgba(34,211,238,45); }
QMenu::separator { height: 1px; background: #2e2c3d; margin: 5px 10px; }
"""


class Rueda(QObject):
    """La rueda siempre desplaza la página (con suavidad): nunca cambia listas, números ni barras."""

    def __init__(self, win):
        super().__init__(win)
        self.win, self.anims = win, {}

    def eventFilter(self, obj, e):
        if e.type() != QEvent.Type.Wheel or not isinstance(obj, QWidget) or isinstance(obj, QScrollBar):
            return False
        if obj.window() is not self.win:   # la lista desplegada de un combo es otra ventana
            return False
        area = obj
        while area is not None and not isinstance(area, QScrollArea):
            area = area.parentWidget()
        if area is None:
            return False
        bar = area.verticalScrollBar()
        anim = self.anims.get(bar)
        if anim is None:
            anim = self.anims[bar] = QPropertyAnimation(bar, b"value", self)
            anim.setEasingCurve(QEasingCurve.Type.OutCubic)
            anim.setDuration(240)
        if not e.pixelDelta().isNull() and e.angleDelta().y() % 120:   # panel táctil: ya es suave
            anim.stop()
            bar.setValue(bar.value() - e.pixelDelta().y())
        else:
            desde = anim.endValue() if anim.state() == QPropertyAnimation.State.Running else bar.value()
            hasta = max(bar.minimum(), min(bar.maximum(), int(desde - e.angleDelta().y() * 0.8)))
            anim.stop()
            anim.setStartValue(bar.value())
            anim.setEndValue(hasta)
            anim.start()
        e.accept()
        return True


class Fondo(QFrame):
    """Marco de la ventana con luces de color que flotan.

    Las luces son elipses que NUNCA salen de la franja inferior que se repinta. Antes eran círculos enormes y,
    como solo se repintaba la franja (y las zonas donde se mueven las tarjetas), quedaban cortes rectangulares
    visibles en el fondo. Ahora lo que se repinta y lo que se dibuja coinciden siempre.
    """
    RY = 130   # alto (radio vertical) de cada luz

    def __init__(self, activo):
        super().__init__()
        self.activo, self.t = activo, 0.0
        self._n = 0
        self._last = time.perf_counter()
        timer = QTimer(self)
        timer.setTimerType(Qt.TimerType.CoarseTimer)
        timer.timeout.connect(self._paso)
        timer.start(40)

    def _franja_top(self):
        H = self.height()
        return max(0, int(H * 0.79 - self.RY) - 3)

    def _paso(self):
        ahora = time.perf_counter()
        dt = min(0.2, ahora - self._last)
        self._last = ahora
        if self.isVisible() and not self.window().isMinimized() and self.activo():
            self._n += 1
            activa = self.window().isActiveWindow()
            if activa or self._n % 4 == 0:   # en segundo plano, a un cuarto
                self.t += dt * (1.0 if activa else 1.0)
                top = self._franja_top()
                self.update(0, top, self.width(), self.height() - top)

    def paintEvent(self, e):
        super().paintEvent(e)
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        W, H, t = self.width(), self.height(), self.t
        marco = QPainterPath()   # misma forma redondeada que el borde del QSS; se rellena (antialias), no se recorta
        marco.addRoundedRect(QRectF(self.rect()).adjusted(1, 1, -1, -1), 17, 17)
        borde_sup = QLinearGradient(0, 0, W, 0)
        for pos, a in ((0, 0), (0.5, 150), (1, 0)):
            c = QColor(CYAN)
            c.setAlpha(a)
            borde_sup.setColorAt(pos, c)
        p.fillRect(QRectF(18, 1, max(0, W - 36), 1.5), QBrush(borde_sup))
        luz = QRadialGradient(W * 0.5, 0, W * 0.8)
        c = QColor(CYAN)
        c.setAlpha(38)
        luz.setColorAt(0, c)
        c.setAlpha(0)
        luz.setColorAt(1, c)
        p.fillPath(marco, QBrush(luz))
        rx = max(1.0, W * 0.5)
        for i, col in enumerate((QColor("#5e5ce6"), QColor(CYAN))):   # luces suaves que derivan
            cx = W * (0.5 + 0.45 * math.sin(t * (0.16 + i * 0.07) + i * 3))
            cy = H * (0.95 - 0.1 * i + 0.06 * math.cos(t * 0.2 + i))
            g = QRadialGradient(0, 0, rx)
            c = QColor(col)
            c.setAlpha(46)
            g.setColorAt(0, c)
            c.setAlpha(0)
            g.setColorAt(1, c)
            pincel = QBrush(g)
            pincel.setTransform(QTransform().translate(cx, cy).scale(1.0, self.RY / rx))   # elipse achatada
            p.fillPath(marco, pincel)


def clave_del_dueno():
    """La clave privada, solo si está en ESTA PC y corresponde a la pública. Sin ella no hay pestaña Claves."""
    aqui = os.path.dirname(os.path.abspath(__file__))
    for ruta in (os.path.join(aqui, "herramientas", "clave_privada.txt"),
                 os.path.join(os.environ.get("APPDATA", ""), "BateryPeek", "clave_privada.txt")):
        try:
            with open(ruta, encoding="utf-8-sig") as fh:
                seed = bytes.fromhex(fh.read().strip())[:32]
            if licencia.publica_de(seed).hex() == licencia.PUBLIC_KEY_HEX.lower():
                return seed, os.path.join(os.path.dirname(ruta), "licencias_emitidas.txt")
        except (OSError, ValueError):
            pass
    return None


APP_QSS += r"""
QFrame#shell { background: #08080c; border: 1px solid rgba(255,255,255,22); }
QFrame#tabs { background: transparent; border-radius: 0; }
QPushButton#tab, QPushButton#tab:hover { background: transparent; color: #77758a; font-size: 14px; }
QPushButton#tab:checked { background: transparent; color: #ffffff; }
#card { background: rgba(255,255,255,7); }
#apptitle { font-size: 22px; font-weight: 300; }
"""


class Selector(QWidget):
    """El selector redondeado que se desliza detrás de la pestaña activa."""

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(255, 255, 255, 42))
        p.drawRoundedRect(QRectF(self.rect()), 13, 13)


class BotonOro(QPushButton):
    """Botón dorado: halo que late, brillo que lo cruza y destellos."""

    def __init__(self):
        super().__init__("")
        self.setFont(QFont("Segoe UI", 10, QFont.Weight.Bold))
        self.setFixedHeight(42)
        timer = QTimer(self)
        timer.timeout.connect(lambda: self.isVisible() and self.update())
        timer.start(30)

    def sizeHint(self):
        return QSize(QFontMetrics(self.font()).horizontalAdvance(self.text()) + 52, 42)

    def setText(self, texto):
        super().setText(texto)
        self.setMinimumWidth(self.sizeHint().width())
        self.updateGeometry()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        t = time.time()
        r = QRectF(self.rect()).adjusted(6, 6, -6, -6)
        pulso = 0.5 + 0.5 * math.sin(t * 3.2)
        p.setBrush(Qt.BrushStyle.NoBrush)
        for n in range(1, 6):   # halo
            p.setPen(QPen(QColor(255, 196, 50, int((20 + 45 * pulso) / n)), n * 2))
            p.drawRoundedRect(r, 15, 15)
        g = QLinearGradient(r.topLeft(), r.bottomRight())
        for pos, c in ((0, "#fff0a8"), (0.45, "#f7c531"), (1, "#e2850f")):
            g.setColorAt(pos, QColor(c))
        forma = QPainterPath()
        forma.addRoundedRect(r, 15, 15)
        p.fillPath(forma, QBrush(g))
        x = r.left() - 60 + (t * 0.7 % 1.0) * (r.width() + 120)
        gb = QLinearGradient(x, 0, x + 46, 0)
        gb.setColorAt(0, QColor(255, 255, 255, 0))
        gb.setColorAt(0.5, QColor(255, 255, 255, 170))
        gb.setColorAt(1, QColor(255, 255, 255, 0))
        p.fillPath(forma, QBrush(gb))
        p.setPen(QColor("#2b1a00"))
        p.drawText(r, Qt.AlignmentFlag.AlignCenter, self.text())


class TileEstilo(QPushButton):
    def __init__(self, key, nombre, bloqueado, actual):
        super().__init__("")
        self.key, self.nombre, self.bloqueado, self.actual = key, nombre, bloqueado, actual
        self.setFixedHeight(112)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(2, 2, -2, -2)
        p.setBrush(QColor(255, 255, 255, 22 if self.underMouse() else 11))
        p.setPen(QPen(CYAN, 2) if self.actual else Qt.PenStyle.NoPen)
        p.drawRoundedRect(r, 14, 14)
        pill = QRectF(r.center().x() - 105, r.top() + 14, 210, 42)
        paint_pill_bg(p, pill, 6 if self.key in RECTOS else 21, self.key)
        for i, (kind, nivel) in enumerate((("mouse", 82), ("keyboard", 100), ("headset", 46))):
            x = pill.left() + 14 + i * 66
            draw_ring(p, QRectF(x, pill.top() + 8, 26, 26), Dev("", kind, nivel, i == 1))
            p.setFont(QFont("Segoe UI", 8, QFont.Weight.Bold))
            p.setPen(TEXT)
            p.drawText(QRectF(x + 29, pill.top(), 34, 42), Qt.AlignmentFlag.AlignVCenter, f"{nivel}%")
        p.setFont(QFont("Segoe UI", 10, QFont.Weight.DemiBold))
        p.setPen(TEXT)
        p.drawText(QRectF(r.left(), r.bottom() - 36, r.width(), 24), Qt.AlignmentFlag.AlignCenter, tr(self.nombre))
        if self.bloqueado:
            p.setPen(QColor("#f5c542"))
            p.drawText(QRectF(r.right() - 34, r.top() + 4, 28, 20), Qt.AlignmentFlag.AlignCenter, "★")
        elif self.actual:
            p.setPen(CYAN)
            p.drawText(QRectF(r.right() - 34, r.top() + 4, 28, 20), Qt.AlignmentFlag.AlignCenter, "✓")


class GaleriaEstilos(QDialog):
    def __init__(self, win):
        super().__init__(win)
        self.win = win
        self.setWindowTitle(tr("Estilos de la pastilla"))
        self.resize(820, 600)
        self.setStyleSheet(build_qss() + " QDialog { background: #0e0d14; } QScrollArea, QScrollArea > QWidget > QWidget { background: transparent; }")
        lay = QVBoxLayout(self)
        arriba = QHBoxLayout()
        titulo = QLabel(tr("Estilos de la pastilla"))
        titulo.setStyleSheet("font-size: 20px; font-weight: 300;")
        arriba.addWidget(titulo, 1)
        cerrar = QPushButton(tr("Cerrar"))
        cerrar.clicked.connect(self.accept)
        arriba.addWidget(cerrar)
        lay.addLayout(arriba)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        cont = QWidget()
        self.grid = QGridLayout(cont)
        self.grid.setSpacing(12)
        scroll.setWidget(cont)
        lay.addWidget(scroll, 1)
        self.tiles = []
        self.armar()
        timer = QTimer(self)
        timer.timeout.connect(lambda: [t.update() for t in self.tiles if t.visibleRegion().boundingRect().height() > 0])
        timer.start(40)

    def armar(self):
        premium, actual = self.win.pill.premium.active, self.win.pill.estilo()
        for n, (key, nombre) in enumerate(PILL_STYLES):
            t = TileEstilo(key, nombre, not premium and key not in GRATIS, key == actual)
            t.clicked.connect(lambda _c=False, k=key: self._elegir(k))
            self.grid.addWidget(t, n // 3, n % 3)
            self.tiles.append(t)

    def _elegir(self, key):
        if not self.win.pill.premium.active and key not in GRATIS:
            PremiumDialog(self, False).exec()
            return
        self.win._set_estilo(key)
        for t in self.tiles:
            t.actual = t.key == key


APP_QSS += r"""
* { font-family: "SF Pro Display", "Segoe UI Variable Display", "Segoe UI"; }
QFrame#shell { background: #0b0b0e; border: 1px solid rgba(255,255,255,26); border-radius: 18px; }
QFrame#tabs { background: rgba(120,120,128,56); border: none; border-radius: 19px; }
QPushButton#tab, QPushButton#tab:hover, QPushButton#tab:checked { background: transparent; border: none; border-radius: 16px; font-size: 13px; font-weight: 600; }
QPushButton#tab { color: rgba(235,235,245,150); text-align: left; padding: 0 16px; font-size: 14px; }
QFrame#side { background: rgba(255,255,255,9); border: none; border-right: 1px solid rgba(255,255,255,14); border-top-left-radius: 18px; border-bottom-left-radius: 18px; }
QFrame#tabs { background: transparent; }
QPushButton#tab:checked { color: #ffffff; }
#card { background: rgba(255,255,255,13); border: 1px solid rgba(255,255,255,10); border-radius: 22px; }
QPushButton { background: rgba(120,120,128,64); border: none; border-radius: 15px; padding: 7px 16px; font-weight: 600; }
QPushButton:hover { background: rgba(120,120,128,100); }
QPushButton:pressed { background: rgba(120,120,128,140); }
QPushButton#primary { background: #22d3ee; color: #08080b; }
QPushButton#primary:hover { background: #22d3ee; }
QLineEdit, QComboBox, QSpinBox { background: rgba(120,120,128,48); border: 1px solid transparent; border-radius: 12px; padding: 6px 10px; }
#h1 { font-size: 26px; font-weight: 700; }
QFrame#thumb { background: rgba(255,255,255,40); border: none; border-radius: 16px; }
"""


class PremiumDialog(QDialog):
    """Vidriera Premium: borde dorado que gira, vista previa de estilos y beneficios que entran de a uno."""
    ORO = ("#ffe58a", "#c8901a")

    def __init__(self, parent, activo):
        super().__init__(parent)
        self.activo, self.t0 = activo, time.time()
        self.setWindowFlags(Qt.WindowType.Dialog | Qt.WindowType.FramelessWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setFixedSize(700, 430)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(150, 20, 150, 14)
        lay.addStretch(1)
        self.cta = QPushButton(tr("Genial") if activo else "★  " + tr("Copiar mi código e ir a Discord"))
        self.cta.setFixedHeight(46)
        self.cta.setCursor(Qt.CursorShape.PointingHandCursor)
        self.cta.setStyleSheet("QPushButton { color: #2b1d00; font-size: 15px; font-weight: 800; border-radius: 8px;"
                               "background: qlineargradient(x1:0,y1:0,x2:1,y2:1, stop:0 #ffe58a, stop:0.55 #f5c542, stop:1 #c8901a); }"
                               "QPushButton:hover { background: #ffe58a; }")
        self.cta.clicked.connect(self._cta)
        lay.addWidget(self.cta)
        no = QPushButton(tr("Ahora no"))
        no.setStyleSheet("QPushButton { background: transparent; border: none; color: #8f8ca3; }")
        no.clicked.connect(self.reject)
        no.setVisible(not activo)
        lay.addWidget(no)
        timer = QTimer(self)
        timer.timeout.connect(self.update)
        timer.start(30)

    def showEvent(self, e):
        super().showEvent(e)
        if self.parent() is not None:
            c = self.parent().window().frameGeometry().center()
            self.move(c.x() - self.width() // 2, c.y() - self.height() // 2)
        fin = self.pos()
        self.anims = []
        for prop, desde, hasta, curva in ((b"windowOpacity", 0.0, 1.0, QEasingCurve.Type.OutCubic),
                                          (b"pos", fin + QPoint(0, 60), fin, QEasingCurve.Type.OutBack)):
            a = QPropertyAnimation(self, prop, self)
            a.setDuration(420)
            a.setStartValue(desde)
            a.setEndValue(hasta)
            a.setEasingCurve(curva)
            a.start()
            self.anims.append(a)

    def _cta(self):
        if not self.activo:
            QApplication.clipboard().setText(licencia.pc_id())
            QDesktopServices.openUrl(QUrl(DISCORD_URL))
        self.accept()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        t = time.time() - self.t0
        r = QRectF(2, 2, self.width() - 4, self.height() - 4)
        g = QConicalGradient(r.center(), (t * 60) % 360)
        for pos, c in ((0, self.ORO[0]), (0.25, "#3a2c0a"), (0.5, self.ORO[1]), (0.75, "#3a2c0a"), (1, self.ORO[0])):
            g.setColorAt(pos, QColor(c))
        p.setBrush(QColor("#111018"))
        p.setPen(QPen(QBrush(g), 2.5))
        p.drawRoundedRect(r, 10, 10)
        for i in range(14):   # chispas que suben
            x = 24 + (i * 197) % 652
            y = 300 - ((t * (18 + i % 5 * 6) + i * 53) % 290)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(255, 222, 120, int(50 + 50 * math.sin(t * 3 + i))))
            p.drawEllipse(QRectF(x, y, 3, 3))
        brillo = QLinearGradient(-200 + (t * 220) % 800, 0, (t * 220) % 800, 0)
        for pos, c in ((0, "#f5c542"), (0.5, "#fff8d8"), (1, "#f5c542")):
            brillo.setColorAt(pos, QColor(c))
        p.setFont(QFont("Segoe UI", 20, QFont.Weight.Bold))
        p.setPen(QPen(QBrush(brillo), 1))
        p.drawText(QRectF(0, 26, self.width(), 40), Qt.AlignmentFlag.AlignCenter,
                   tr("Sos Premium") if self.activo else tr("Desbloqueá Premium"))
        p.setFont(QFont("Segoe UI", 10))
        p.setPen(DIM)
        p.drawText(QRectF(0, 66, self.width(), 20), Qt.AlignmentFlag.AlignCenter, tr("Hacé tuya la pastilla."))
        estilo, nombre = PILL_STYLES[1 + int(t / 1.6) % (len(PILL_STYLES) - 1)]
        pill = QRectF(40, 150, 260, 54)
        paint_pill_bg(p, pill, 6 if estilo in RECTOS else 27, estilo)
        for i, (kind, nivel) in enumerate((("mouse", 82), ("keyboard", 100), ("headset", 46))):
            x = pill.left() + 22 + i * 82
            draw_ring(p, QRectF(x, pill.top() + 13, 28, 28), Dev("", kind, nivel, i == 0))
            p.setFont(QFont("Segoe UI", 9, QFont.Weight.Bold))
            p.setPen(TEXT)
            p.drawText(QRectF(x + 33, pill.top(), 44, 54), Qt.AlignmentFlag.AlignVCenter, f"{nivel}%")
        p.setFont(QFont("Segoe UI", 9))
        p.setPen(QColor("#f5c542"))
        p.drawText(QRectF(40, 214, 260, 20), Qt.AlignmentFlag.AlignCenter, tr(nombre))
        p.setFont(QFont("Segoe UI", 10))
        for i, b in enumerate(BENEFICIOS):
            a = max(0.0, min(1.0, (t - 0.25 - i * 0.18) / 0.45))
            y = 120 + i * 58
            p.setOpacity(a)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(245, 197, 66, 40))
            p.drawEllipse(QRectF(340 + (1 - a) * 40, y + 7, 28, 28))
            p.setPen(QColor("#f5c542"))
            p.drawText(QRectF(340 + (1 - a) * 40, y + 7, 28, 28), Qt.AlignmentFlag.AlignCenter, "✓")
            p.setPen(TEXT)
            p.drawText(QRectF(380 + (1 - a) * 40, y, 270, 42),
                       Qt.AlignmentFlag.AlignVCenter | Qt.TextFlag.TextWordWrap, tr(b))


def build_qss():
    """La hoja de estilo de la ventana con el acento actual."""
    rgb = f"{CYAN.red()},{CYAN.green()},{CYAN.blue()}"
    return (APP_QSS.replace("#22d3ee", CYAN.name()).replace("#4fe0f3", CYAN.lighter(120).name())
            .replace("34,211,238", rgb))


def hid_report_text():
    """Lista las colecciones HID de los dispositivos que tienen una parte 'de fabricante'.
    Es lo que hace falta para armar el perfil de un dispositivo nuevo."""
    try:
        import hid
    except ImportError:
        return tr("Falta hidapi (pip install hidapi).")
    try:
        devs = hid.enumerate()
    except Exception as e:
        return tr("No se pudo listar: {e}").format(e=e)
    vendor = {(d["vendor_id"], d["product_id"]) for d in devs if d["usage_page"] >= 0xFF00}
    rows = sorted((d for d in devs if (d["vendor_id"], d["product_id"]) in vendor),
                  key=lambda d: (d["vendor_id"], d["product_id"], d["interface_number"], d["usage_page"]))
    lines = [f'{d["vendor_id"]:04X}:{d["product_id"]:04X}  {d.get("product_string") or "?"}  | '
             f'interfaz={d["interface_number"]} usage_page=0x{d["usage_page"]:04X} usage=0x{d["usage"]:04X}'
             for d in rows]
    return "\n".join(lines) or tr("No se encontraron dispositivos con parte de fabricante.")


def dark_titlebar(widget):
    """Barra de título oscura en Windows 10/11 (si no se puede, queda la normal)."""
    if sys.platform != "win32":
        return
    try:
        import ctypes
        hwnd = int(widget.winId())
        val = ctypes.c_int(1)
        for attr in (20, 19):  # DWMWA_USE_IMMERSIVE_DARK_MODE (19 en Windows 10 viejo)
            ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, attr, ctypes.byref(val), ctypes.sizeof(val))
    except Exception:
        pass


class AddDeviceDialog(QDialog):
    """Agregar a mano un dispositivo que no aparece solo: elegirlo de la lista, importar un perfil
    o mandar un informe para que lo agreguen."""

    TIPOS = [("keyboard", "Teclado"), ("mouse", "Mouse"), ("headset", "Auriculares"),
             ("gamepad", "Joystick"), ("other", "Otro")]

    def __init__(self, parent, on_reload):
        super().__init__(parent)
        self.on_reload = on_reload
        self._por = {}
        self.setWindowTitle(tr("Agregar dispositivo"))
        self.setStyleSheet(build_qss() + "QDialog { background: #0e0d13; }")
        self.setMinimumWidth(480)
        l = QVBoxLayout(self)
        l.setContentsMargins(22, 20, 22, 18)
        l.setSpacing(12)
        t = QLabel(tr("Agregar dispositivo"))
        t.setObjectName("h1")
        l.addWidget(t)
        d = QLabel(tr("Elegí tu dispositivo de la lista. Aparecen los que tienen una parte de fabricante, que es "
                      "donde suele estar la batería. Los Bluetooth se muestran solos cuando Windows informa su batería."))
        d.setWordWrap(True)
        d.setObjectName("dim")
        l.addWidget(d)
        self.chk_all = QCheckBox(tr("Mostrar todos los dispositivos USB"))
        self.chk_all.toggled.connect(lambda _v: self._fill())
        l.addWidget(self.chk_all)
        self.lista = QListWidget()
        self.lista.setMinimumHeight(170)
        self.lista.currentItemChanged.connect(self._on_pick)
        l.addWidget(self.lista)

        row = QHBoxLayout()
        row.setSpacing(10)
        row.addWidget(QLabel(tr("Nombre")))
        self.nombre = QLineEdit()
        self.nombre.setPlaceholderText(tr("Marca y modelo"))
        row.addWidget(self.nombre, 1)
        self.tipo = QComboBox()
        for k, label in self.TIPOS:
            self.tipo.addItem(tr(label), k)
        row.addWidget(self.tipo)
        l.addLayout(row)

        b1 = QPushButton(tr("Importar un perfil (.json)…"))
        b1.clicked.connect(self._importar)
        b2 = QPushButton(tr("Pedir que lo agreguen"))
        b2.setObjectName("primary")
        b2.clicked.connect(self._pedir)
        brow = QHBoxLayout()
        brow.addWidget(b1)
        brow.addWidget(b2)
        brow.addStretch(1)
        l.addLayout(brow)
        self.msg = QLabel("")
        self.msg.setWordWrap(True)
        self.msg.setObjectName("dim")
        l.addWidget(self.msg)
        cerrar = QPushButton(tr("Cerrar"))
        cerrar.clicked.connect(self.accept)
        l.addWidget(cerrar, 0, Qt.AlignmentFlag.AlignRight)
        self._fill()

    @staticmethod
    def _dispositivos():
        """{(vid, pid): {nombre, marca, vendor}} de lo que Windows ve por USB, o None si falta hidapi."""
        try:
            import hid
        except ImportError:
            return None
        try:
            devs = hid.enumerate()
        except Exception:
            return {}
        por = {}
        for dv in devs:
            e = por.setdefault((dv["vendor_id"], dv["product_id"]), {"nombre": "", "marca": "", "vendor": False})
            e["nombre"] = e["nombre"] or (dv.get("product_string") or "")
            e["marca"] = e["marca"] or (dv.get("manufacturer_string") or "")
            e["vendor"] = e["vendor"] or dv["usage_page"] >= 0xFF00
        return por

    def _fill(self):
        self.lista.clear()
        self._por = self._dispositivos()
        if self._por is None:
            self.msg.setText(tr("Falta hidapi (pip install hidapi)."))
            return
        cubiertos = {(_int(p["vid"]), pid) for p in get_profiles().values() for pid in profile_pids(p)}
        filas = sorted(self._por.items(), key=lambda kv: (not kv[1]["vendor"], kv[1]["nombre"].lower(), kv[0]))
        for (vid, pid), e in filas:
            if not e["vendor"] and not self.chk_all.isChecked():
                continue
            nombre = (e["marca"] + " " + e["nombre"]).strip() or tr("Dispositivo sin nombre")
            txt = f"{nombre}   ·   {vid:04X}:{pid:04X}"
            if (vid, pid) in cubiertos:
                txt += "   ✓ " + tr("ya tiene perfil")
            it = QListWidgetItem(txt)
            it.setData(Qt.ItemDataRole.UserRole, (vid, pid))
            self.lista.addItem(it)
        if not self.lista.count():
            self.msg.setText(tr("No se encontró ningún dispositivo con parte de fabricante. "
                                "Probá con \"Mostrar todos\" o encendelo y movelo para que despierte."))

    def _on_pick(self, cur, _prev):
        if cur is None:
            return
        e = (self._por or {}).get(cur.data(Qt.ItemDataRole.UserRole))
        if e and not self.nombre.text().strip():
            self.nombre.setText((e["marca"] + " " + e["nombre"]).strip())

    def _elegido(self):
        it = self.lista.currentItem()
        return it.data(Qt.ItemDataRole.UserRole) if it else None

    def _importar(self):
        ruta, _ = QFileDialog.getOpenFileName(self, tr("Elegí un perfil"), "", "JSON (*.json)")
        if not ruta:
            return
        try:
            p = json.loads(Path(ruta).read_text(encoding="utf-8-sig"))
            validate_profile(p)
            dest = CFG_PATH.parent / "perfiles"
            dest.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ruta, dest / Path(ruta).name)
        except Exception as e:
            self.msg.setText(tr("No se pudo importar: {e}").format(e=e))
            return
        self.on_reload()
        self.msg.setText(tr("Listo: {n} quedó agregado. Si el dispositivo está encendido, aparece en unos segundos.")
                         .format(n=p["nombre"]))
        self._fill()

    def _pedir(self):
        sel = self._elegido()
        nombre = self.nombre.text().strip()
        if sel is None and not nombre:
            self.msg.setText(tr("Elegí el dispositivo de la lista o escribí su nombre."))
            return
        elegido = f"{sel[0]:04X}:{sel[1]:04X}" if sel else ""
        QApplication.clipboard().setText(
            diagnostico.informe(VERSION, CFG_PATH.parent, nombre, self.tipo.currentData(), elegido))
        webbrowser.open(f"https://github.com/{actualizador.REPO}/issues/new?title=Agregar+dispositivo")
        self.msg.setText(tr("Se copió el informe. Pegalo con Ctrl+V en la página que se abrió y envialo."))


class BotonGirar(QPushButton):
    """Botón de actualizar: gira mientras actualiza y muestra un ✓ al terminar (antes no daba ninguna señal)."""

    def __init__(self):
        super().__init__("")
        self.setFixedSize(28, 28)
        self._ang, self._ok = 0.0, False
        self._anim = QVariantAnimation(self)
        self._anim.setStartValue(0.0)
        self._anim.setEndValue(360.0)
        self._anim.setDuration(750)
        self._anim.setEasingCurve(QEasingCurve.Type.InOutCubic)
        self._anim.valueChanged.connect(self._girar)
        self._anim.finished.connect(self._fin)

    def girar(self):
        self._ok = False
        self._anim.stop()
        self._anim.start()

    def _girar(self, v):
        self._ang = float(v)
        self.update()

    def _fin(self):
        self._ang, self._ok = 0.0, True
        self.update()
        QTimer.singleShot(1300, self._reset)

    def _reset(self):
        self._ok = False
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        c = QPointF(self.width() / 2, self.height() / 2)
        if self.underMouse():
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor("#282536"))
            p.drawEllipse(QRectF(self.rect()).adjusted(1, 1, -1, -1))
        if self._ok:
            p.setPen(QPen(CYAN, 2.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
            p.drawPolyline([QPointF(c.x() - 5, c.y()), QPointF(c.x() - 1.5, c.y() + 4), QPointF(c.x() + 5.5, c.y() - 4)])
            return
        p.translate(c)
        p.rotate(self._ang)
        pen = QPen(QColor("#e8f7fb"), 2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
        p.setPen(pen)
        r = 7.0
        p.drawArc(QRectF(-r, -r, 2 * r, 2 * r), 40 * 16, 280 * 16)
        th = math.radians(320)   # punta de flecha al final del arco
        ex, ey = r * math.cos(th), -r * math.sin(th)
        tx, ty = -math.sin(th), -math.cos(th)
        nx, ny = -ty, tx
        p.drawPolyline([QPointF(ex - tx * 3 + nx * 3.2, ey - ty * 3 + ny * 3.2), QPointF(ex + tx * 1.5, ey + ty * 1.5),
                        QPointF(ex - tx * 3 - nx * 3.2, ey - ty * 3 - ny * 3.2)])


def icono_nav(tipo, size=22):
    """Íconos de la barra lateral dibujados a mano (línea fina): se ven nítidos y heredan el color de la pestaña."""
    def pix(color):
        k = 2
        pm = QPixmap(size * k, size * k)
        pm.setDevicePixelRatio(k)
        pm.fill(Qt.GlobalColor.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.scale(size / 24.0, size / 24.0)
        pen = QPen(QColor(color), 1.8, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        if tipo == "dispositivos":     # mouse con rueda
            p.drawRoundedRect(QRectF(6.5, 2.5, 11, 19), 5.5, 5.5)
            p.drawLine(QPointF(12, 2.8), QPointF(12, 9.5))
            p.drawLine(QPointF(6.7, 9.5), QPointF(17.3, 9.5))
        elif tipo == "general":        # controles deslizantes
            for y, x in ((6, 15), (12, 8), (18, 16)):
                p.setPen(pen)
                p.drawLine(QPointF(3.5, y), QPointF(20.5, y))
                p.setBrush(QColor("#1b1a24"))
                p.drawEllipse(QPointF(x, y), 2.6, 2.6)
        elif tipo == "diseno":         # paleta
            path = QPainterPath()
            path.moveTo(12, 2.8)
            path.cubicTo(5.5, 2.8, 2.5, 7.5, 2.8, 12.2)
            path.cubicTo(3.2, 17.5, 7.5, 21.2, 12.6, 21.2)
            path.cubicTo(14.8, 21.2, 15.2, 19.2, 13.8, 17.8)
            path.cubicTo(12.6, 16.6, 13.4, 14.6, 15.4, 14.6)
            path.lineTo(18.4, 14.6)
            path.cubicTo(20.6, 14.6, 21.4, 13.3, 21.2, 11.6)
            path.cubicTo(20.6, 6.6, 16.8, 2.8, 12, 2.8)
            p.drawPath(path)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(color))
            for x, y in ((7.6, 11.6), (10, 7.4), (15, 7.4)):
                p.drawEllipse(QPointF(x, y), 1.5, 1.5)
        elif tipo == "ayuda":          # círculo con signo de pregunta
            p.drawEllipse(QPointF(12, 12), 9.2, 9.2)
            q = QPainterPath()
            q.moveTo(9.2, 9.6)
            q.cubicTo(9.4, 6.9, 14.8, 6.7, 14.9, 9.7)
            q.cubicTo(14.9, 12, 12, 11.7, 12, 14.4)
            p.drawPath(q)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(color))
            p.drawEllipse(QPointF(12, 17.3), 1.15, 1.15)
        elif tipo == "claves":         # llave
            p.drawEllipse(QPointF(8, 15.5), 4.6, 4.6)
            p.drawLine(QPointF(11.3, 12.2), QPointF(20.5, 3.2))
            p.drawLine(QPointF(17, 6.7), QPointF(19.8, 9.5))
            p.drawLine(QPointF(14.4, 9.3), QPointF(16.4, 11.3))
        p.end()
        return pm
    ic = QIcon()
    ic.addPixmap(pix("#9a98a8"), QIcon.Mode.Normal, QIcon.State.Off)
    ic.addPixmap(pix("#ffffff"), QIcon.Mode.Normal, QIcon.State.On)
    return ic


class DragBar(QWidget):
    """Cabecera de la ventana sin marco: arrastrándola se mueve la ventana."""

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            h = self.window().windowHandle()
            if h is not None:
                h.startSystemMove()


def header_icon(size):
    """Ícono cuadrado redondeado con una batería cargando, en el color de acento."""
    pm = QPixmap(size, size)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setBrush(tint(30))
    p.setPen(QPen(tint(70), 1))
    p.drawRoundedRect(QRectF(0.5, 0.5, size - 1, size - 1), size * 0.26, size * 0.26)
    draw_battery(p, QRectF(size * 0.2, size * 0.33, size * 0.6, size * 0.34), None, True, CYAN, CYAN)
    p.end()
    return pm


class AppWindow(QWidget):
    """Ventana principal, como una app: Dispositivos / Ajustes / Avanzado."""

    def __init__(self, pill, refresh, open_profiles, labels_action, auto_action, alerts, history, prefs, updater):
        super().__init__()
        self.pill, self.refresh, self.open_profiles = pill, refresh, open_profiles
        self.updater = updater
        self.alerts, self.history, self.prefs = alerts, history, prefs
        self._custom_names = None
        self._items = []
        self.setObjectName("appwin")
        self.setWindowFlags(Qt.WindowType.Window | Qt.WindowType.FramelessWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setWindowTitle(APP_NAME)
        self.setWindowIcon(tray_icon())
        self.setStyleSheet(build_qss())
        libre = QApplication.primaryScreen().availableGeometry()
        self.setMinimumSize(min(1080, libre.width()), min(560, libre.height()))
        self.resize(min(1180, libre.width() - 20), min(720, libre.height() - 20))

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        shell = Fondo(self._animar)
        shell.setObjectName("shell")
        outer.addWidget(shell)
        raiz = QHBoxLayout(shell)
        raiz.setContentsMargins(0, 0, 0, 0)
        raiz.setSpacing(0)
        lateral = DragBar()
        lateral.setObjectName("side")
        lateral.setFixedWidth(214)
        lat = QVBoxLayout(lateral)
        lat.setContentsMargins(18, 22, 14, 16)
        lat.setSpacing(4)
        marca = QHBoxLayout()
        self.head_icon = QLabel()
        self.head_icon.setFixedSize(40, 40)
        self.head_icon.setPixmap(header_icon(40))
        marca.addWidget(self.head_icon)
        title = QLabel(APP_NAME)
        title.setObjectName("apptitle")
        marca.addWidget(title, 1)
        lat.addLayout(marca)
        self.subtitle = QLabel("")
        self.subtitle.setObjectName("dim")
        self.subtitle.setWordWrap(True)
        self.subtitle.setContentsMargins(2, 10, 0, 14)
        lat.addWidget(self.subtitle)

        tabs = QFrame()
        tabs.setObjectName("tabs")
        tl = QVBoxLayout(tabs)
        tl.setContentsMargins(0, 0, 0, 0)
        tl.setSpacing(4)
        self.tab_buttons = []
        self.dueno = clave_del_dueno()
        pestanas = [("dispositivos", tr("Dispositivos"), 0), ("general", tr("General"), 3), ("diseno", tr("Diseño"), 2)]
        if self.dueno:
            pestanas.append(("claves", tr("Claves"), 9))
        pestanas_abajo = [("ayuda", tr("Ayuda"), 4)]   # abajo del todo, separada del resto
        for grupo, lista in ((0, pestanas), (1, pestanas_abajo)):
            if grupo == 1:
                tl.addStretch(1)
            for icono, text, page in lista:
                b = QPushButton("  " + text)
                b.setObjectName("tab")
                b.setIcon(icono_nav(icono))
                b.setIconSize(QSize(22, 22))
                b.setCheckable(True)
                b.setFixedHeight(42)
                b.setProperty("page", page)
                b.setCursor(Qt.CursorShape.PointingHandCursor)
                b.clicked.connect(lambda _c=False, bb=b: self._on_nav(bb.property("page")))
                tl.addWidget(b)
                self.tab_buttons.append(b)
        self.tab_buttons[0].setChecked(True)
        lat.addWidget(tabs, 1)
        ver = QLabel(tr("Versión {v}").format(v=VERSION))
        ver.setObjectName("dim")
        ver.setWordWrap(True)
        firma = QLabel(tr("Desarrollado por Pek"))
        firma.setObjectName("dim")
        self.foot_ver = ver
        lat.addWidget(ver)
        lat.addWidget(firma)
        raiz.addWidget(lateral)

        contenido = QWidget()
        col = QVBoxLayout(contenido)
        col.setContentsMargins(22, 18, 22, 10)
        col.setSpacing(14)
        raiz.addWidget(contenido, 1)

        head = DragBar()
        hl = QHBoxLayout(head)
        hl.setContentsMargins(0, 0, 0, 0)
        hl.setSpacing(12)
        hl.addStretch(1)
        self.chip = BotonOro()
        self.chip.setCursor(Qt.CursorShape.PointingHandCursor)
        self.chip.clicked.connect(lambda _c=False: self._premium_click())
        self.chip.setObjectName("chip")
        hl.addWidget(self.chip)
        for text, name, fn in (("?", "helpbtn", lambda: self._on_nav(4)),
                               ("↻", "refrescar", lambda: self._refrescar_todo()),
                               ("✕", "iconbtn", self.hide)):
            b = BotonGirar() if name == "refrescar" else QPushButton(text)
            if name == "refrescar":
                self.btn_refrescar = b
                b.setToolTip(tr("Actualizar dispositivos"))
            else:
                b.setObjectName(name)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.clicked.connect(lambda _c=False, f=fn: f())
            hl.addWidget(b)
        col.addWidget(head)

        # páginas (el orden de este arreglo es el índice de la pila)
        self.stack = QStackedWidget()
        pages = [self._page_devices(),
                 self._page_history(),
                 self._scrolled(self._page_custom()),
                 self._scrolled(self._page_settings(labels_action, auto_action)),
                 self._scrolled(self._page_advanced())]
        self._history_page = pages[1]
        self._custom_page = pages[2]
        for page in pages:
            self.stack.addWidget(page)
        if self.dueno:
            i = self.stack.addWidget(self._scrolled(self._page_keys()))
            for b in self.tab_buttons:
                if b.property("page") == 9:
                    b.setProperty("page", i)
        self._dos_columnas()
        for cb in self.stack.findChildren(QComboBox):   # que el desplegable no ensanche la columna
            if cb is self.lang_combo:
                continue
            cb.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
            cb.setMinimumContentsLength(10)
        for chk in self.stack.findChildren(QCheckBox):   # en dos columnas no entran en una sola línea
            t = chk.text()
            if len(t) > 36 and "\n" not in t:
                chk.setText(textwrap.fill(t, 36))
        col.addWidget(self.stack, 1)

        foot = QHBoxLayout()
        self.foot_msg = QLabel("")   # estado de la búsqueda de actualizaciones (una línea, no empuja nada)
        self.foot_msg.setObjectName("dim")
        self.foot_msg.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        foot.addWidget(self.foot_msg, 1)
        self.foot_upd = QPushButton(tr("↻ Buscar actualización"))
        self.foot_upd.setObjectName("primary")
        self.foot_upd.setCursor(Qt.CursorShape.PointingHandCursor)
        self.foot_upd.clicked.connect(lambda _c=False: self.updater.install() if self.updater.info
                                      else self.updater.check(manual=True))
        self.foot_mudo = QPushButton(tr("Silenciar 1 h"))
        self.foot_mudo.clicked.connect(lambda _c=False: self._silenciar())
        copiar_r = QPushButton(tr("Copiar resumen"))
        copiar_r.clicked.connect(lambda _c=False: self._copiar_resumen(copiar_r))
        for b in (self.foot_mudo, copiar_r):
            foot.addWidget(b)
        foot.addWidget(self.foot_upd)
        foot.addWidget(QSizeGrip(self))
        self._sync_update()
        col.addLayout(foot)

    # ---- armado de páginas
    @staticmethod
    def _scrolled(w):
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setFrameShape(QFrame.Shape.NoFrame)
        sc.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        sc.setWidget(w)
        w.setAutoFillBackground(False)  # QScrollArea se lo prende y deja un fondo claro
        sc.viewport().setAutoFillBackground(False)
        return sc

    @staticmethod
    def _card(title):
        f = QFrame()
        f.setObjectName("card")
        l = QVBoxLayout(f)
        l.setContentsMargins(18, 16, 18, 16)
        l.setSpacing(12)
        info = next(((es, ab) for k, (es, _en, ab) in SECCIONES.items() if tr(k) == title), None)
        if info is None:
            t = QLabel(title)
            t.setObjectName("cardtitle")
            l.addWidget(t)
            return f, l
        l.setSpacing(6)
        t = QLabel(title)
        t.setStyleSheet("font-size: 15px; font-weight: 700; color: #e8f7fb;")
        ayuda = QLabel(tr(info[0]))
        ayuda.setObjectName("dim")
        ayuda.setWordWrap(True)
        cuerpo = QWidget()
        cl = QVBoxLayout(cuerpo)
        cl.setContentsMargins(0, 10, 0, 0)
        cl.setSpacing(12)
        for x in (t, ayuda, cuerpo):
            l.addWidget(x)
        return f, cl

    @staticmethod
    def _page_base(title, show_title=False):
        w = QWidget()
        l = QVBoxLayout(w)
        l.setContentsMargins(2, 6, 6, 10)
        l.setSpacing(14)
        if show_title:   # las demás páginas ya tienen su nombre en la pestaña
            h = QLabel(title)
            h.setObjectName("h1")
            l.addWidget(h)
        return w, l

    def _page_devices(self):
        w = QWidget()
        l = QVBoxLayout(w)
        l.setContentsMargins(0, 0, 0, 0)
        self.updated = QLabel("")   # (oculto) set_items lo sigue actualizando
        self.updated.hide()
        self.cards = CardsView()
        self.cards.history = self.history
        self.cards.help_requested.connect(lambda: self._on_nav(4))
        self.cards.add_requested.connect(self._add_device)
        self.cards.device_clicked.connect(self._open_device)
        l.addWidget(self._scrolled(self.cards), 1)
        self.cards_page = w
        return w

    def _page_history(self):
        w, l = self._page_base(tr("Historial"))
        row = QHBoxLayout()
        row.setSpacing(10)
        back = QPushButton(tr("‹  Volver"))
        back.clicked.connect(lambda: self._on_nav(0))
        row.addWidget(back)
        self.hist_title = QLabel("")
        self.hist_title.setObjectName("h1")
        row.addWidget(self.hist_title, 1)
        self.hist_dev = QComboBox(w)   # oculto: guarda qué dispositivo se está viendo
        self.hist_dev.hide()
        self.hist_range = QComboBox()
        for label, hours in ((tr("Últimas 24 horas"), 24), (tr("Últimos 3 días"), 72), (tr("Últimos 7 días"), 168)):
            self.hist_range.addItem(label, hours)
        row.addWidget(self.hist_range)
        l.addLayout(row)

        card, cl = self._card(tr("Tiempo restante estimado"))
        self.hist_est = QLabel("—")
        self.hist_est.setObjectName("big")
        self.hist_note = QLabel("")
        self.hist_note.setObjectName("dim")
        self.hist_note.setWordWrap(True)
        cl.addWidget(self.hist_est)
        cl.addWidget(self.hist_note)
        l.addWidget(card)

        self.chart = HistoryChart()
        l.addWidget(self.chart, 1)

        self.hist_stats = QLabel("")
        self.hist_stats.setObjectName("dim")
        l.addWidget(self.hist_stats)
        exportar = QPushButton(tr("Exportar historial (CSV)"))
        exportar.clicked.connect(lambda _c=False: self._exportar_csv())
        l.addWidget(exportar)

        foot = QHBoxLayout()
        note = QLabel(tr("El historial se guarda en esta PC (últimos 14 días). En verde: mientras cargaba."))
        note.setObjectName("dim")
        note.setWordWrap(True)
        foot.addWidget(note, 1)
        clear = QPushButton(tr("Borrar historial"))
        clear.clicked.connect(self._clear_history)
        foot.addWidget(clear)
        l.addLayout(foot)

        self.hist_dev.currentIndexChanged.connect(lambda _i: self._refresh_history())
        self.hist_range.currentIndexChanged.connect(lambda _i: self._refresh_history())
        return w

    def _open_device(self, name):
        self._sync_history_devices()
        self.hist_dev.setCurrentIndex(self.hist_dev.findData(name))
        self._on_nav(1)
        self.chart.animar()

    def _animar(self):
        return bool(self.pill.cfg.get("anim_ventana", True))

    def _fade(self, w):
        """Las páginas aparecen con un fundido corto. Sin desplazar el widget (eso recortaba los bordes) y sin
        efecto de opacidad sobre la lista de tarjetas (que ya se anima sola y se trababa al dibujarse dos veces)."""
        if not self._animar() or w is getattr(self, "cards_page", None):
            return
        ef = QGraphicsOpacityEffect(w)
        ef.setOpacity(0.0)
        w.setGraphicsEffect(ef)
        an = QPropertyAnimation(ef, b"opacity", w)
        an.setDuration(200)
        an.setStartValue(0.0)
        an.setEndValue(1.0)
        an.setEasingCurve(QEasingCurve.Type.OutCubic)
        an.finished.connect(lambda: w.setGraphicsEffect(None))
        an.start(QPropertyAnimation.DeletionPolicy.DeleteWhenStopped)

    def _mover_linea(self, animar=True):
        b = next((x for x in self.tab_buttons if x.isChecked()), None)
        if b is None:
            return
        if not hasattr(self, "linea"):
            self.linea = Selector(b.parentWidget())
            self.linea.lower()
            self.linea_anim = QPropertyAnimation(self.linea, b"geometry", self)
            self.linea_anim.setDuration(520)
            self.linea_anim.setEasingCurve(QEasingCurve.Type.OutBack)
            self.linea.show()
            animar = False
        fin = b.geometry()
        self.linea_anim.stop()
        if animar:
            self.linea_anim.setStartValue(self.linea.geometry())
            self.linea_anim.setEndValue(fin)
            self.linea_anim.start()
        else:
            self.linea.setGeometry(fin)

    def _on_nav(self, i):
        self.stack.setCurrentIndex(i)
        self._fade(self.stack.currentWidget())
        for b in self.tab_buttons:
            b.setChecked(b.property("page") == (0 if i == 1 else i))
        self._refresh_history()
        self._sync_custom()
        self._mover_linea()

    def _page_custom(self):
        w, l = self._page_base(tr("Personalizar"))
        d = QLabel(tr("Todo a la vista. Los cambios se guardan solos."))
        d.setWordWrap(True)
        d.setObjectName("dim")
        l.addWidget(d)
        card, cl = self._card(tr("Mis dispositivos"))
        hint = QLabel(tr("Arrastrá ⠿ para ordenar. El ojo muestra u oculta."))
        hint.setObjectName("dim")
        cl.addWidget(hint)
        self.custom_list = QListWidget()
        self.custom_list.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        self.custom_list.setDefaultDropAction(Qt.DropAction.MoveAction)
        self.custom_list.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.custom_list.model().rowsMoved.connect(lambda *a: QTimer.singleShot(0, self._reordenado))
        cl.addWidget(self.custom_list)
        l.addWidget(card)
        self._card_visual(l)
        card, cl = self._card(tr("Estilo de la pastilla"))
        self.estilo_btns = {}
        self.estilo_lbl = QLabel(tr("Estilo actual: {n}").format(n=tr(next(n for k, n in PILL_STYLES if k == self.pill.estilo()))))
        cl.addWidget(self.estilo_lbl)
        ver_todos = QPushButton("🎨  " + tr("Ver todos los estilos") + f"  ({len(PILL_STYLES)})")
        ver_todos.setObjectName("primary")
        ver_todos.clicked.connect(lambda _c=False: GaleriaEstilos(self).exec())
        cl.addWidget(ver_todos)
        fila_p = QHBoxLayout()
        for texto, accion in ((tr("Gamer"), "gamer"), (tr("Minimal"), "minimal"), (tr("Elegante"), "elegante"), (tr("Sorpresa"), "sorpresa")):
            b = QPushButton(texto)
            b.clicked.connect(lambda _c=False, a=accion: self._preset(a))
            fila_p.addWidget(b)
        cl.addLayout(fila_p)
        self.medida_sl = {}
        for key, texto, lo, hi, _base in MEDIDAS:
            fila_m = QHBoxLayout()
            et = QLabel(tr(texto))
            et.setMinimumWidth(140)
            sl = QSlider(Qt.Orientation.Horizontal)
            sl.setRange(lo, hi)
            sl.setValue(self.pill.medida(key))
            sl.valueChanged.connect(lambda v, k=key: self._set_medida(k, v))
            self.medida_sl[key] = sl
            fila_m.addWidget(et)
            fila_m.addWidget(sl, 1)
            cl.addLayout(fila_m)
        nota = QLabel(tr("La pastilla nunca pasa el alto de tu barra de tareas."))
        nota.setObjectName("dim")
        cl.addWidget(nota)
        reset = QPushButton(tr("Restablecer medidas"))
        reset.clicked.connect(lambda _c=False: self._reset_medidas())
        cl.addWidget(reset)
        chk = QCheckBox(tr("Aviso al 80% (cuida la batería)"))
        chk.setChecked(bool(self.alerts.cfg.get("aviso_80", False)))
        chk.toggled.connect(lambda v: self.alerts.set("aviso_80", bool(v)))
        cl.addWidget(chk)
        l.addWidget(card)
        l.addStretch(1)
        return w

    def _set_cfg(self, key, value):
        self.pill.set_cfg(key, value)
        self.cards.update()

    def _card_visual(self, l):
        """Iconos, efectos, sonido, luz y colores de la pastilla."""
        card, cl = self._card(tr("Iconos y animaciones"))
        cfg = self.pill.cfg
        cl.addWidget(QLabel(tr("Estilo de iconos")))
        self.cmb_estilo = QComboBox()
        for k, label in (("linea", tr("Línea moderna")), ("solido", tr("Sólido")), ("minimal", tr("Minimalista"))):
            self.cmb_estilo.addItem(label, k)
        self.cmb_estilo.setCurrentIndex(max(0, self.cmb_estilo.findData(cfg.get("estilo_iconos", "linea"))))
        self.cmb_estilo.currentIndexChanged.connect(lambda _i: self._set_cfg("estilo_iconos", self.cmb_estilo.currentData()))
        cl.addWidget(self.cmb_estilo)

        cl.addWidget(QLabel(tr("Efecto al conectar o retirar un dispositivo")))
        self.cmb_efecto = QComboBox()
        for k, label in (("destello", tr("Destello de luz")), ("parpadeo", tr("Parpadeo")), ("ninguno", tr("Ninguno"))):
            self.cmb_efecto.addItem(label, k)
        self.cmb_efecto.setCurrentIndex(max(0, self.cmb_efecto.findData(cfg.get("efecto", "destello"))))
        self.cmb_efecto.currentIndexChanged.connect(lambda _i: self._set_cfg("efecto", self.cmb_efecto.currentData()))
        cl.addWidget(self.cmb_efecto)

        def chk(text, key, default):
            c = QCheckBox(text)
            c.setChecked(bool(cfg.get(key, default)))
            c.toggled.connect(lambda v, k=key: self._set_cfg(k, bool(v)))
            cl.addWidget(c)
            return c
        chk(tr("Sonido al conectar o retirar un dispositivo"), "sonido", False)
        chk(tr("Luz animada: respira mientras algo carga"), "luz_animada", True)
        chk(tr("Luz roja cuando hay una batería baja"), "luz_baja", True)
        chk(tr("Animaciones de la ventana"), "anim_ventana", True)
        chk(tr("Evitar tapar los íconos de las apps de la barra de tareas"), "evitar_apps", True)

        cl.addWidget(QLabel(tr("Colores del nivel de batería")))
        row = QHBoxLayout()
        row.setSpacing(18)
        self.nivel_btns = {}
        for k, label in (("alta", tr("Alta")), ("media", tr("Media")), ("baja", tr("Baja"))):
            col = QVBoxLayout()
            col.setSpacing(4)
            b = QPushButton()
            b.setFixedSize(46, 22)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.clicked.connect(lambda _c=False, k=k: self._pick_nivel(k))
            self.nivel_btns[k] = b
            lab = QLabel(label)
            lab.setObjectName("dim")
            lab.setAlignment(Qt.AlignmentFlag.AlignCenter)
            col.addWidget(b, 0, Qt.AlignmentFlag.AlignCenter)
            col.addWidget(lab)
            row.addLayout(col)
        row.addStretch(1)
        reset = QPushButton(tr("Restablecer colores"))
        reset.clicked.connect(self._reset_niveles)
        row.addWidget(reset, 0, Qt.AlignmentFlag.AlignTop)
        cl.addLayout(row)
        self._sync_niveles()
        l.addWidget(card)

    def _sync_niveles(self):
        for k, b in self.nivel_btns.items():
            c = QColor(self.pill.cfg.get("col_" + k, NIVELES_DEF[k]))
            b.setStyleSheet(f"background: {c.name()}; border: 2px solid #e8f7fb; border-radius: 8px; padding: 0;")

    def _pick_nivel(self, k):
        c = QColorDialog.getColor(QColor(self.pill.cfg.get("col_" + k, NIVELES_DEF[k])), self, tr("Elegí un color"))
        if c.isValid():
            self._set_cfg("col_" + k, c.name())
            self._sync_niveles()

    def _reset_niveles(self):
        for k, v in NIVELES_DEF.items():
            self._set_cfg("col_" + k, v)
        self._sync_niveles()

    def _copy_taskbar(self):
        info = self.pill.taskbar_info()
        txt = (f"barra={info}\nrango_apps={Pill._rango_apps(info)}\nbotones={apps_barra.botones()}\n"
               f"zona={self.pill._zona}/{self.pill._zona_ef} gap={self.pill.cfg.get('gap')} "
               f"off_izq={self.pill.cfg.get('off_izq')} evitar={self.pill.evitar}\n"
               f"pastilla={self.pill.geometry()}")
        QApplication.clipboard().setText(txt)
        self.diag_lbl.setText(tr("Datos de la barra copiados."))

    def _sync_custom(self):
        names = self.prefs.known(self._items)
        if names == self._custom_names:
            return
        self._custom_names = names
        lw = self.custom_list
        lw.clear()
        for name in names:
            self._fila_dispositivo(name)
        self._alto_lista()

    def _alto_lista(self):
        lw = self.custom_list
        lw.setFixedHeight(sum(lw.item(i).sizeHint().height() + 6 for i in range(lw.count())) + 8)

    def _fila_dispositivo(self, name):
        info = self.prefs.info(name)
        item = QListWidgetItem()
        item.setData(Qt.ItemDataRole.UserRole, name)
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(12, 6, 10, 6)
        fila = QHBoxLayout()
        asa = QLabel("⠿")
        asa.setCursor(Qt.CursorShape.OpenHandCursor)
        asa.setStyleSheet("font-size: 18px; color: #8f8ca3; padding-right: 4px;")
        fila.addWidget(asa)
        edit = QLineEdit(str(info.get("alias") or ""))
        edit.setPlaceholderText(name)
        edit.setMaxLength(24)
        edit.setFixedHeight(34)
        edit.editingFinished.connect(lambda: self._set_alias(name, edit.text()))
        fila.addWidget(edit, 1)
        ojo, mas = QPushButton("👁"), QPushButton("⋯")
        for b in (ojo, mas):
            b.setCheckable(True)
            b.setFixedSize(34, 32)
            b.setStyleSheet("QPushButton { padding: 0; } QPushButton:!checked { color: #6b6880; }")
            fila.addWidget(b)
        ojo.setChecked(not self.prefs.hidden(name))
        ojo.toggled.connect(lambda on: self._set_hidden(name, not on))
        v.addLayout(fila)
        extra = QWidget()
        h = QHBoxLayout(extra)
        h.setContentsMargins(26, 0, 0, 0)
        for key, texto, maxv in (("low", tr("Aviso"), 60), ("crit", tr("Urgente"), 59)):
            sp = QSpinBox()
            sp.setRange(0, maxv)
            sp.setSpecialValueText(tr("Global"))
            sp.setSuffix(" %")
            sp.setValue(int(info.get(key) or 0))
            sp.valueChanged.connect(lambda val, k=key: self.prefs.set(name, k, int(val) or None))
            h.addWidget(QLabel(texto))
            h.addWidget(sp, 1)
        extra.hide()
        v.addWidget(extra)

        def abrir(on):
            extra.setVisible(on)
            item.setSizeHint(QSize(0, 110 if on else 66))
            self._alto_lista()

        mas.toggled.connect(abrir)
        item.setSizeHint(QSize(0, 66))
        self.custom_list.addItem(item)
        self.custom_list.setItemWidget(item, w)

    def _reordenado(self):
        lw = self.custom_list
        names = [lw.item(i).data(Qt.ItemDataRole.UserRole) for i in range(lw.count())]
        self.prefs.order[:] = names
        save_cfg(self.prefs.cfg)
        self._custom_names = None
        self._sync_custom()
        self.refresh()

    def _set_alias(self, name, text):
        text = text.strip()
        if text != str(self.prefs.info(name).get("alias") or ""):
            self.prefs.set(name, "alias", text or None)
            self.refresh()

    def _set_hidden(self, name, hidden):
        self.prefs.set(name, "hidden", bool(hidden))
        self.refresh()

    def _sync_history_devices(self):
        raw = sorted(set(self.history.names()) | {d.name for d in self._items})
        pairs = [(self.prefs.alias(n), n) for n in raw]
        have = [(self.hist_dev.itemText(i), self.hist_dev.itemData(i)) for i in range(self.hist_dev.count())]
        if pairs == have:
            return
        current = self.hist_dev.currentData()
        self.hist_dev.blockSignals(True)
        self.hist_dev.clear()
        for label, n in pairs:
            self.hist_dev.addItem(label, n)
        if current in raw:
            self.hist_dev.setCurrentIndex(self.hist_dev.findData(current))
        else:  # primera vez: el primer dispositivo que está activo y tiene historial
            pref = next((d.name for d in self._items if d.estado == "ok" and d.name in self.history.data), None)
            if pref:
                self.hist_dev.setCurrentIndex(self.hist_dev.findData(pref))
        self.hist_dev.blockSignals(False)

    def _refresh_history(self):
        self._sync_history_devices()
        name = self.hist_dev.currentData() or ""
        hours = self.hist_range.currentData() or 24
        self.chart.set_data(self.history.series(name, hours) if name else [], hours)
        self.hist_title.setText(self.prefs.alias(name) if name else "")
        pts = [q for q in self.history.series(name, hours) if q[0] >= time.time() - hours * 3600]
        cargas = sum(1 for i, q in enumerate(pts) if q[2] and (i == 0 or not pts[i - 1][2]))
        self.hist_stats.setText(tr("Mínimo {a}%  ·  Máximo {b}%  ·  Cargas: {c}").format(
            a=min(q[1] for q in pts), b=max(q[1] for q in pts), c=cargas) if pts else "")
        rest = self.history.estimate(name) if name else None
        nivel = pts[-1][1] if pts else 0
        if rest and nivel >= 5:
            self.hist_stats.setText(self.hist_stats.text() + "\n" + tr("Autonomía: ≈ {t} por carga").format(t=fmt_remaining(rest * 100 / nivel)))
        cur = next((d for d in self._items if d.name == name), None)
        rem = self.history.estimate(name) if name else None
        if not name:
            self.hist_est.setText("—")
            self.hist_note.setText(tr("Todavía no hay dispositivos."))
        elif cur is not None and cur.charging:
            full = self.history.time_to_full(name)
            self.hist_est.setText(tr("⚡ Cargando") + (f"  ·  {fmt_remaining(full)}" if full else ""))
            self.hist_note.setText(tr("El tiempo restante se calcula cuando el dispositivo está usándose a batería."))
        elif cur is not None and cur.estado != "ok":
            self.hist_est.setText("—")
            self.hist_note.setText(tr("El dispositivo está apagado o inactivo."))
        elif rem:
            self.hist_est.setText(fmt_remaining(rem))
            self.hist_note.setText(tr("Calculado con cómo bajó la batería en esta última descarga. "
                                   "Es aproximado: cambia según el uso."))
        else:
            self.hist_est.setText(tr("Calculando…"))
            self.hist_note.setText(tr("Hace falta que la batería baje un par de puntos con la app abierta "
                                   "(unos 15 minutos de uso como mínimo)."))

    def _clear_history(self):
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Question)
        box.setWindowTitle(tr("Borrar historial"))
        box.setText(tr("¿Borrar el historial de este dispositivo?"))
        yes = box.addButton(tr("Borrar"), QMessageBox.ButtonRole.DestructiveRole)
        no = box.addButton(tr("Cancelar"), QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(no)
        box.exec()
        if box.clickedButton() is yes:
            self.history.clear(self.hist_dev.currentData())
            self._refresh_history()
            self.refresh()

    def _page_settings(self, labels_action, auto_action):
        w, l = self._page_base(tr("Ajustes"))

        card, cl = self._card(tr("Pastilla en la barra de tareas"))
        row = QHBoxLayout()
        row.addWidget(QLabel(tr("Tamaño")))
        self.zoom = QSlider(Qt.Orientation.Horizontal)
        self.zoom.setRange(50, 200)
        self.zoom.setSingleStep(5)
        self.zoom.setPageStep(10)
        self.zoom_lbl = QLabel()
        self.zoom_lbl.setMinimumWidth(48)
        self.sync_zoom(self.pill.zoom)
        self.zoom.valueChanged.connect(self._on_slider)
        row.addWidget(self.zoom, 1)
        row.addWidget(self.zoom_lbl)
        cl.addLayout(row)

        self.chk_labels = QCheckBox(tr("Mostrar nombres (Mouse, Teclado, Auriculares…)"))
        self.chk_auto = QCheckBox(tr("Iniciar con Windows"))
        for chk, act in ((self.chk_labels, labels_action), (self.chk_auto, auto_action)):
            chk.setChecked(act.isChecked())
            chk.toggled.connect(act.setChecked)
            act.toggled.connect(lambda v, c=chk: self._set_checked(c, v))
            cl.addWidget(chk)
        reset = QPushButton(tr("Volver a la posición inicial"))
        reset.clicked.connect(lambda: self.pill.reset_position())
        cl.addWidget(reset, 0, Qt.AlignmentFlag.AlignLeft)
        l.addWidget(card)

        self.chk_fs = QCheckBox(tr("Ocultar la pastilla cuando hay un juego o video a pantalla completa"))
        self.chk_fs.setChecked(self.pill.hide_fullscreen)
        self.chk_fs.toggled.connect(self.pill.set_hide_fullscreen)
        cl.addWidget(self.chk_fs)

        card, cl = self._card(tr("Idioma / Language"))
        row = QHBoxLayout()
        self.lang_combo = QComboBox()
        for label, v in ((tr("Automático (idioma de Windows)"), "auto"), ("Español", "es"), ("English", "en")):
            self.lang_combo.addItem(label, v)
        self.lang_combo.setCurrentIndex(max(0, self.lang_combo.findData(self.pill.cfg.get("lang", "auto"))))
        self.lang_combo.currentIndexChanged.connect(self._on_lang)
        row.addWidget(self.lang_combo)
        row.addStretch(1)
        cl.addLayout(row)
        self.lang_note = QLabel("")
        self.lang_note.setObjectName("dim")
        self.lang_note.setWordWrap(True)
        cl.addWidget(self.lang_note)
        l.addWidget(card)

        card, cl = self._card(tr("Alertas de batería baja"))
        self.chk_alerts = QCheckBox(tr("Avisarme con una notificación cuando la batería esté baja"))
        self.chk_alerts.setChecked(self.alerts.enabled)
        self.chk_alerts.toggled.connect(lambda v: self.alerts.set("alerts_on", bool(v)))
        cl.addWidget(self.chk_alerts)
        row = QGridLayout()
        row.setHorizontalSpacing(12)
        row.setVerticalSpacing(8)
        self.sp_low = QSpinBox()
        self.sp_low.setRange(3, 60)
        self.sp_low.setSuffix(" %")
        self.sp_low.setValue(self.alerts.low)
        self.sp_crit = QSpinBox()
        self.sp_crit.setRange(1, 59)
        self.sp_crit.setSuffix(" %")
        self.sp_crit.setValue(self.alerts.crit)
        row.addWidget(QLabel(tr("Aviso a partir de")), 0, 0)
        row.addWidget(self.sp_low, 0, 1)
        row.addWidget(QLabel(tr("Aviso urgente a partir de")), 1, 0)
        row.addWidget(self.sp_crit, 1, 1)
        row.setColumnStretch(2, 1)
        cl.addLayout(row)
        self.sp_crit.setMaximum(self.sp_low.value() - 1)
        self.sp_low.setMinimum(self.sp_crit.value() + 1)
        self.sp_low.valueChanged.connect(self._on_low)
        self.sp_crit.valueChanged.connect(self._on_crit)
        test = QPushButton(tr("Probar aviso"))
        test.setFixedWidth(max(QFontMetrics(test.font()).horizontalAdvance(t)
                               for t in (tr("Probar aviso"), tr("✓ Aviso enviado"))) + 40)
        test.clicked.connect(lambda _c=False, b=test: self._probar_aviso(b))
        cl.addWidget(test, 0, Qt.AlignmentFlag.AlignLeft)
        l.addWidget(card)

        self.updater.changed.connect(self._sync_update)

        card, cl = self._card("Premium")
        self.prem_badge = QLabel()
        self.prem_badge.setObjectName("badge")
        cl.addWidget(self.prem_badge)
        self.prem_desc = QLabel()
        self.prem_desc.setWordWrap(True)
        self.prem_desc.setObjectName("dim")
        cl.addWidget(self.prem_desc)
        self.key_row = QWidget()
        kr = QHBoxLayout(self.key_row)
        kr.setContentsMargins(0, 0, 0, 0)
        self.key_edit = QLineEdit()
        self.key_edit.setPlaceholderText(tr("Pegá acá tu clave de licencia"))
        self.key_btn = QPushButton(tr("Activar Premium"))
        self.key_btn.setObjectName("primary")
        self.key_btn.clicked.connect(self._on_activate)
        self.key_edit.returnPressed.connect(self._on_activate)
        kr.addWidget(self.key_edit, 1)
        kr.addWidget(self.key_btn)
        cl.addWidget(self.key_row)
        fila_pc = QHBoxLayout()
        cod = licencia.pc_id()
        fila_pc.addWidget(QLabel(tr("Tu código de PC: {c}").format(c=cod)), 1)
        copiar = QPushButton(tr("Copiar"))
        copiar.clicked.connect(lambda _c=False: QApplication.clipboard().setText(cod))
        fila_pc.addWidget(copiar)
        cl.addLayout(fila_pc)
        self.key_msg = QLabel("")
        self.key_msg.setWordWrap(True)
        self.key_msg.setObjectName("dim")
        cl.addWidget(self.key_msg)
        self.remove_btn = QPushButton(tr("Quitar licencia"))
        self.remove_btn.clicked.connect(self._on_remove_license)
        cl.addWidget(self.remove_btn, 0, Qt.AlignmentFlag.AlignLeft)
        l.addWidget(card)

        card, cl = self._card(tr("Colores y temas"))
        note = QLabel(tr("Elegí el color de la pastilla y del panel."))
        note.setObjectName("dim")
        cl.addWidget(note)
        sw = QHBoxLayout()
        self.swatches = []
        for _tid, label, hexc in THEMES:
            b = QPushButton()
            b.setFixedSize(30, 30)
            b.setToolTip(tr(label))
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.clicked.connect(lambda _c=False, h=hexc: self._set_accent(h))
            sw.addWidget(b)
            self.swatches.append((b, hexc))
        self.custom_btn = QPushButton(tr("Otro color…"))
        self.custom_btn.clicked.connect(self._pick_accent)
        sw.addStretch(1)
        cl.addLayout(sw)
        cl.addWidget(self.custom_btn, 0, Qt.AlignmentFlag.AlignLeft)
        l.addWidget(card)

        card, cl = self._card(tr("Modo de pastilla"))
        self.chk_compact = QCheckBox(tr("Modo compacto: solo íconos y porcentaje"))
        self.chk_compact.setChecked(bool(self.pill.cfg.get("compact", False)))
        self.chk_compact.toggled.connect(self.pill.set_compact)
        cl.addWidget(self.chk_compact)
        solo = QCheckBox(tr("Mostrar solo el dispositivo más bajo"))
        solo.setChecked(bool(self.pill.cfg.get("solo_bajo", False)))
        solo.toggled.connect(self.pill.set_solo_bajo)
        cl.addWidget(solo)
        apag = QCheckBox(tr("Ocultar dispositivos apagados o inactivos"))
        apag.setChecked(bool(self.pill.cfg.get("ocultar_apagados", False)))
        apag.toggled.connect(self.pill.set_ocultar_apagados)
        cl.addWidget(apag)
        oculta = QCheckBox(tr("Ocultar la pastilla (queda solo el ícono de la bandeja)"))
        oculta.setChecked(bool(self.pill.cfg.get("pill_oculta", False)))
        oculta.toggled.connect(self.pill.set_ocultar_pastilla)
        cl.addWidget(oculta)
        fila_t = QHBoxLayout()
        fila_t.addWidget(QLabel(tr("Transparencia de la pastilla")))
        self.sl_opac = QSlider(Qt.Orientation.Horizontal)
        self.sl_opac.setRange(30, 100)
        self.sl_opac.setValue(int(self.pill.cfg.get("pill_opacidad", 100)))
        self.lbl_opac = QLabel(f"{self.sl_opac.value()}%")
        self.lbl_opac.setMinimumWidth(40)
        self.sl_opac.valueChanged.connect(lambda v: (self.pill.set_opacidad(v), self.lbl_opac.setText(f"{v}%")))
        fila_t.addWidget(self.sl_opac, 1)
        fila_t.addWidget(self.lbl_opac)
        cl.addLayout(fila_t)
        l.addWidget(card)

        card, cl = self._card(tr("Extras"))
        fila_r = QHBoxLayout()
        rec = QCheckBox(tr("Recordarme cargar a las"))
        hora = QSpinBox()
        hora.setRange(0, 23)
        hora.setSuffix(":00")
        rec.setChecked(bool(self.pill.cfg.get("rec_on", False)))
        hora.setValue(int(self.pill.cfg.get("rec_hora", 23)))
        rec.toggled.connect(lambda v: self._guardar("rec_on", bool(v)))
        hora.valueChanged.connect(lambda v: self._guardar("rec_hora", int(v)))
        fila_r.addWidget(rec, 1)
        fila_r.addWidget(hora)
        cl.addLayout(fila_r)
        atajo = QCheckBox(tr("Ctrl+Alt+B abre BateryPeek"))
        atajo.setChecked(bool(self.pill.cfg.get("atajo", False)))
        atajo.toggled.connect(lambda v: self._guardar("atajo", bool(v)))
        cl.addWidget(atajo)
        l.addWidget(card)

        card, cl = self._card(tr("Copia de seguridad"))
        self.copia_msg = QLabel(tr("Guardá tus nombres, orden y diseño en un archivo."))
        self.copia_msg.setObjectName("dim")
        self.copia_msg.setWordWrap(True)
        cl.addWidget(self.copia_msg)
        fila_c = QHBoxLayout()
        for texto, accion in ((tr("Guardar copia"), self._guardar_copia), (tr("Cargar copia"), self._cargar_copia)):
            b = QPushButton(texto)
            b.clicked.connect(lambda _c=False, a=accion: a())
            fila_c.addWidget(b)
        cl.addLayout(fila_c)
        l.addWidget(card)

        self._sync_premium()
        l.addStretch(1)
        return w

    def _guardar_copia(self):
        ruta = QFileDialog.getSaveFileName(self, APP_NAME, "BateryPeek-copia.json", "JSON (*.json)")[0]
        if not ruta:
            return
        datos = {k: v for k, v in self.pill.cfg.items() if k != "license"}
        with open(ruta, "w", encoding="utf-8") as fh:
            json.dump(datos, fh, ensure_ascii=False, indent=1)
        self.copia_msg.setText(tr("Copia guardada."))

    def _cargar_copia(self):
        ruta = QFileDialog.getOpenFileName(self, APP_NAME, "", "JSON (*.json)")[0]
        if not ruta:
            return
        try:
            with open(ruta, encoding="utf-8-sig") as fh:
                datos = json.load(fh)
            datos.pop("license", None)
            equipos, orden = datos.pop("devices", {}), datos.pop("device_order", [])
            if not isinstance(equipos, dict) or not isinstance(orden, list):
                raise ValueError
        except (OSError, ValueError, AttributeError):
            self.copia_msg.setText(tr("Ese archivo no es una copia válida."))
            return
        self.pill.cfg.update(datos)
        self.prefs.data.clear()
        self.prefs.data.update(equipos)
        self.prefs.order[:] = orden
        save_cfg(self.pill.cfg)
        self.copia_msg.setText(tr("Copia cargada. Cerrá y volvé a abrir BateryPeek."))

    def _probar_aviso(self, boton):
        """Muestra un aviso en pantalla (siempre se ve) y además manda la notificación de Windows, que a veces
        queda silenciada por 'No molestar' / Asistente de concentración."""
        titulo, texto = APP_NAME, tr("Así se ve un aviso de batería baja.")
        Toast.mostrar(titulo, texto)
        try:
            self.alerts.notify(titulo, texto)
        except Exception as e:
            log(f"Aviso de prueba: {e}")
        boton.setText(tr("✓ Aviso enviado"))
        QTimer.singleShot(2200, lambda: boton.setText(tr("Probar aviso")))

    def _sync_update(self):
        u = self.updater
        if not hasattr(self, "foot_upd"):
            return   # el pie se arma después de las páginas
        self.foot_ver.setText(tr("Versión {v}").format(v=VERSION))
        fm = QFontMetrics(self.foot_msg.font())
        self.foot_msg.setText(u.status)
        self.foot_msg.setToolTip(u.status)
        self.foot_upd.setEnabled(not u.busy)
        textos = [tr("Buscando…"), tr("↻ Buscar actualización")]
        if u.info:
            textos.append(tr("⬆ Instalar {v}").format(v="v" + u.info["version"]))
        self.foot_upd.setFixedWidth(max(fm.horizontalAdvance(t) for t in textos) + 48)   # no cambia de ancho
        self.foot_upd.setText(tr("Buscando…") if u.busy else
                              tr("⬆ Instalar {v}").format(v="v" + u.info["version"]) if u.info else
                              tr("↻ Buscar actualización"))

    # ---- Premium
    def _preset(self, nombre):
        import random
        if nombre == "sorpresa":
            opciones = [k for k, _n in PILL_STYLES if self.pill.premium.active or k in GRATIS]
            estilo, medidas = random.choice(opciones), {}
        else:
            estilo, medidas = {"gamer": ("cyber", {"pill_alto": 38, "pill_sep": 20, "pill_margen": 14, "pill_radio": 6}),
                               "minimal": ("invisible", {"pill_alto": 34, "pill_sep": 18, "pill_margen": 8}),
                               "elegante": ("oro", {"pill_alto": 38, "pill_sep": 30, "pill_margen": 18, "pill_radio": 19})}[nombre]
            if estilo not in GRATIS and not self.pill.premium.active:
                self._premium_click()
                return
        for key, v in medidas.items():
            self.medida_sl[key].setValue(v)
        self._set_estilo(estilo)

    def _guardar(self, key, value):
        self.pill.cfg[key] = value
        save_cfg(self.pill.cfg)

    def revisar_recordatorio(self):
        cfg, hoy = self.pill.cfg, time.strftime("%Y-%m-%d")
        if not cfg.get("rec_on") or time.localtime().tm_hour != cfg.get("rec_hora", 23) or cfg.get("rec_dia") == hoy:
            return
        bajos = [f"{d.name} {d.level}%" for d in self.prefs.view(self._items)
                 if d.level is not None and d.level <= 50 and not d.charging]
        if bajos and time.time() >= self.alerts.mudo_hasta:
            self._guardar("rec_dia", hoy)
            self.alerts.notify(tr("Antes de que te vayas"), tr("Conviene cargar: {lista}").format(lista=", ".join(bajos)))

    def _silenciar(self):
        activo = time.time() < self.alerts.mudo_hasta
        self.alerts.mudo_hasta = 0.0 if activo else time.time() + 3600
        self.foot_mudo.setText(tr("Silenciar 1 h") if activo else tr("Silenciado"))
        if not activo:
            QTimer.singleShot(3600_000, lambda: self.foot_mudo.setText(tr("Silenciar 1 h")))

    def _copiar_resumen(self, boton):
        lineas = [f"{d.name}: {level_text(d)}" + (" ⚡" if d.charging else "") for d in self.prefs.view(self._items)]
        QApplication.clipboard().setText("\n".join(lineas))
        boton.setText(tr("Copiado"))
        QTimer.singleShot(1500, lambda: boton.setText(tr("Copiar resumen")))

    def _exportar_csv(self):
        name = self.hist_dev.currentData()
        if not name:
            return
        ruta = QFileDialog.getSaveFileName(self, APP_NAME, "historial.csv", "CSV (*.csv)")[0]
        if not ruta:
            return
        with open(ruta, "w", encoding="utf-8-sig") as fh:
            fh.write("fecha;nivel;cargando\n")
            for q in self.history.series(name, 24 * 365):
                fh.write(f"{time.strftime('%Y-%m-%d %H:%M', time.localtime(q[0]))};{q[1]};{int(bool(q[2]))}\n")

    def _dos_columnas(self):
        for i in range(self.stack.count()):
            pagina = self.stack.widget(i)
            if isinstance(pagina, QScrollArea):
                pagina = pagina.widget()
            lay = pagina.layout()
            if pagina is self._history_page or self._history_page.isAncestorOf(pagina) or lay is None:
                continue
            tarjetas = [(n, lay.itemAt(n).widget()) for n in range(lay.count())]
            tarjetas = [(n, w) for n, w in tarjetas if w is not None and w.objectName() == "card"]
            if len(tarjetas) < 2:
                continue
            donde = tarjetas[0][0]
            fila = QHBoxLayout()
            fila.setSpacing(14)
            columnas, altos = [QVBoxLayout(), QVBoxLayout()], [0, 0]
            for c in columnas:
                c.setSpacing(14)
                fila.addLayout(c, 1)
            for _n, w in tarjetas:
                lay.removeWidget(w)
                k = 0 if altos[0] <= altos[1] else 1   # a la columna más corta
                columnas[k].addWidget(w)
                altos[k] += w.sizeHint().height()
            for c in columnas:
                c.addStretch(1)
            lay.insertLayout(donde, fila)

    def _page_keys(self):
        w, l = self._page_base(tr("Claves"))
        card, cl = self._card(tr("Generar clave Premium"))
        self.k_nombre, self.k_pc = QLineEdit(), QLineEdit()
        self.k_nombre.setPlaceholderText(tr("Nombre del comprador"))
        self.k_pc.setPlaceholderText(tr("Código de PC del comprador") + "  (XXXX-XXXX-XXXX)")
        self.k_dias = QSpinBox()
        self.k_dias.setRange(0, 3650)
        self.k_dias.setPrefix(tr("Días (0 = para siempre)") + ":  ")
        boton = QPushButton(tr("Generar y copiar"))
        boton.setObjectName("primary")
        boton.clicked.connect(lambda _c=False: self._generar())
        self.k_out, self.k_msg = QLineEdit(), QLabel("")
        self.k_out.setReadOnly(True)
        self.k_msg.setWordWrap(True)
        for x in (self.k_nombre, self.k_pc, self.k_dias, boton, self.k_out, self.k_msg):
            cl.addWidget(x)
        l.addWidget(card)
        l.addStretch(1)
        return w

    def _generar(self):
        nombre, pc = self.k_nombre.text().strip(), self.k_pc.text().strip().upper()
        hexa = pc.replace("-", "")
        if not nombre or len(pc) != 14 or len(hexa) != 12 or any(c not in "0123456789ABCDEF" for c in hexa):
            self.k_msg.setText(tr("Completá el nombre y un código de PC válido."))
            return
        seed, registro = self.dueno
        try:
            with open(registro, encoding="utf-8") as fh:
                repetida = pc in fh.read()
        except OSError:
            repetida = False
        clave = licencia.crear_clave(seed, nombre, pc, self.k_dias.value())
        with open(registro, "a", encoding="utf-8") as fh:
            fh.write(f"{time.strftime('%Y-%m-%d')}  {nombre}  {pc}  {clave}\n")
        self.k_out.setText(clave)
        QApplication.clipboard().setText(clave)
        self.k_msg.setText(tr("Clave copiada. Solo funciona en esa PC.") +
                           ("  " + tr("Ojo: ya le habías generado una clave a esa PC.") if repetida else ""))

    def _premium_click(self):
        PremiumDialog(self, self.pill.premium.active).exec()

    def _set_medida(self, key, value):
        self.pill.cfg[key] = int(value)
        save_cfg(self.pill.cfg)
        self.pill.aplicar_medidas()
        self.pill.place()
        self.pill.update()

    def _reset_medidas(self):
        for key, _t, _lo, _hi, base in MEDIDAS:
            self.medida_sl[key].setValue(base)
        for key, *_r in MEDIDAS:
            self.pill.cfg.pop(key, None)
        save_cfg(self.pill.cfg)
        self.pill.aplicar_medidas()
        self.pill.place()
        self.pill.update()

    def _set_estilo(self, key):
        self.pill.cfg["pill_estilo"] = key
        nombre = next(n for k, n in PILL_STYLES if k == key)
        self.estilo_lbl.setText(tr("Estilo actual: {n}").format(n=tr(nombre)))
        save_cfg(self.pill.cfg)
        self.pill.update()
        self._sync_premium()

    def _sync_premium(self):
        """Muestra el estado de la licencia y habilita o bloquea las opciones Premium."""
        pr = self.pill.premium
        on = pr.active
        if on:
            exp = pr.info.get("vence")
            dias = max(0, int((exp - time.time()) // 86400)) if exp else None
            self.chip.setText(tr("Sos Premium") + (f" · {dias} d" if dias is not None else ""))
        else:
            self.chip.setText(tr("Conseguir Premium"))
        if on:
            name, exp = pr.info.get("nombre") or "", pr.info.get("vence")
            txt = tr("Licencia activa") + (f" · {name}" if name else "")
            if exp:
                txt += " · " + tr("vence el {d}").format(d=time.strftime("%d/%m/%Y", time.localtime(exp)))
            self.prem_badge.setText(tr("PREMIUM · ACTIVO"))
            self.prem_desc.setText(txt)
        else:
            self.prem_badge.setText("PREMIUM")
            self.prem_desc.setText(tr("Tu licencia venció. Pegá una clave nueva para seguir usando Premium.")
                                   if pr.reason == "vencida" else
                                   tr("Colores y temas y modo compacto. Pegá tu clave de licencia para activarlo."))
        self.key_row.setVisible(not on)
        self.remove_btn.setVisible(on)
        tip = "" if on else tr("Requiere Premium")
        for key, b in getattr(self, "estilo_btns", {}).items():
            b.setEnabled(on or key in GRATIS)
            b.setChecked(key == self.pill.estilo())
            b.setToolTip("" if b.isEnabled() else tip)
        for w in (self.chk_compact, self.custom_btn):
            w.setEnabled(on)
            w.setToolTip(tip)
        cur = CYAN.name().lower()
        for b, h in self.swatches:
            c = QColor(h)
            border = "#e8f7fb" if on and h.lower() == cur else "transparent"
            b.setEnabled(on)
            b.setStyleSheet(f"background: rgba({c.red()},{c.green()},{c.blue()},{255 if on else 90}); "
                            f"border: 2px solid {border}; border-radius: 15px; padding: 0;")

    def _apply_accent(self, hexc):
        apply_theme(hexc)
        self.setStyleSheet(build_qss())
        self.head_icon.setPixmap(header_icon(42))
        for w in self.findChildren(QWidget):
            w.update()
        self.pill.update()

    def _set_accent(self, hexc):
        if not self.pill.premium.active:
            return
        self.pill.cfg["accent"] = QColor(hexc).name()
        save_cfg(self.pill.cfg)
        self._apply_accent(hexc)
        self._sync_premium()

    def _pick_accent(self):
        if not self.pill.premium.active:
            return
        c = QColorDialog.getColor(CYAN, self, tr("Color de la pastilla"))
        if c.isValid():
            self._set_accent(c.name())

    def _on_activate(self):
        ok, res = self.pill.premium.activate(self.key_edit.text())
        if ok:
            self.key_edit.clear()
            self.key_msg.setText(tr("¡Premium activado! Gracias."))
            self._apply_accent(self.pill.cfg.get("accent"))
            self.pill.place()
            self.pill.update()
        else:
            self.key_msg.setText({
                "sin_config": tr("Esta versión todavía no tiene licencias configuradas."),
                "formato": tr("La clave no es válida. Copiala completa, tal cual te la mandaron."),
                "firma": tr("La clave no es válida."),
                "otra_pc": tr("Esa clave es para otra PC."),
                "vencida": tr("La clave venció."),
            }.get(res, tr("La clave no es válida.")))
        self._sync_premium()

    def _on_remove_license(self):
        self.pill.premium.remove()
        self.key_msg.setText("")
        self._apply_accent(None)   # vuelve el color clásico; compacto y juegos quedan sin efecto
        self.pill.place()
        self.pill.update()
        self._sync_premium()

    def _page_advanced(self):
        w, l = self._page_base(tr("Ayuda"), True)

        card, cl = self._card(tr("Cómo se usa"))
        for t in ("Clic en la pastilla: abre el panel rápido con todos los dispositivos.",
                  "Arrastrala para moverla a lo largo de la barra de tareas.",
                  "Ctrl + rueda del mouse sobre la pastilla cambia el tamaño.",
                  "Clic derecho en la pastilla o en la bandeja: menú rápido.",
                  "Un dispositivo atenuado está apagado o dormido: se muestra su último valor."):
            x = QLabel("•  " + tr(t))
            x.setWordWrap(True)
            cl.addWidget(x)
        l.addWidget(card)

        card, cl = self._card(tr("¿Algo no funciona?"))
        d = QLabel(tr("Contanos qué pasa y qué dispositivo es. Se abre la página de reportes."))
        d.setWordWrap(True)
        d.setObjectName("dim")
        cl.addWidget(d)
        rep_b = QPushButton(tr("Reportar un problema"))
        rep_b.setObjectName("primary")
        rep_b.clicked.connect(lambda _c=False: webbrowser.open(
            f"https://github.com/{actualizador.REPO}/issues/new?title=Problema+en+BateryPeek"))
        cl.addWidget(rep_b, 0, Qt.AlignmentFlag.AlignLeft)
        l.addWidget(card)

        card, cl = self._card(tr("Perfiles de dispositivos 2,4 GHz"))
        d = QLabel(tr("Cada dispositivo 2,4 GHz se define con un archivo en la carpeta de perfiles."))
        d.setWordWrap(True)
        d.setObjectName("dim")
        cl.addWidget(d)
        self.profiles_lbl = QLabel()
        self.profiles_lbl.setWordWrap(True)
        cl.addWidget(self.profiles_lbl)
        self.profiles_lbl.hide()
        row = QVBoxLayout()
        row.setSpacing(8)
        b1 = QPushButton(tr("Abrir carpeta de perfiles"))
        b1.clicked.connect(lambda: self.open_profiles())
        b2 = QPushButton(tr("Recargar perfiles"))
        b2.clicked.connect(self._reload)
        b0 = QPushButton(tr("Agregar dispositivo…"))
        b0.setObjectName("primary")
        b0.clicked.connect(self._add_device)
        for b in (b0, b1, b2):
            row.addWidget(b, 0, Qt.AlignmentFlag.AlignLeft)
        cl.addLayout(row)
        l.addWidget(card)

        card, cl = self._card(tr("Diagnóstico"))
        d = QLabel(tr("Si un dispositivo no aparece o muestra un valor raro, copiá estos datos "
                   "y mandáselos a quien te ayuda a agregarlo."))
        d.setWordWrap(True)
        d.setObjectName("dim")
        cl.addWidget(d)
        row = QVBoxLayout()
        row.setSpacing(8)
        b3 = QPushButton(tr("Copiar lista de dispositivos USB"))
        b3.clicked.connect(self._copy_devices)
        b4 = QPushButton(tr("Abrir registro de errores"))
        b4.clicked.connect(self._open_log)
        b5 = QPushButton(tr("Copiar datos de la barra de tareas"))
        b5.clicked.connect(self._copy_taskbar)
        for b in (b3, b4, b5):
            row.addWidget(b, 0, Qt.AlignmentFlag.AlignLeft)
        cl.addLayout(row)
        self.diag_lbl = QLabel("")
        self.diag_lbl.setObjectName("dim")
        cl.addWidget(self.diag_lbl)
        l.addWidget(card)
        l.addStretch(1)
        return w

    # ---- acciones
    @staticmethod
    def _set_checked(chk, v):
        chk.blockSignals(True)
        chk.setChecked(v)
        chk.blockSignals(False)

    def _on_lang(self, _i):
        self.pill.cfg["lang"] = self.lang_combo.currentData()
        save_cfg(self.pill.cfg)
        # se muestra en los dos idiomas: la persona recién lo ve en el nuevo cuando reabre la app
        self.lang_note.setText("Se aplica al volver a abrir la app (Salir desde el ícono de la bandeja).  ·  "
                               "Applies the next time you open the app (Quit from the tray icon).")

    def _on_low(self, v):
        self.alerts.set("alert_low", v)
        self.sp_crit.setMaximum(max(1, v - 1))

    def _on_crit(self, v):
        self.alerts.set("alert_crit", v)
        self.sp_low.setMinimum(v + 1)

    def _on_slider(self, v):
        self.zoom_lbl.setText(f"{v}%")
        self.pill.set_zoom(v / 100)

    def sync_zoom(self, z):
        v = round(z * 100)
        self.zoom.blockSignals(True)
        self.zoom.setValue(v)
        self.zoom.blockSignals(False)
        self.zoom_lbl.setText(f"{v}%")

    def _update_profiles_label(self):
        names = ", ".join(p["nombre"] for p in get_profiles().values())
        self.profiles_lbl.setText(tr("Perfiles cargados: {names}").format(names=names or tr("ninguno")))

    def _add_device(self):
        AddDeviceDialog(self, self._reload).exec()

    def _refrescar_todo(self):
        """Botón ↻ de la cabecera: vuelve a leer los perfiles y los dispositivos, y avisa que lo hizo."""
        self.btn_refrescar.girar()
        try:
            self._reload()
        except Exception as e:
            log(f"Actualizar: {e}")

    def _reload(self):
        reload_profiles()
        self._update_profiles_label()
        self.refresh()

    def _copy_devices(self):
        text = hid_report_text()
        QApplication.clipboard().setText(text)
        self.diag_lbl.setText(tr("Copiado al portapapeles ({n} líneas). Pegalo donde lo necesites.").format(n=len(text.splitlines())))

    def _open_log(self):
        f = CFG_PATH.parent / "errores.log"
        if not f.exists():
            self.diag_lbl.setText(tr("No hay errores registrados."))
            return
        try:
            if sys.platform == "win32":
                os.startfile(str(f))
        except Exception as e:
            self.diag_lbl.setText(tr("No se pudo abrir: {e}").format(e=e))

    # ---- datos
    def _update_head(self):
        n = sum(1 for d in self.prefs.view(self._items) if d.estado != "apagado")
        texto = tr("1 dispositivo conectado") if n == 1 else tr("{n} dispositivos conectados").format(n=n)
        vivos = [d for d in self.prefs.view(self._items) if d.estado == "ok" and d.level is not None and not d.charging]
        if len(vivos) > 1:
            bajo = min(vivos, key=lambda d: d.level)
            texto += tr("  ·  más bajo: {n} {p}%").format(n=bajo.name, p=bajo.level)
        self.subtitle.setText(texto)

    def set_items(self, items):
        self._items = list(items)
        self._update_head()
        if self.isVisible():
            self.cards.set_items(self.prefs.view(self._items))
            self.updated.setText(tr("Actualizado {t}  ·  cada {n} s").format(t=time.strftime("%H:%M:%S"), n=REFRESH_MS // 1000))
            if self.stack.currentWidget() is self._history_page:
                self._refresh_history()
            elif self.stack.currentWidget() is self._custom_page:
                self._sync_custom()

    def showEvent(self, e):
        super().showEvent(e)
        QTimer.singleShot(0, lambda: self._mover_linea(False))
        if self._animar():   # la ventana se abre con un fundido
            self.setWindowOpacity(0.0)
            self._open_anim = QPropertyAnimation(self, b"windowOpacity", self)
            self._open_anim.setDuration(200)
            self._open_anim.setEasingCurve(QEasingCurve.Type.OutCubic)
            self._open_anim.setStartValue(0.0)
            self._open_anim.setEndValue(1.0)
            self._open_anim.start()
        self._update_head()
        self.cards.set_items(self.prefs.view(self._items))
        self._update_profiles_label()
        self._refresh_history()
        self._sync_custom()
        dark_titlebar(self)


class Bus(QObject):
    updated = pyqtSignal(list)


def tray_icon():
    pm = QPixmap(32, 32)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setBrush(CYAN)
    p.setPen(Qt.PenStyle.NoPen)
    p.drawRoundedRect(QRectF(3, 9, 24, 14), 4, 4)
    p.drawRect(QRectF(27, 13, 3, 6))
    p.end()
    return QIcon(pm)


def main():
    demo = "--demo" in sys.argv
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setQuitOnLastWindowClosed(False)

    history = HistoryStore(HISTORY_PATH, persist=not demo)
    app.aboutToQuit.connect(lambda: history.save(force=True))
    pill = Pill()
    pill.history = history
    bus = Bus()
    panel = Panel()
    prefs = DevicePrefs(pill.cfg)
    updater = UpdateManager(pill.cfg)

    def show_items(raw):
        shown = prefs.view(raw)  # sin ocultos, con apodos y en el orden elegido
        pill.set_items(shown)
        panel.set_items(shown)

    bus.updated.connect(show_items)
    pill.clicked.connect(lambda: open_app())

    busy = {"on": False}

    def refresh():
        if busy["on"]:  # con 1 s de intervalo, una lectura lenta no debe apilarse con la siguiente
            return
        busy["on"] = True

        def work():
            try:
                res = collect(demo)
            except Exception:
                res = None
            busy["on"] = False
            if res is not None:
                bus.updated.emit(res)

        threading.Thread(target=work, daemon=True).start()

    pill.refresh_requested.connect(refresh)

    def open_app():
        panel.hide()
        win.show()
        win.raise_()
        win.activateWindow()

    panel.open_app.connect(open_app)

    menu = QMenu()
    menu.setStyleSheet(build_qss())
    act_app = menu.addAction(tr("Abrir app"), open_app)
    f = act_app.font()
    f.setBold(True)
    act_app.setFont(f)
    act_upd = menu.addAction("", lambda: updater.install())
    act_upd.setVisible(False)

    def sync_upd_action():
        info = updater.info
        act_upd.setVisible(info is not None)
        if info:
            act_upd.setText(tr("⬆ Instalar actualización {v}").format(v="v" + info["version"]))
            act_upd.setEnabled(not updater.busy)

    updater.changed.connect(sync_upd_action)
    menu.addAction(tr("Abrir panel rápido"), lambda: panel.show_near(pill))
    menu.addAction(tr("Actualizar ahora"), refresh)

    def open_profiles_folder():
        d = CFG_PATH.parent / "perfiles"
        try:
            d.mkdir(parents=True, exist_ok=True)
            if sys.platform == "win32":
                os.startfile(str(d))
        except Exception:
            pass

    menu.addAction(tr("Abrir carpeta de perfiles"), open_profiles_folder)
    menu.addAction(tr("Recargar perfiles"), lambda: (reload_profiles(), refresh()))

    def reportar_dispositivo():
        QApplication.clipboard().setText(diagnostico.informe(VERSION, CFG_PATH.parent))
        webbrowser.open(f"https://github.com/{actualizador.REPO}/issues/new?title=Dispositivo+que+no+aparece")
        tray.showMessage(APP_NAME, tr("Se copió el informe. Pegalo con Ctrl+V en la página que se abrió, escribí el modelo y envialo."))

    menu.addAction(tr("Mi dispositivo no aparece"), reportar_dispositivo)

    # --- submenú Tamaño
    size_menu = menu.addMenu(tr("Tamaño"))
    group = QActionGroup(size_menu)
    group.setExclusive(True)
    zoom_actions = []
    for z, label in ZOOM_LEVELS:
        act = size_menu.addAction(label)
        act.setCheckable(True)
        act.triggered.connect(lambda _checked, zz=z: pill.set_zoom(zz))
        group.addAction(act)
        zoom_actions.append((z, act))

    def mark_zoom(current):
        best = min(zoom_actions, key=lambda t: abs(t[0] - current))
        best[1].setChecked(True)

    mark_zoom(pill.zoom)

    labels = menu.addAction(tr("Mostrar nombres (Mouse, Teclado...)"))
    labels.setCheckable(True)
    labels.setChecked(pill.show_labels)
    labels.toggled.connect(pill.set_labels)

    menu.addAction(tr("Volver a la posición inicial"), pill.reset_position)
    auto = menu.addAction(tr("Iniciar con Windows"))
    auto.setCheckable(True)
    auto.setChecked(autostart_enabled())
    auto.toggled.connect(set_autostart)
    menu.addSeparator()
    menu.addAction(tr("Salir"), app.quit)
    pill.menu = menu

    alerts = AlertManager(
        pill.cfg, lambda t, m: tray.showMessage(t, m, QSystemTrayIcon.MessageIcon.Warning, 8000), prefs)
    win = AppWindow(pill, refresh, open_profiles_folder, labels, auto, alerts, history, prefs, updater)
    app.installEventFilter(Rueda(win))
    recordar = QTimer(app)
    recordar.timeout.connect(win.revisar_recordatorio)
    recordar.start(30_000)
    if sys.platform == "win32":
        import ctypes
        antes = [False]

        def mirar_atajo():
            if not pill.cfg.get("atajo"):
                return
            ahora = all(ctypes.windll.user32.GetAsyncKeyState(k) & 0x8000 for k in (0x11, 0x12, 0x42))
            if ahora and not antes[0]:
                open_app()
            antes[0] = ahora
        teclas = QTimer(app)
        teclas.timeout.connect(mirar_atajo)
        teclas.start(60)
    for tecla, i in (("Esc", -1), ("Ctrl+1", 0), ("Ctrl+2", 1), ("Ctrl+3", 2)):
        QShortcut(QKeySequence(tecla), win,
                  lambda i=i: win.hide() if i < 0 else (win.tab_buttons[i].click() if i < len(win.tab_buttons) else None))
    bus.updated.connect(history.record)
    bus.updated.connect(alerts.check)

    def animar_carga():
        if pill.estilo() in ("neon", "aurora", "franja", "galaxia", "arcoiris", "fuego", "hielo", "sakura", "matrix", "oro", "dual", "lava", "rayo", "cometa", "terminal", "pulso", "bruma", "liquido") or any(d.charging for d in pill.items):
            pill.update()
            if panel.isVisible():
                panel.update()
    anim = QTimer(app)
    anim.timeout.connect(animar_carga)
    anim.start(33)
    pill.on_zoom_changed = lambda z: (mark_zoom(z), win.sync_zoom(z))
    bus.updated.connect(win.set_items)

    tray = QSystemTrayIcon(tray_icon(), app)
    tray.setToolTip(tr("Batería de dispositivos"))
    # menú corto: lo que se oculta acá ya está en la ventana (Ajustes y Ayuda)
    esenciales = {tr("Abrir app"), tr("Mi dispositivo no aparece"), tr("Salir")}
    for a in menu.actions():
        if a is not act_upd and not a.isSeparator() and a.text() not in esenciales:
            a.setVisible(False)
    tray.setContextMenu(menu)
    def on_tray(reason):
        if reason == QSystemTrayIcon.ActivationReason.Trigger:
            panel.toggle_near(pill)
        elif reason == QSystemTrayIcon.ActivationReason.DoubleClick:
            open_app()

    tray.activated.connect(on_tray)
    tray.show()

    updater.found.connect(lambda info: tray.showMessage(
        APP_NAME,
        tr("Hay una versión nueva ({v}). Instalala desde el menú de la bandeja o desde Ajustes.").format(v="v" + info["version"]),
        QSystemTrayIcon.MessageIcon.Information, 10000))
    prev = pill.cfg.get("last_version")
    if prev and prev != VERSION:   # la app se acaba de actualizar
        tray.showMessage(APP_NAME, tr("BateryPeek se actualizó a la versión {v}.").format(v=VERSION),
                         QSystemTrayIcon.MessageIcon.Information, 6000)
    if prev != VERSION:
        pill.cfg["last_version"] = VERSION
        save_cfg(pill.cfg)

    timer = QTimer()
    timer.timeout.connect(refresh)
    timer.start(REFRESH_MS)

    keepalive = QTimer()
    keepalive.timeout.connect(pill.keep_on_top)
    keepalive.start(1500)

    sigue = QTimer()   # sigue a la barra de tareas (se mueve, se oculta, cambia de tamaño)
    sigue.timeout.connect(pill.follow)
    sigue.start(150)

    if not demo:   # busca al iniciar y después cada 6 horas (si no lo apagaste en Ajustes)
        QTimer.singleShot(15_000, lambda: updater.auto and updater.check())
        perfiles_online.iniciar(actualizador.REPO, CFG_PATH.parent / "perfiles_en_linea", validate_profile, log,
                                reload_profiles, lambda: updater.auto)
        upd_timer = QTimer()
        upd_timer.timeout.connect(lambda: updater.auto and updater.due() and updater.check())
        upd_timer.start(30 * 60 * 1000)

    pill.set_items([])
    refresh()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
