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

### La pastilla y la barra de tareas
- Se queda siempre **dentro** de la barra, pegada a la bandeja del sistema, y no se puede arrastrar fuera de ella.
- **Se ajusta sola** al espacio libre: si no entra, primero quita los nombres, después pasa a modo compacto, después
  se achica y, como último recurso, muestra los primeros dispositivos y un `+N` (el panel muestra todos).
- Funciona con la barra **abajo, arriba, a la izquierda o a la derecha** (en los costados se dibuja en columna).
- Si tenés la barra con **ocultar automáticamente**, la pastilla se esconde con ella y reaparece cuando la barra se muestra.
- Solo acompaña a la barra principal (la del monitor principal).
- Es **rectangular** y tiene una **luz** (resplandor y línea brillante del lado del borde de la pantalla) que se adapta sola al tamaño de la pastilla y al tema claro u oscuro de la barra de Windows.
- Se puede **arrastrar** por toda la barra, incluso por arriba de las apps, pero no se queda encima de ellas: al soltarla pasa al hueco libre más cercano (junto a la bandeja o, si hay lugar, a la izquierda de las apps). Nunca tapa la bandeja y, si el espacio se achica, la pastilla también.

Windows puede mostrar "Windows protegió tu PC" porque el programa todavía no está firmado:
"Más información" > "Ejecutar de todas formas".

## Actualizaciones
BateryPeek busca versiones nuevas en las Releases de este repositorio al iniciar y cada 6 horas.
Si hay una, avisa con una notificación y aparece "Instalar actualización" en el menú de la bandeja y en
Ajustes > Actualizaciones. Con un clic baja `BateryPeek-Setup.exe`, comprueba que no esté dañado, lo instala
en silencio y la app se vuelve a abrir sola. Se puede apagar en Ajustes ("Buscar actualizaciones automáticamente").
Si corrés el programa desde el código, el botón abre la página de la versión en vez de instalarla.

## Diseño y animaciones
En la pestaña **Diseño** (se aplica al instante):
- **Estilo de iconos:** línea moderna, sólido o minimalista.
- **Efecto al conectar o retirar** un dispositivo: destello de luz, parpadeo o ninguno, y **sonido** opcional.
- **Luz animada:** respira mientras algo carga y se pone **roja** si hay una batería baja.
- **Colores del nivel de batería** (alta, media y baja) a gusto. La batería dibujada se vacía según el porcentaje.
- **Evitar tapar los íconos de las apps:** si lo apagás, la pastilla se queda donde la sueltes.
- Pasá el mouse por la pastilla para ver cada dispositivo con su porcentaje y el tiempo restante.

## Novedades 1.16
- Tarjetas con anillo de nivel y color lima; animación mientras carga.
- Tocá un dispositivo para ver su historial, estadísticas y el tiempo para llenarse.
- Avisos al empezar a cargar y al llegar al 100%.

## Si tu dispositivo no aparece
En la ventana: **Dispositivos > ¿No aparece algún dispositivo? > Agregar dispositivo** (también en la pestaña de ayuda con el botón `?`). Ahí elegís tu dispositivo de la lista, podés **importar un perfil `.json`** o **pedir que lo agreguen** (copia un informe y abre la página de GitHub para pegarlo).

## Dispositivos compatibles
- Bluetooth: los dispositivos que Windows reporta con batería.
- 2,4 GHz: cada dispositivo necesita un perfil en `perfiles/` (un archivo `.json` por dispositivo).
  Incluidos por ahora:

  | Marca | Modelos | Estado |
  |---|---|---|
  | ATK | A9 Plus (mouse) | de la versión anterior (sin confirmar en todos los equipos) |
  | AULA | F75 (teclado) | de la versión anterior (sin confirmar en todos los equipos) |
  | MCHOSE | V9 Pro 2 (dongle 3837:6011) | de la versión anterior (sin confirmar en todos los equipos) |
  | MCHOSE | X9, V9 Pro (dongle 291D:385D) | sin probar |
  | SteelSeries | Arctis 7, 7 (2019), Pro, Pro GameDAC | sin probar |
  | SteelSeries | Arctis 9 | sin probar |
  | SteelSeries | Arctis Nova 7, 7X, Diablo IV, WoW (porcentaje y niveles 0-4) | sin probar |
  | HyperX | Cloud II Wireless (sin dato de carga) | sin probar |
  | HyperX | Cloud Alpha Wireless (sin dato de carga) | sin probar |
  | Logitech | Mouses y teclados HID++ 2.0 (USB o receptor), se detectan solos | sin probar |
  | Logitech | G435 (receptores 0ACB y 0ADF) | sin probar |
  | Logitech | G533 | sin probar |
  | Logitech | G535 | sin probar |
  | Logitech | G633, G635, G733, G933, G935 | sin probar |
  | Logitech | G PRO, G PRO X, G PRO X 2 (variantes 0AFB y 0AFC) | sin probar |
  | Redragon | M910-KS Ranger Lite y M811 Pro (receptor 258A:002F, chip Sino Wealth) | sin probar |
  | Redragon | K719 (receptor 320F:511C) | sin probar |

  Los perfiles "sin probar" salen de protocolos publicados por otros proyectos: los de auriculares y los Logitech,
  de [HeadsetControl](https://github.com/Sapd/HeadsetControl); los Redragon, de
  [redragon-m910ks](https://github.com/dominikake/redragon-m910ks), [red-dragon-mac](https://github.com/boodaah3d/red-dragon-mac)
  y [device-batteries](https://github.com/Kappowicz/device-batteries). Si probás alguno, contá en un issue si funcionó
  (o qué dice `errores.log`).

  Los Logitech muestran el porcentaje calculado con la curva de voltaje de HeadsetControl, así que puede diferir
  unos puntos de lo que marca G HUB. Cerrá G HUB (o el programa de Redragon) mientras usás BateryPeek.

  **Todavía no se pueden hacer con este formato de perfiles** (necesitan varios pasos o otro tipo de mensajes):
  los mouses Redragon con chip Compx
  (M711-PRO, M916, M901P-KS, G49...), Razer, Corsair y otros que primero tienen que "despertar" o preguntar varias
  cosas al dispositivo.

En el G435 la batería se lee cada 5 minutos, porque leerla puede cortar el audio un instante. No informa si está cargando.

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
(solo íconos y porcentaje). Ocultar la pastilla con juegos o videos a pantalla completa es gratis y viene activado.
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
