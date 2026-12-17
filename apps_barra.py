"""Dónde terminan los íconos de las aplicaciones en la barra de tareas, para no taparlos.

En Windows 11 esos íconos no son ventanas: hay que preguntarle a la accesibilidad de Windows
(UI Automation). Lo hace un PowerShell oculto que se queda corriendo mientras la app está abierta.

Para revisar qué detecta:  python apps_barra.py
"""
import os
import subprocess
import sys
import threading

_botones = []          # [(izq, arriba, der, abajo)] en píxeles físicos
_iniciado = False

SCRIPT = r"""
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName UIAutomationClient, UIAutomationTypes
Add-Type -Namespace BP -Name U -MemberDefinition @'
[DllImport("user32.dll")] public static extern bool SetProcessDPIAware();
[DllImport("user32.dll", CharSet=CharSet.Unicode)] public static extern System.IntPtr FindWindow(string c, string w);
'@
[void][BP.U]::SetProcessDPIAware()
$A = [System.Windows.Automation.AutomationElement]
$cond = New-Object System.Windows.Automation.PropertyCondition($A::ControlTypeProperty, [System.Windows.Automation.ControlType]::Button)
while (Get-Process -Id PADRE -ErrorAction SilentlyContinue) {
  try {
    $h = [BP.U]::FindWindow('Shell_TrayWnd', [NullString]::Value)
    $out = foreach ($b in $A::FromHandle($h).FindAll('Descendants', $cond)) {
      $r = $b.Current.BoundingRectangle
      if (-not $r.IsEmpty) { '{0},{1},{2},{3}' -f [int]$r.Left, [int]$r.Top, [int]$r.Right, [int]$r.Bottom }
    }
    [Console]::WriteLine($out -join ';')
  } catch { [Console]::WriteLine('') }
  Start-Sleep -Milliseconds 1500
}
"""


def interpretar(linea):
    out = []
    for parte in linea.strip().split(";"):
        try:
            l, t, r, b = (int(v) for v in parte.split(","))
        except ValueError:
            continue
        out.append((l, t, r, b))
    return out


def fin_de_apps(botones, inicio, limite, vertical):
    """Borde final del último botón que está antes de la bandeja, o None."""
    a, b = (1, 3) if vertical else (0, 2)
    maximo = (limite - inicio) / 3      # algo más grande que esto no es un botón
    fines = [r[b] for r in botones if inicio <= r[a] < limite and 0 < r[b] - r[a] < maximo]
    return min(max(fines), limite) if fines else None


def inicio_de_apps(botones, inicio, limite, vertical):
    """Borde donde empieza el primer botón (antes de la bandeja), o None."""
    a, b = (1, 3) if vertical else (0, 2)
    maximo = (limite - inicio) / 3
    ini = [r[a] for r in botones if inicio <= r[a] < limite and 0 < r[b] - r[a] < maximo]
    return max(min(ini), inicio) if ini else None


def botones():
    return _botones


def _lanzar():
    script = SCRIPT.replace("PADRE", str(os.getpid()))
    return subprocess.Popen(["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
                            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL,
                            text=True, errors="replace",
                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))


def iniciar():
    global _iniciado
    if _iniciado or sys.platform != "win32":
        return
    _iniciado = True

    def leer():
        global _botones
        try:
            for linea in _lanzar().stdout:
                nuevos = interpretar(linea)
                if nuevos:          # una lectura fallida no borra la anterior
                    _botones = nuevos
        except OSError:
            pass

    threading.Thread(target=leer, daemon=True).start()


if __name__ == "__main__":
    for linea in _lanzar().stdout:
        print(interpretar(linea) or "No se detectó ningún botón")
        break
