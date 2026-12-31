# Batería de periféricos

Aplicación de escritorio para Windows que muestra el nivel de batería de tus periféricos inalámbricos de un vistazo: un indicador junto al botón Inicio, iconos en la bandeja del sistema y un panel con todos los detalles. Está hecha en Python con PySide6.

## Sobre este proyecto

Quería una aplicación que mostrara la batería de mis dispositivos Bluetooth y periféricos inalámbricos, y la he desarrollado como proyecto personal en Windows 11.

**Solo la he podido probar con mis propios dispositivos:** unos auriculares Corsair con dongle 2.4 GHz y un mando de Xbox, siempre en Windows 11. Con otros dispositivos puede que algún dato no se lea bien o que no funcione.

Los dispositivos que no reconoce (los que no son auriculares, mandos ni móviles) los muestra con un icono genérico de Bluetooth, siempre que Windows ofrezca su batería. Es probable que las próximas versiones añadan soporte para más dispositivos.

## Qué hace

- **Indicador en la barra de tareas**, a la izquierda del botón Inicio, con el icono, la batería (o modo compacto) y el porcentaje de cada dispositivo. Sigue al botón Inicio, cambia automáticamente a una segunda pantalla si la principal está ocupada por una app o juego en pantalla completa, y permite pausarlo 1 hora (restaurable desde la bandeja). Al pasar el ratón por encima muestra una tarjeta con la barra de nivel, autonomía estimada y detalles.
- **Iconos en la bandeja del sistema**, uno por dispositivo conectado o un único icono resumen, con su porcentaje. Un clic izquierdo abre el panel; el clic derecho ofrece actualizar ahora, restaurar el indicador si está pausado y salir.
- **Panel con tres pestañas** (`Dispositivos`, `General` y `Diseño`) de altura uniforme, con scroll y acceso rápido mediante el atajo global **`Ctrl + Alt + B`**:
  - **Dispositivos:** lista de conectados (con barra de nivel fina, media de batería de la sesión y estimación de autonomía restante) y desconectados colapsables (con último nivel conocido y última vez visto). Permite ocultar dispositivos de la barra, ignorar dispositivos en desconectados, renombrar, cambiar icono, reordenar y fijar umbral individual.
  - **General:** inicio con Windows, indicador en barra, avisos de batería baja, segundo aviso de **batería crítica al 10 %**, avisos de carga (al empezar, al detenerse y al completar al 100 %), avisos de conexión/desconexión, modo *No molestar* en juegos/pantalla completa, efecto y sonido al conectar, umbral global, icono resumen en bandeja, batería interna del equipo, activar/desactivar `Ctrl + Alt + B`, instalación asistida de `HeadsetControl` (verificada por SHA-256), diálogo de **Diagnóstico del sistema** y restaurar ajustes.
  - **Diseño:** vista previa fija en tiempo real, perfiles rápidos (`Oscuro`, `Cristal`, `Compacto`, `Claro`), tema (oscuro, claro o Windows), color de acento, estilo (`Marco`, `Sin bordes` o `Cápsula`), modo compacto, opacidad, desenfoque Acrylic nativo de Windows 11 con recorte redondeado y colores personalizados por nivel.

## Dispositivos y cómo se lee la batería

| Dispositivo | Cómo se lee |
| --- | --- |
| Auriculares con dongle (probado con Corsair) | Con [HeadsetControl](https://github.com/Sapd/HeadsetControl), ejecutado como programa externo. |
| Mando Xbox por Bluetooth | Porcentaje de la propiedad de batería de Windows vía Win32 `SetupAPI`. |
| Mando Xbox por cable / dongle | Se detecta con `XInput` (cuando no da porcentaje exacto muestra "Por cable" o nivel por pasos). |
| Otros dispositivos Bluetooth con batería | Lectura directa vía Win32 `SetupAPI` (`BTHENUM\DEV_*`, `BTHLE\DEV_*` y servicio GATT `0000180F`). |
| Batería del equipo (opcional) | API nativa `GetSystemPowerStatus` para portátiles. |

## Requisitos

- **Windows 11.** Desarrollada y probada en Windows 11 (usa UI Automation y APIs DWM de Windows 11).
- **Python 3.8+** (probada con 3.8 y 3.11).
- **Librerías de Python:** `PySide6` y `uiautomation` (ver `requirements.txt`).
- **HeadsetControl** en el `PATH` o en las rutas habituales (se puede instalar desde la pestaña *General*), solo si usas auriculares compatibles con dongle.

## Instalación y uso

```powershell
py -3.8 -m pip install -r requirements.txt
py -3.8 principal.py
```

## Pruebas y verificación

```powershell
py -3.8 -m compileall -q .
py -3.8 -m unittest discover -s tests -v
py -3.8 scripts\smoke_test.py
```

## Crear el ejecutable (.exe)

```powershell
py -3.8 -m pip install pyinstaller pillow
py -3.8 scripts\crear_icono.py
py -3.8 -m PyInstaller BateriaPerifericos.spec --noconfirm
```

El programa queda en `dist\BateriaPerifericos\BateriaPerifericos.exe`. A tener en cuenta:

- `headsetcontrol` no se incluye en el paquete, así que debe estar instalado en el equipo donde se use (o instalarse desde la pestaña *General*).
- Si cambias el código, cierra la aplicación si está abierta (`taskkill /IM BateriaPerifericos.exe /F`) antes de volver a generar el `.exe`.
- Si activas "Iniciar con Windows" desde el `.exe`, no muevas ni renombres su carpeta, o apaga y vuelve a encender el interruptor para actualizar la ruta.

## Dónde se guardan los ajustes

Los ajustes, alias, historial de carga/autonomía, ocultos e ignorados se guardan en `%APPDATA%\BateriaPerifericos\ajustes.json`.

"Iniciar con Windows" crea la entrada `BateriaPerifericos` en `HKEY_CURRENT_USER\Software\Microsoft\Windows\CurrentVersion\Run`.

## Estructura del proyecto

| Archivo | Para qué sirve |
| --- | --- |
| `principal.py` | Arranque de la app, distribuidor de lecturas, historial/autonomía, avisos y atajo global. |
| `panel.py` | Panel principal con las pestañas *Dispositivos*, *General* y *Diseño*, menús y diagnóstico. |
| `ventanas.py` | Ventanas flotantes de `Aviso` y `Tarjeta` al pasar el ratón por el indicador. |
| `widgets.py` | Controles reutilizables (`Interruptor`, `BarraNivel`, `VistaPreviaIndicador`, perfiles, etc.). |
| `indicador.py` | Indicador en la barra de tareas, seguimiento multipantalla del botón Inicio y detección de pantalla completa. |
| `bandeja.py` | Lector periódico en segundo plano e iconos en la bandeja del sistema. |
| `bateria_core.py` | Lectura de batería de auriculares (`HeadsetControl`), mandos (`XInput`), Bluetooth (`SetupAPI`) y sistema. |
| `ajustes.py` | Persistencia en JSON, actualización en lote, tema de Windows e inicio con Windows. |
| `temas.py` | Temas, estilos de menús/diálogos y desenfoque Acrylic nativo de Windows 11. |
| `iconos.py` | Dibujo vectorial de los iconos de dispositivos y del logotipo. |
| `scripts/crear_icono.py` | Genera `icono.ico` a partir del logotipo. |
| `scripts/smoke_test.py` | Comprobación rápida de detección real, barras de tareas y estado `QUNS`. |
| `tests/test_app.py` | Suite de pruebas unitarias y de integración (`unittest`). |
| `BateriaPerifericos.spec` | Configuración de compilación con PyInstaller. |
| `.github/workflows/ci.yml` | Flujo de CI en GitHub Actions (`compileall` + `unittest` en Python 3.8 y 3.11). |
| `.gitignore`, `.gitattributes` | Exclusiones y normalización de saltos de línea del repositorio. |

## Limitaciones conocidas

- El mando Xbox no muestra el estado "cargando", porque Windows/XInput no ofrece ese dato.
- El indicador de la barra de tareas desaparece mientras el menú Inicio está abierto, porque Windows coloca ese menú por encima.
- La etiqueta "2.4 GHz" se asigna a todo dispositivo leído con HeadsetControl. Es correcta para unos auriculares con dongle, pero no lo sería para unos conectados por USB.
- Si un dispositivo se apaga o se desconecta, la aplicación tarda unos segundos en notarlo, porque confirma la retirada tras dos lecturas seguidas.

## Autor

Jorge Tinaut Vázquez
