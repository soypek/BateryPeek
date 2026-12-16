"""
Actualización de BateryPeek desde GitHub Releases (sin dependencias de Qt).

- check(): pregunta cuál es la última release y dice si es más nueva que la instalada.
- download(): baja BateryPeek-Setup.exe a la carpeta temporal y lo verifica (tamaño y SHA-256 si GitHub lo informa).
- launch_installer(): lo ejecuta en modo silencioso; el instalador cierra la app, reemplaza el archivo y la vuelve a abrir.
"""
import hashlib
import json
import re
import subprocess
import tempfile
import urllib.error
import urllib.request
from pathlib import Path

REPO = "pedro4cuises-sudo/BateryPeek"
ASSET = "BateryPeek-Setup.exe"
USER_AGENT = "BateryPeek-updater"
MAX_NOTES = 600


class UpdateError(Exception):
    """Algo falló al buscar o bajar la actualización (el mensaje se puede mostrar tal cual)."""


def parse_version(text):
    """'v1.4.10' -> (1, 4, 10, 0). Sirve para comparar versiones (1.10 > 1.9)."""
    nums = [int(n) for n in re.findall(r"\d+", str(text))[:4]]
    return tuple(nums + [0] * (4 - len(nums)))


def _prefix(repo):
    return f"https://github.com/{repo}/releases/download/"


def check(current, repo=REPO, asset=ASSET, timeout=10, _open=urllib.request.urlopen):
    """Devuelve un dict con la release nueva, o None si ya tenés la última (o todavía no hay releases).

    dict: version, url (puede ser None si la release no trae el instalador), size, sha256, notes, page.
    Lanza UpdateError si no se pudo consultar."""
    req = urllib.request.Request(
        f"https://api.github.com/repos/{repo}/releases/latest",
        headers={"User-Agent": USER_AGENT, "Accept": "application/vnd.github+json"})
    try:
        with _open(req, timeout=timeout) as r:
            data = json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        if e.code == 404:   # el repo todavía no publicó ninguna release
            return None
        if e.code in (403, 429):
            raise UpdateError("GitHub limitó las consultas; probá de nuevo más tarde.")
        raise UpdateError(f"GitHub respondió {e.code}.")
    except Exception as e:
        raise UpdateError(str(getattr(e, "reason", e)) or "sin conexión")

    tag = str(data.get("tag_name", ""))
    if not tag or parse_version(tag) <= parse_version(current):
        return None
    found = None
    for a in data.get("assets", []):
        if a.get("name") == asset:
            found = a
            break
    url = found.get("browser_download_url") if found else None
    if url and not url.startswith(_prefix(repo)):   # solo se baja desde las releases de este repo
        url = None
    digest = (found or {}).get("digest") or ""
    return {
        "version": tag.lstrip("vV"),
        "url": url,
        "size": (found or {}).get("size"),
        "sha256": digest.split(":", 1)[1].lower() if digest.startswith("sha256:") else None,
        "notes": str(data.get("body") or "")[:MAX_NOTES],
        "page": data.get("html_url") or f"https://github.com/{repo}/releases/latest",
    }


def download(info, repo=REPO, asset=ASSET, timeout=30, dest_dir=None, _open=urllib.request.urlopen):
    """Baja el instalador y devuelve su ruta. Lanza UpdateError si falla o no pasa la verificación."""
    url = info.get("url")
    if not url or not url.startswith(_prefix(repo)):
        raise UpdateError("Esta versión no trae el instalador.")
    folder = Path(dest_dir) if dest_dir else Path(tempfile.gettempdir()) / "BateryPeek-Update"
    try:
        folder.mkdir(parents=True, exist_ok=True)
        dest = folder / asset
        part = folder / (asset + ".part")
        h = hashlib.sha256()
        size = 0
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        with _open(req, timeout=timeout) as r, part.open("wb") as f:
            while True:
                chunk = r.read(1 << 16)
                if not chunk:
                    break
                f.write(chunk)
                h.update(chunk)
                size += len(chunk)
    except UpdateError:
        raise
    except Exception as e:
        raise UpdateError(f"No se pudo bajar: {getattr(e, 'reason', e)}")

    expected = info.get("size")
    if expected and size != expected:
        part.unlink(missing_ok=True)
        raise UpdateError("La descarga quedó incompleta.")
    if info.get("sha256") and h.hexdigest() != info["sha256"]:
        part.unlink(missing_ok=True)
        raise UpdateError("La descarga no coincide con la que publicó GitHub; no se instaló.")
    with part.open("rb") as f:
        if f.read(2) != b"MZ":   # no es un ejecutable de Windows
            part.unlink(missing_ok=True)
            raise UpdateError("El archivo bajado no es un instalador válido.")
    dest.unlink(missing_ok=True)
    part.replace(dest)
    return str(dest)


def launch_installer(path):
    """Ejecuta el instalador en modo silencioso, desligado de esta app (que se cierra enseguida)."""
    flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    subprocess.Popen([str(path), "/SILENT", "/SUPPRESSMSGBOXES", "/NORESTART"],
                     creationflags=flags, close_fds=True)
