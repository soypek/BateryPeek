"""Informe para pedir soporte de un dispositivo: solo datos del hardware, sin números de serie."""
import platform
from pathlib import Path


def informe(version, carpeta, nombre="", tipo="", elegido=""):
    lineas = ["### Mi dispositivo no aparece", "",
              "**Marca y modelo:** " + (nombre or "(completar)"), ""]
    if tipo:
        lineas += [f"**Tipo:** {tipo}", ""]
    if elegido:
        lineas += [f"**Elegido en la lista:** {elegido}", ""]
    lineas += [
              f"BateryPeek {version} · Windows {platform.version()}", "", "```"]
    try:
        import hid
        filas = sorted({(d["vendor_id"], d["product_id"], d["interface_number"], d["usage_page"], d["usage"],
                         d.get("manufacturer_string") or "", d.get("product_string") or "")
                        for d in hid.enumerate()})
        for vid, pid, itf, pagina, uso, marca, nombre in filas:
            lineas.append(f"{vid:04X}:{pid:04X} if={itf} page={pagina:04X} usage={uso:04X}  {marca} {nombre}".rstrip())
    except Exception as e:
        lineas.append(f"No se pudo listar: {e}")
    lineas.append("```")
    try:
        errores = (Path(carpeta) / "errores.log").read_text(encoding="utf-8", errors="replace").splitlines()[-15:]
    except OSError:
        errores = []
    if errores:
        casa = str(Path.home())     # la ruta personal lleva el nombre de usuario
        lineas += ["", "Últimos errores:", "```", *(x.replace(casa, "~") for x in errores), "```"]
    return "\n".join(lineas)
