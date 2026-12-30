import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import bateria_core
import indicador


def main():
    print("== Dispositivos detectados ==")
    for d in bateria_core.obtener_dispositivos():
        print(f" - {d['nombre']} ({d['tipo']}): {d['estado']} | nivel={d['nivel']} | texto={d.get('nivel_texto')}")

    print("\n== Barras de tareas y estado QUNS ==")
    print("QUNS:", indicador._estado_notificacion_windows())
    for hwnd in indicador._barras_de_tareas():
        _, info = indicador._info_monitor(hwnd)
        m = info.rcMonitor if info else None
        rect_m = (m.left, m.top, m.right, m.bottom) if m else None
        print(f" - tray_hwnd={hwnd} monitor={rect_m}")


if __name__ == "__main__":
    main()
