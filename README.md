# BateryPeek

Una pastilla sobre la barra de tareas de Windows que muestra la batería de tus periféricos
(Bluetooth y dongles 2,4 GHz): mouse, teclado, auriculares.

## Instalación
En la sección **Releases** bajá `BateryPeek-Setup.exe`: instala para tu usuario (sin permisos de administrador),
crea el acceso directo en el menú Inicio (y en el escritorio si querés), puede iniciar con Windows
y se desinstala desde "Aplicaciones" de Windows.

## Uso
1. Instalá o abrí BateryPeek. La pastilla aparece sobre la barra de tareas.
2. Clic en la pastilla: panel rápido. Clic derecho: menú.

Windows puede mostrar "Windows protegió tu PC" porque el programa todavía no está firmado:
"Más información" > "Ejecutar de todas formas".

## Actualizaciones
BateryPeek busca versiones nuevas en las Releases de este repositorio al iniciar y cada 6 horas.
Si hay una, avisa con una notificación y aparece "Instalar actualización" en el menú de la bandeja y en
Ajustes > Actualizaciones. Con un clic baja `BateryPeek-Setup.exe`, comprueba que no esté dañado, lo instala
en silencio y la app se vuelve a abrir sola. Se puede apagar en Ajustes ("Buscar actualizaciones automáticamente").
Si corrés el programa desde el código, el botón abre la página de la versión en vez de instalarla.

## Dispositivos compatibles
- Bluetooth: los dispositivos que Windows reporta con batería.
- 2,4 GHz: cada dispositivo necesita un perfil en `perfiles/` (un archivo `.json` por dispositivo).
  Incluidos por ahora: ATK A9 Plus, AULA F75, MCHOSE V9 Pro 2.

**Si tu dispositivo 2,4 GHz no aparece, es porque todavía no tiene perfil.** Cada marca habla con su dongle
de forma distinta, así que no se puede adivinar. Mirá `perfiles/LEEME.txt` para armar uno y
mandalo con un pull request o un issue.

## Armarlo desde el código
Ejecutá `construir_exe.bat` (instala Python y dependencias si hace falta) y, para el instalador,
`construir_instalador.bat` (usa Inno Setup). Cada versión sale con `VERSION` de `baterypeek.py`.
Para sacar una versión nueva: subí `VERSION`, hacé commit y creá la etiqueta `v` + esa versión (por ejemplo `v1.5.1`);
el workflow arma y publica todo solo, y las instalaciones existentes se actualizan solas desde esa release. O manualmente:

    pip install PyQt6 hidapi pyinstaller
    python baterypeek.py

## Premium
Con una clave de licencia se activan: colores y temas de la pastilla y del panel, modo compacto
(solo íconos y porcentaje) y ocultar la pastilla cuando hay un juego a pantalla completa.
Se activa en Ajustes > Premium. Renombrar, ordenar u ocultar dispositivos y los umbrales de alerta
por dispositivo (pestaña Personalizar) son gratis.

### Para quien mantiene el proyecto: crear licencias
1. Una sola vez: `pip install cryptography` y `python herramientas/crear_claves.py`.
   Guarda tu clave privada en `herramientas/clave_privada.txt` (no se sube a GitHub; hacé una copia segura)
   y pone la clave pública en `licencia.py`. Después hay que volver a armar el `.exe`.
2. Por cada cliente: `python herramientas/generar_licencia.py "Nombre" [--dias 365]` y le mandás la clave.

La comprobación es sin internet: sirve para el uso normal, pero una clave se puede compartir.

## Estado
Los perfiles incluidos se armaron con protocolos publicados por otros proyectos y se probaron en un solo equipo.
