import ctypes
import sys
import threading
from ctypes import wintypes

import uiautomation as auto
from PySide6.QtCore import Qt, QObject, QPointF, QRectF, QTimer, Signal
from PySide6.QtGui import (QColor, QFont, QFontMetrics, QPainter, QPen,
                           QPolygonF)
from PySide6.QtWidgets import QApplication, QHBoxLayout, QLabel, QMenu, QWidget

import bateria_core
from ajustes import AJ
from iconos import dibujar_icono, tipo_icono
from temas import color_nivel, pintar_fondo, tema

INTERVALO_S = 30          # (el ritmo real de lectura está en bandeja.py)
HUECO = 14                # píxeles entre el indicador y el botón Inicio
ALERTA = "#F5A623"
VERDE_CARGA = "#34C759"
FRACCION_NIVELES = {"Lleno": 1.0, "Medio": 0.6, "Bajo": 0.3, "Muy bajo": 0.1}

WINEVENTPROC = ctypes.WINFUNCTYPE(
    None, wintypes.HANDLE, wintypes.DWORD, wintypes.HWND,
    wintypes.LONG, wintypes.LONG, wintypes.DWORD, wintypes.DWORD)

_user32 = ctypes.windll.user32
_user32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND,
                                 ctypes.c_int, ctypes.c_int,
                                 ctypes.c_int, ctypes.c_int, wintypes.UINT]
_user32.SetWindowPos.restype = wintypes.BOOL
HWND_TOPMOST = -1


def texto_y_color(d):
    t = tema()
    if d["estado"] == "Cargando":
        if d["nivel"] is not None:
            return f"{d['nivel']}%", VERDE_CARGA
        return "Cargando", VERDE_CARGA
    if d["nivel"] is not None:
        return f"{d['nivel']}%", color_nivel(d["nivel"], None)
    if d["nivel_texto"]:
        return d["nivel_texto"], color_nivel(None, d["nivel_texto"])
    return d["estado"], t.texto     # "Por cable"...


def rect_barra():
    """Posición de la barra de tareas en píxeles físicos, o None."""
    hwnd = ctypes.windll.user32.FindWindowW("Shell_TrayWnd", None)
    r = wintypes.RECT()
    if hwnd and ctypes.windll.user32.GetWindowRect(hwnd, ctypes.byref(r)):
        return r.left, r.top, r.right, r.bottom
    return None

class _MONITORINFO(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT),
                ("rcWork", wintypes.RECT), ("dwFlags", wintypes.DWORD)]


_user32.FindWindowW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR]
_user32.FindWindowW.restype = wintypes.HWND
_user32.IsWindowVisible.argtypes = [wintypes.HWND]
_user32.IsWindowVisible.restype = wintypes.BOOL
_user32.GetForegroundWindow.restype = wintypes.HWND
_user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
_user32.GetWindowRect.restype = wintypes.BOOL
_user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
_user32.MonitorFromWindow.argtypes = [wintypes.HWND, wintypes.DWORD]
_user32.MonitorFromWindow.restype = wintypes.HANDLE
_user32.GetMonitorInfoW.argtypes = [wintypes.HANDLE,
                                    ctypes.POINTER(_MONITORINFO)]
_user32.GetMonitorInfoW.restype = wintypes.BOOL

# Ventanas que cubren el monitor pero no son una pantalla completa de verdad
CLASES_ESCRITORIO = ("Progman", "WorkerW", "Shell_TrayWnd",
                     "Shell_SecondaryTrayWnd")


def barra_de_tareas_visible():
    """False si hay una ventana a pantalla completa en el monitor de la
    barra o si la barra está oculta (ocultar automáticamente)."""
    u = _user32
    barra = u.FindWindowW("Shell_TrayWnd", None)
    if not barra:
        return True
    if not u.IsWindowVisible(barra):
        return False
    monitor_barra = u.MonitorFromWindow(barra, 2)    # 2 = el más cercano
    info = _MONITORINFO()
    info.cbSize = ctypes.sizeof(_MONITORINFO)
    if not u.GetMonitorInfoW(monitor_barra, ctypes.byref(info)):
        return True
    m = info.rcMonitor

    # 1) Barra oculta automáticamente: casi no queda parte dentro del monitor
    rb = wintypes.RECT()
    if u.GetWindowRect(barra, ctypes.byref(rb)):
        ancho = min(rb.right, m.right) - max(rb.left, m.left)
        alto = min(rb.bottom, m.bottom) - max(rb.top, m.top)
        if min(ancho, alto) < 8:
            return False

    # 2) Ventana a pantalla completa en el mismo monitor que la barra
    primer_plano = u.GetForegroundWindow()
    if primer_plano and primer_plano != barra:
        clase = ctypes.create_unicode_buffer(256)
        u.GetClassNameW(primer_plano, clase, 256)
        if (clase.value not in CLASES_ESCRITORIO
                and u.MonitorFromWindow(primer_plano, 2) == monitor_barra):
            rf = wintypes.RECT()
            if u.GetWindowRect(primer_plano, ctypes.byref(rf)):
                if (rf.left <= m.left and rf.top <= m.top
                        and rf.right >= m.right and rf.bottom >= m.bottom):
                    return False
    return True

class Lector(QObject):
    """Lee las baterías en un hilo aparte para no bloquear el indicador."""
    nuevos = Signal(list)

    def __init__(self):
        super().__init__()
        self._parar = threading.Event()
        self._ahora = threading.Event()

    def iniciar(self):
        threading.Thread(target=self._bucle, daemon=True).start()

    def _bucle(self):
        while not self._parar.is_set():
            try:
                datos = bateria_core.obtener_dispositivos()
            except Exception:
                datos = []
            self.nuevos.emit(datos)
            self._ahora.wait(INTERVALO_S)
            self._ahora.clear()

    def actualizar_ya(self):
        self._ahora.set()

    def parar(self):
        self._parar.set()
        self._ahora.set()


class SeguidorInicio(QObject):
    """Vigila dónde está el botón Inicio, en un hilo aparte."""
    posicion = Signal(int)    # borde izquierdo, en píxeles físicos

    def __init__(self):
        super().__init__()
        self._parar = threading.Event()

    def iniciar(self):
        threading.Thread(target=self._bucle, daemon=True).start()

    def _bucle(self):
        ultimo_error = None
        try:
            with auto.UIAutomationInitializerInThread():
                while not self._parar.is_set():
                    try:
                        barra = auto.PaneControl(ClassName="Shell_TrayWnd")
                        boton = barra.ButtonControl(AutomationId="StartButton")
                        if boton.Exists(1, 0.2):
                            r = boton.BoundingRectangle
                            if r.right <= r.left or r.left <= 0:
                                print("Rect de Inicio no válido:",
                                      r.left, r.top, r.right, r.bottom)
                            else:
                                self.posicion.emit(int(r.left))
                    except Exception as e:
                        if repr(e) != ultimo_error:
                            ultimo_error = repr(e)
                            print("Error buscando el botón Inicio:", ultimo_error)
                    self._parar.wait(1)
        except Exception as e:
            print("El seguimiento del botón Inicio no ha podido arrancar:", repr(e))

    def parar(self):
        self._parar.set()


class ItemDispositivo(QWidget):
    """Icono del dispositivo, batería dibujada y porcentaje."""

    def __init__(self, d):
        super().__init__()
        t = tema()
        self._t = t
        texto, _ = texto_y_color(d)
        self._texto = texto
        self._tipo = tipo_icono(d)
        self._carga = d["estado"] == "Cargando"
        if d["nivel"] is not None:
            self._relleno = d["nivel"] / 100
        else:
            self._relleno = FRACCION_NIVELES.get(d["nivel_texto"])
        if self._carga:
            self._color = VERDE_CARGA
        elif d["nivel"] is not None or d["nivel_texto"]:
            self._color = color_nivel(d["nivel"], d["nivel_texto"])
        else:
            self._color = t.bateria
        self._fuente = QFont("Segoe UI")
        self._fuente.setPixelSize(13)
        ancho_texto = QFontMetrics(self._fuente).horizontalAdvance(texto)
        self.setFixedWidth(66 + ancho_texto + 2)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        alto = self.height()

        # Icono del dispositivo (22 px)
        p.save()
        p.translate(0, (alto - 22) / 2)
        p.scale(0.22, 0.22)
        dibujar_icono(p, self._tipo, self._t.acento, 10)
        p.restore()

        # Batería
        p.save()
        p.translate(30, (alto - 14) / 2)
        borde = VERDE_CARGA if self._carga else self._t.bateria
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(QColor(borde), 1.4))
        p.drawRoundedRect(QRectF(1, 1, 24, 12), 3, 3)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(borde))
        p.drawRoundedRect(QRectF(26, 4.5, 3, 5), 1, 1)
        relleno = self._relleno
        if self._carga and relleno is None:
            relleno = 1.0
        if relleno is not None:
            p.setBrush(QColor(self._color))
            p.drawRoundedRect(QRectF(3, 3, max(2.0, 20 * relleno), 8),
                              1.5, 1.5)
        if self._carga:
            p.setBrush(QColor("#FFFFFF"))
            p.drawPolygon(QPolygonF([QPointF(15, 3), QPointF(10, 7.6),
                                     QPointF(12.8, 7.6), QPointF(11, 11),
                                     QPointF(16.5, 6.4), QPointF(13.7, 6.4)]))
        p.restore()

        # Texto
        p.setFont(self._fuente)
        p.setPen(QColor(self._t.texto))
        p.drawText(QRectF(66, 0, self.width() - 66, alto),
                   Qt.AlignVCenter | Qt.AlignLeft, self._texto)


class Indicador(QWidget):
    _aviso_swp = False

    def __init__(self, lector):
        super().__init__(None, Qt.FramelessWindowHint
                         | Qt.WindowStaysOnTopHint | Qt.Tool)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self._lector = lector
        self._inicio_izq = None   # borde izquierdo de Inicio (px físicos)
        self._colocando = False
        self._etiquetas = []

        # Destello al conectar o retirar un dispositivo
        self._destello = 0
        self._tim_destello = QTimer(self)
        self._tim_destello.timeout.connect(self._paso_destello)

        self._layout = QHBoxLayout(self)
        self._layout.setContentsMargins(12, 0, 12, 0)
        self._layout.setSpacing(16)
        self._poner([self._etiqueta("Leyendo…")])

        # Refuerzo periódico (cada 250 ms) por si el aviso de Windows falla.
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._al_frente)
        self._timer.start(250)
        self._instalar_hook()

    # ----- destello -----
    def parpadear(self):
        self._destello = 7          # impar = encendido; 4 destellos en total
        self._tim_destello.start(170)
        self.update()

    def _paso_destello(self):
        self._destello -= 1
        if self._destello <= 0:
            self._destello = 0
            self._tim_destello.stop()
        self.update()

    # ----- contenido -----
    def _etiqueta(self, texto):
        lbl = QLabel(texto)
        lbl.setStyleSheet(
            f"color: {tema().texto}; font-size: 13px; background: transparent;")
        return lbl

    def _poner(self, widgets):
        margen = 18 if tema().estilo == "capsula" else 12
        self._layout.setContentsMargins(margen, 0, margen, 0)
        # Se quitan los widgets viejos al momento para que no cuenten
        # en el cálculo del ancho.
        for e in self._etiquetas:
            self._layout.removeWidget(e)
            e.setParent(None)
            e.deleteLater()
        self._etiquetas = []
        for w in widgets:
            self._layout.addWidget(w)
            self._etiquetas.append(w)
        self._layout.activate()
        self.adjustSize()
        self.reposicionar()
        self.update()

    def mostrar(self, dispositivos):
        if not dispositivos:
            self._poner([self._etiqueta("Sin dispositivos")])
            return
        self._poner([ItemDispositivo(d) for d in dispositivos])

    # ----- posición -----
    def al_cambiar_inicio(self, izq_fisico):
        if izq_fisico != self._inicio_izq:
            self._inicio_izq = izq_fisico
            self.reposicionar()

    def reposicionar(self):
        if self._colocando:
            return
        self._colocando = True
        try:
            pantalla = QApplication.primaryScreen()
            ratio = pantalla.devicePixelRatio()
            barra = rect_barra()
            if barra:
                izq, arr, der, aba = [v / ratio for v in barra]
            else:
                g = pantalla.geometry()
                izq, der, aba = g.left(), g.right(), g.bottom()
                arr = aba - 48
            self.setFixedHeight(max(24, int(aba - arr - 10)))
            if self._inicio_izq is not None:
                borde_derecho = self._inicio_izq / ratio - HUECO
            else:
                # Aún no se ha localizado Inicio: posición aproximada.
                borde_derecho = (izq + der) / 2 - 380
            self.move(int(borde_derecho - self.width()), int(arr + 5))
        finally:
            self._colocando = False

    def resizeEvent(self, e):
        # Si el ancho cambia después de colocarlo, se vuelve a anclar
        # por el borde derecho para que no invada el botón Inicio.
        super().resizeEvent(e)
        self.reposicionar()

    # ----- mantenerse por encima de la barra -----
    _cerrando = False

    def _revisar_visibilidad(self):
        """Oculta el indicador si la barra de tareas no se ve.
        Devuelve True si el indicador está visible."""
        if not AJ.get("mostrar_indicador"):
            return False                 # el ajuste de General manda
        mostrar = barra_de_tareas_visible()
        if mostrar and not self.isVisible():
            self.show()
        elif not mostrar and self.isVisible():
            self.hide()
        return self.isVisible()

    def _al_frente(self):
        if self._cerrando:
            return
        try:
            if not self._revisar_visibilidad():
                return
            # -1 = HWND_TOPMOST; 0x13 = NOMOVE | NOSIZE | NOACTIVATE
            ok = _user32.SetWindowPos(int(self.winId()), HWND_TOPMOST,
                                      0, 0, 0, 0, 0x13)
        except RuntimeError:        # la ventana ya se ha destruido
            return
        if not ok and not self._aviso_swp:
            self._aviso_swp = True
            print("SetWindowPos ha fallado, error:", ctypes.GetLastError())

    def _instalar_hook(self):
        def callback(hook, evento, hwnd, id_obj, id_hijo, hilo, tiempo):
            if self._cerrando:
                return
            self._al_frente()
            QTimer.singleShot(60, self._al_frente)   # segundo intento

        self._callback = WINEVENTPROC(callback)      # guardar la referencia
        _user32.SetWinEventHook.restype = wintypes.HANDLE
        _user32.SetWinEventHook.argtypes = [
            wintypes.DWORD, wintypes.DWORD, wintypes.HMODULE, WINEVENTPROC,
            wintypes.DWORD, wintypes.DWORD, wintypes.DWORD]
        # 0x0003 = EVENT_SYSTEM_FOREGROUND, 0 = WINEVENT_OUTOFCONTEXT
        self._hook = _user32.SetWinEventHook(0x0003, 0x0003, None,
                                             self._callback, 0, 0, 0)
        if not self._hook:
            print("No se pudo instalar el aviso de cambio de ventana activa.")

    def cerrar_hook(self):
        """Al salir: se quita el aviso de Windows y el temporizador."""
        self._cerrando = True
        self._timer.stop()
        if self._hook:
            _user32.UnhookWinEvent.argtypes = [wintypes.HANDLE]
            _user32.UnhookWinEvent.restype = wintypes.BOOL
            _user32.UnhookWinEvent(self._hook)
            self._hook = None

    # ----- aspecto y menú -----
    def paintEvent(self, _):
        pintar_fondo(self, total=True, destello=self._destello % 2 == 1)

    def contextMenuEvent(self, e):
        menu = QMenu(self)
        menu.addAction("Actualizar ahora", self._lector.actualizar_ya)
        menu.addSeparator()
        menu.addAction("Salir", QApplication.quit)
        menu.exec(e.globalPos())


def main():
    app = QApplication(sys.argv)
    lector = Lector()
    seguidor = SeguidorInicio()
    ventana = Indicador(lector)
    lector.nuevos.connect(ventana.mostrar)
    seguidor.posicion.connect(ventana.al_cambiar_inicio)
    app.aboutToQuit.connect(lector.parar)
    app.aboutToQuit.connect(seguidor.parar)
    ventana.show()
    lector.iniciar()
    seguidor.iniciar()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()