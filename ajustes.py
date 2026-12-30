import json
import os
import sys
import winreg
from pathlib import Path

from PySide6.QtCore import QCoreApplication, QObject, QTimer, Signal

RUTA = (Path(os.environ.get("APPDATA", str(Path.home())))
        / "BateriaPerifericos" / "ajustes.json")

POR_DEFECTO = {
    "umbral_bajo": 20,
    "mostrar_indicador": True,
    "notificar_bateria_baja": True,
    "avisar_carga_completa": True,
    "avisar_conexion": True,
    "no_molestar_juego": True,
    "tema": "oscuro",          # oscuro | claro | windows
    "acento": "#0078D4",
    "estilo": "marco",         # marco | sin_bordes | capsula
    "modo_compacto": False,    # True = icono + % sin pila en la barra
    "opacidad": 95,            # 30 a 100
    "desenfoque_win11": False, # True = efecto Acrylic nativo en Win11
    "color_alta": "#34C759",
    "color_media": "#F5A623",
    "color_baja": "#E5484D",
    "efecto": "parpadeo",      # ninguno | parpadeo
    "sonido": True,
    "bandeja_resumen": False,  # True = un solo icono en la bandeja
    "mostrar_bateria_sistema": False,  # True = batería interna del portátil
    "atajo_activo": True,      # Ctrl + Alt + B global
    "ocultos": [],             # dispositivos que no salen en el indicador
    "ignorados": [],           # dispositivos ocultados de Desconectados
    "alias": {},               # clave -> nombre personalizado
    "iconos_manuales": {},     # clave -> tipo de icono manual
    "orden": [],               # lista de claves en orden preferido
    "umbrales_dispositivos": {},  # clave -> umbral % individual
    "historial": {},              # clave -> {ultima_carga, puntos}
}


class Ajustes(QObject):
    cambiado = Signal(str)          # emite el nombre del ajuste que cambia

    def __init__(self):
        super().__init__()
        self._d = dict(POR_DEFECTO)
        self._timer_guardar = None
        try:
            leido = json.loads(RUTA.read_text(encoding="utf-8"))
            for clave in POR_DEFECTO:
                if clave in leido:
                    self._d[clave] = leido[clave]
        except Exception:
            pass

    def get(self, clave):
        return self._d[clave]

    def restaurar(self):
        self._d = {k: (list(v) if isinstance(v, list)
                       else dict(v) if isinstance(v, dict) else v)
                   for k, v in POR_DEFECTO.items()}
        self.flush()
        self.cambiado.emit("restaurar")

    def flush(self):
        if self._timer_guardar is not None and self._timer_guardar.isActive():
            self._timer_guardar.stop()
        self._escribir_disco()

    def _escribir_disco(self):
        try:
            RUTA.parent.mkdir(parents=True, exist_ok=True)
            RUTA.write_text(json.dumps(self._d, indent=2), encoding="utf-8")
        except Exception as e:
            print("No se pudieron guardar los ajustes:", e)

    def set(self, clave, valor):
        if self._d.get(clave) == valor:
            return
        self._d[clave] = valor
        self._programar_guardado()
        self.cambiado.emit(clave)

    def actualizar_lote(self, valores):
        cambio = False
        for clave, valor in valores.items():
            if self._d.get(clave) != valor:
                self._d[clave] = valor
                cambio = True
        if cambio:
            self._programar_guardado()
            self.cambiado.emit("lote")

    def _programar_guardado(self):
        if QCoreApplication.instance() is not None:
            if self._timer_guardar is None:
                self._timer_guardar = QTimer(self)
                self._timer_guardar.setSingleShot(True)
                self._timer_guardar.setInterval(250)
                self._timer_guardar.timeout.connect(self._escribir_disco)
            self._timer_guardar.start()
        else:
            self._escribir_disco()


AJ = Ajustes()


# ---------- Tema de Windows ----------
def windows_usa_tema_oscuro():
    try:
        with winreg.OpenKey(
                winreg.HKEY_CURRENT_USER,
                r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize"
        ) as k:
            return winreg.QueryValueEx(k, "AppsUseLightTheme")[0] == 0
    except OSError:
        return True


# ---------- Iniciar con Windows ----------
_CLAVE_RUN = r"Software\Microsoft\Windows\CurrentVersion\Run"
_NOMBRE_RUN = "BateriaPerifericos"


def comando_inicio():
    if getattr(sys, "frozen", False):          # programa empaquetado (.exe)
        return f'"{sys.executable}"'
    exe = sys.executable
    if exe.lower().endswith("python.exe"):
        pyw = exe[:-len("python.exe")] + "pythonw.exe"   # sin ventana de consola
        if os.path.exists(pyw):
            exe = pyw
    script = str(Path(__file__).with_name("principal.py").resolve())
    return f'"{exe}" "{script}"'


def inicio_activado():
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _CLAVE_RUN) as k:
            winreg.QueryValueEx(k, _NOMBRE_RUN)
            return True
    except OSError:
        return False


def sincronizar_inicio():
    """Si el inicio automático está activo pero cambió la ruta del .exe,
    actualiza la entrada del registro."""
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _CLAVE_RUN) as k:
            actual, _ = winreg.QueryValueEx(k, _NOMBRE_RUN)
    except OSError:
        return
    esperado = comando_inicio()
    if actual != esperado:
        try:
            poner_inicio(True)
        except OSError:
            pass


def poner_inicio(activo):
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _CLAVE_RUN, 0,
                        winreg.KEY_SET_VALUE) as k:
        if activo:
            winreg.SetValueEx(k, _NOMBRE_RUN, 0, winreg.REG_SZ,
                              comando_inicio())
        else:
            try:
                winreg.DeleteValue(k, _NOMBRE_RUN)
            except FileNotFoundError:
                pass