"""Imprime la VERSION de baterypeek.py (la usan construir_instalador.bat y el workflow de GitHub)."""
import re
from pathlib import Path

src = (Path(__file__).resolve().parent.parent / "baterypeek.py").read_text(encoding="utf-8")
m = re.search(r'^VERSION = "([^"]+)"', src, re.M)
print(m.group(1) if m else "0.0.0")
