# Batería de periféricos

Aplicación de escritorio para Windows que muestra el nivel de batería de tus periféricos inalámbricos de un vistazo: un indicador junto al botón Inicio, iconos en la bandeja del sistema y un panel con todos los detalles. Está hecha en Python con PySide6.

## Sobre este proyecto

Quería una aplicación que mostrara la batería de mis dispositivos Bluetooth, y la he hecho yo como proyecto para aprender a programar con ayuda de una IA.

**Solo la he podido probar con mis propios dispositivos:** unos auriculares Corsair con dongle 2.4 GHz y un mando de Xbox, siempre en Windows 11. Con otros dispositivos puede que algún dato no se lea bien o que no funcione.

Los dispositivos que no reconoce (los que no son auriculares, mandos ni móviles) los muestra con un icono genérico de Bluetooth, siempre que Windows ofrezca su batería. Es probable que las próximas versiones añadan soporte para más dispositivos.

## Qué hace

- **Indicador en la barra de tareas**, a la izquierda del botón Inicio, con el icono, la batería dibujada y el porcentaje de cada dispositivo. Se coloca solo y sigue al botón Inicio cuando se mueve. Al pasar el ratón por encima sale una tarjeta con los detalles.
- **Iconos en la bandeja del sistema**, uno por dispositivo conectado, con su porcentaje. Un clic izquierdo abre el panel.
- **Panel con tres pestañas:** Dispositivos (conectados y desconectados, con el último nivel conocido), General y Diseño. Tiene tamaño fijo y scroll.
- **Avisos propios** de batería baja y de conexión o desconexión de un dispositivo, que se cierran solos. También hay un efecto de parpadeo y un sonido de Windows al conectar o retirar.
- **Tres niveles de batería** con su color (Alta, Media y Baja). Baja llega hasta un umbral configurable (20 % por defecto) y Media hasta el 50 %.
- **Personalización:** tema oscuro, claro o igual que Windows; color de acento; estilo del widget (con marco, sin bordes o cápsula); opacidad del fondo; y colores de cada nivel.
- **Ocultar un dispositivo** del indicador de la barra de tareas, con el icono del ojo en el panel.
- **Iniciar con Windows**, activable desde la pestaña General.

## Dispositivos y cómo se lee la batería

| Dispositivo | Cómo se lee |
| --- | --- |
| Auriculares con dongle (probado con Corsair) | Con [HeadsetControl](https://github.com/Sapd/HeadsetControl), que se ejecuta como programa externo. |
| Mando Xbox por Bluetooth | Porcentaje de la propiedad de batería que Windows guarda del dispositivo. |
| Mando Xbox por cable | Se detecta con XInput. El mando no da el nivel por cable, así que se muestra "Por cable". |
| Otros dispositivos Bluetooth con batería | Porcentaje de la propiedad de batería de Windows. Los desconectados salen en el panel con el último nivel que Windows tenga guardado. |

Está probada con unos auriculares Corsair con dongle 2.4 GHz y un mando Xbox. HeadsetControl admite otros modelos, pero no los he probado.

## Requisitos

- **Windows 11.** Se ha desarrollado y probado en Windows 11. Usa UI Automation para localizar el botón Inicio y no está probada en Windows 10.
- **Python 3.8** (probada con 3.8.10).
- **Librerías de Python:** `PySide6` y `uiautomation` (ver `requirements.txt`).
- **HeadsetControl** instalado y accesible desde el PATH, solo si tienes auriculares con dongle. En el instalador de Windows hay que elegir la opción de añadir `headsetcontrol` al PATH.

## Instalación y uso

```
python -m pip install -r requirements.txt
python principal.py
```

Si ejecutas la aplicación desde la terminal pueden aparecer avisos sobre DPI y sobre UI Automation (`COMError`) que no impiden su funcionamiento.

## Crear el ejecutable (.exe)

```
python -m pip install pyinstaller pillow
python crear_icono.py
python -m PyInstaller --noconfirm --noconsole --name BateriaPerifericos --icon icono.ico --collect-all uiautomation principal.py
```

El programa queda en `dist\BateriaPerifericos\BateriaPerifericos.exe`. Algunas cosas a tener en cuenta:

- `headsetcontrol` no se incluye en el paquete, así que debe estar instalado en el equipo donde se use.
- Si cambias el código, hay que volver a generar el `.exe`. Antes, cierra la aplicación si está abierta (`taskkill /IM BateriaPerifericos.exe /F`).
- Si activas "Iniciar con Windows" desde el `.exe`, no muevas ni renombres su carpeta, porque Windows guarda la ruta exacta. Si la mueves, apaga el interruptor y vuelve a encenderlo.
- Al no estar firmado, Windows SmartScreen o el antivirus pueden mostrar un aviso al abrirlo.

## Dónde se guardan los ajustes

Los ajustes se guardan en `%APPDATA%\BateriaPerifericos\ajustes.json`.

"Iniciar con Windows" crea la entrada `BateriaPerifericos` en `HKEY_CURRENT_USER\Software\Microsoft\Windows\CurrentVersion\Run`. Se elimina apagando el interruptor.

## Estructura del proyecto

| Archivo | Para qué sirve |
| --- | --- |
| `principal.py` | Programa principal: panel con pestañas, tarjeta, avisos y arranque. |
| `indicador.py` | Indicador junto al botón Inicio, lectura periódica y seguimiento del botón Inicio. |
| `bandeja.py` | Iconos de la bandeja del sistema. |
| `bateria_core.py` | Lectura de la batería de auriculares, mando y dispositivos Bluetooth. |
| `ajustes.py` | Ajustes guardados, tema de Windows e inicio con Windows. |
| `temas.py` | Colores, estilos y niveles de batería. |
| `iconos.py` | Dibujo de los iconos de los dispositivos y del logo. |
| `crear_icono.py` | Genera `icono.png` e `icono.ico` a partir del logo. |
| `icono.png`, `icono.ico` | Icono de la aplicación. |
| `requirements.txt` | Dependencias de Python. |

## Limitaciones conocidas

- El mando Xbox no muestra el estado "cargando", porque Windows no ofrece ese dato.
- El indicador de la barra de tareas desaparece mientras el menú Inicio está abierto, porque Windows coloca ese menú por encima.
- La etiqueta "2.4 GHz" se asigna a todo dispositivo leído con HeadsetControl. Es correcta para unos auriculares con dongle, pero no lo sería para unos conectados por USB.
- Si un dispositivo se apaga o se desconecta, la aplicación tarda unos segundos en notarlo, porque confirma la retirada tras dos lecturas seguidas.

## Autor

Jorge Tinaut Vázquez

Licencia: sin definir todavía.