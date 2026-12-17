"""Baja los perfiles nuevos o corregidos desde la carpeta "perfiles" del repositorio.

Se guardan aparte de los del usuario, que siguen teniendo prioridad.
"""
import json
import re
import threading
import time
import urllib.request

CADA_S = 6 * 3600
MAX_BYTES = 50_000
NOMBRE = re.compile(r"[\w\-]+\.json")


def _bajar(url, abrir):
    req = urllib.request.Request(url, headers={"User-Agent": "BateryPeek"})
    with abrir(req, timeout=10) as r:
        datos = r.read(MAX_BYTES + 1)
    if len(datos) > MAX_BYTES:
        raise ValueError("archivo demasiado grande")
    return datos


def sincronizar(repo, destino, validar, log, abrir=urllib.request.urlopen):
    """Deja en 'destino' los perfiles del repo. Devuelve True si algo cambió."""
    lista = json.loads(_bajar(f"https://api.github.com/repos/{repo}/contents/perfiles", abrir))
    destino.mkdir(parents=True, exist_ok=True)
    cambio, publicados = False, set()
    base = f"https://raw.githubusercontent.com/{repo}/"
    for item in lista:
        nombre, url = item.get("name", ""), item.get("download_url") or ""
        if not NOMBRE.fullmatch(nombre) or not url.startswith(base):
            continue
        publicados.add(nombre)
        try:
            datos = _bajar(url, abrir)
            perfil = json.loads(datos.decode("utf-8"))
            if perfil.get("activo", True) is not False:
                validar(perfil)      # un perfil mal armado no reemplaza al anterior
            archivo = destino / nombre
            if not archivo.exists() or archivo.read_bytes() != datos:
                archivo.write_bytes(datos)
                cambio = True
        except Exception as e:
            log(f"perfil en línea {nombre}: {e}")
    for archivo in destino.glob("*.json"):     # los que se borraron del repo
        if publicados and archivo.name not in publicados:
            archivo.unlink()
            cambio = True
    return cambio


def iniciar(repo, destino, validar, log, al_cambiar, activado):
    def trabajo():
        while True:
            espera = 60
            if activado():
                try:
                    if sincronizar(repo, destino, validar, log):
                        al_cambiar()
                    espera = CADA_S
                except Exception as e:
                    log(f"perfiles en línea: {e}")
                    espera = 1800
            time.sleep(espera)

    threading.Thread(target=trabajo, daemon=True).start()
