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


## Estado
Los perfiles incluidos se armaron con protocolos publicados por otros proyectos y se probaron en un solo equipo.
