"""Muestra lo que contesta cada dongle con perfil (para encontrar el byte de carga).
Uso, con BateryPeek cerrada:  python herramientas/ver_respuesta.py"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import hid
import baterypeek as b

todos = hid.enumerate()
for p in b.get_profiles().values():
    vid = b._int(p["vid"])
    marca = [d for d in todos if d["vendor_id"] == vid]
    if not marca:
        continue
    print(f"\n== {p['nombre']}  (conectados de esta marca: {sorted({hex(d['product_id']) for d in marca})})")
    for d in marca:
        if d["product_id"] not in b.profile_pids(p) or d["interface_number"] != int(p.get("interfaz", d["interface_number"])):
            continue
        if p.get("usage_pages") and d["usage_page"] not in {b._int(x) for x in p["usage_pages"]}:
            continue
        dev = hid.device()
        try:
            dev.open_path(d["path"])
            req = b.build_request(p)
            if p["pedido"].get("tipo") == "feature":
                dev.send_feature_report(req)
                resp = dev.get_feature_report(b._int(p["pedido"].get("report_id", 0)), int(p.get("report_size", 64)))
            else:
                dev.write(req)
                resp = dev.read(int(p.get("report_size", 64)), 1500)
            print("  respuesta:", bytes(resp[:24]).hex(" ") if resp else "nada")
        except Exception as e:
            print("  error:", e)
        finally:
            dev.close()
