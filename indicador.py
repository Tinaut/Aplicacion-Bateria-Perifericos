import ctypes
import sys
import threading
from ctypes import wintypes

import uiautomation as auto
from PySide6.QtCore import Qt, QObject, QPoint, QPointF, QRectF, QTimer, Signal
from PySide6.QtGui import (QColor, QFont, QFontMetrics, QPainter, QPen,
                           QPolygonF)
from PySide6.QtWidgets import QApplication, QHBoxLayout, QLabel, QMenu, QWidget

from ajustes import AJ
from bandeja import Lector
from iconos import dibujar_icono, tipo_icono
from temas import aplicar_estilo_menu, color_nivel, pintar_fondo, tema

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
    umbral = d.get("umbral_bajo")
    if d["estado"] == "Cargando":
        return "Cargando", VERDE_CARGA
    if d["nivel"] is not None:
        return f"{d['nivel']}%", color_nivel(d["nivel"], None, umbral)
    if d["nivel_texto"]:
        return d["nivel_texto"], color_nivel(None, d["nivel_texto"], umbral)
    return d["estado"], t.texto     # "Por cable"...


def rect_barra():
    """Posición de la barra de tareas en píxeles físicos, o None."""
    hwnd = ctypes.windll.user32.FindWindowW("Shell_TrayWnd", None)
    r = wintypes.RECT()
    if hwnd and ctypes.windll.user32.GetWindowRect(hwnd, ctypes.byref(r)):
        return r.left, r.top, r.right, r.bottom
    return None

class _MONITORINFOEX(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT),
                ("rcWork", wintypes.RECT), ("dwFlags", wintypes.DWORD),
                ("szDevice", wintypes.WCHAR * 32)]


_WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

_user32.FindWindowW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR]
_user32.FindWindowW.restype = wintypes.HWND
_user32.IsWindowVisible.argtypes = [wintypes.HWND]
_user32.IsWindowVisible.restype = wintypes.BOOL
_user32.IsIconic.argtypes = [wintypes.HWND]
_user32.IsIconic.restype = wintypes.BOOL
_user32.GetForegroundWindow.restype = wintypes.HWND
_user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
_user32.GetWindowRect.restype = wintypes.BOOL
_user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
_user32.MonitorFromWindow.argtypes = [wintypes.HWND, wintypes.DWORD]
_user32.MonitorFromWindow.restype = wintypes.HANDLE
_user32.GetMonitorInfoW.argtypes = [wintypes.HANDLE,
                                    ctypes.POINTER(_MONITORINFOEX)]
_user32.GetMonitorInfoW.restype = wintypes.BOOL
_user32.WindowFromPoint.argtypes = [wintypes.POINT]
_user32.WindowFromPoint.restype = wintypes.HWND
_user32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
_user32.GetAncestor.restype = wintypes.HWND
_user32.GetWindow.argtypes = [wintypes.HWND, wintypes.UINT]
_user32.GetWindow.restype = wintypes.HWND
_user32.EnumWindows.argtypes = [_WNDENUMPROC, wintypes.LPARAM]
_user32.EnumWindows.restype = wintypes.BOOL

# Ventanas que cubren el monitor pero no son una pantalla completa de verdad
CLASES_ESCRITORIO = ("Progman", "WorkerW", "Shell_TrayWnd",
                     "Shell_SecondaryTrayWnd")
CLASES_INICIO = CLASES_ESCRITORIO + ("Windows.UI.Core.CoreWindow",
                                     "XamlExplorerHostIslandWindow")

try:
    _dwmapi = ctypes.windll.dwmapi
    _dwmapi.DwmGetWindowAttribute.argtypes = [
        wintypes.HWND, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD]
    _dwmapi.DwmGetWindowAttribute.restype = ctypes.c_long
except Exception:
    _dwmapi = None


try:
    _shell32 = ctypes.windll.shell32
    _shell32.SHQueryUserNotificationState.argtypes = [
        ctypes.POINTER(ctypes.c_int)]
    _shell32.SHQueryUserNotificationState.restype = ctypes.c_long
except Exception:
    _shell32 = None


def _estado_notificacion_windows():
    """Devuelve QUNS_* de Windows (2=BUSY, 3=D3D_FULL_SCREEN, 5=NORMAL)."""
    if not _shell32:
        return 5
    estado = ctypes.c_int(5)
    if _shell32.SHQueryUserNotificationState(ctypes.byref(estado)) == 0:
        return estado.value
    return 5


def en_pantalla_completa():
    """True si Windows indica que hay un juego/app a pantalla completa o presentación."""
    return _estado_notificacion_windows() in (1, 2, 3, 4)


def _esta_oculta_dwm(hwnd):
    if not _dwmapi:
        return False
    cloaked = wintypes.DWORD(0)
    # 14 = DWMWA_CLOAKED
    hr = _dwmapi.DwmGetWindowAttribute(hwnd, 14, ctypes.byref(cloaked),
                                       ctypes.sizeof(cloaked))
    return hr == 0 and cloaked.value != 0


def _info_monitor(hwnd):
    mon = _user32.MonitorFromWindow(hwnd, 2)
    info = _MONITORINFOEX()
    info.cbSize = ctypes.sizeof(_MONITORINFOEX)
    if _user32.GetMonitorInfoW(mon, ctypes.byref(info)):
        return mon, info
    return None, None


def _barras_de_tareas():
    """Devuelve los HWND de las barras de tareas (principal primero)."""
    principal = _user32.FindWindowW("Shell_TrayWnd", None)
    secundarias = []

    def _cb(hwnd, _):
        clase = ctypes.create_unicode_buffer(64)
        _user32.GetClassNameW(hwnd, clase, 64)
        if clase.value == "Shell_SecondaryTrayWnd":
            secundarias.append(hwnd)
        return True

    _user32.EnumWindows(_WNDENUMPROC(_cb), 0)
    resultado = []
    if principal:
        resultado.append(principal)
    resultado.extend(secundarias)
    return resultado


def _hay_pantalla_completa_en(mon, m, ignorar_hwnds=()):
    """True si alguna ventana visible (con o sin foco) cubre todo el monitor."""
    encontrada = [False]

    def _cb(hwnd, _):
        if hwnd in ignorar_hwnds:
            return True
        if not _user32.IsWindowVisible(hwnd) or _user32.IsIconic(hwnd):
            return True
        if _esta_oculta_dwm(hwnd):
            return True
        clase = ctypes.create_unicode_buffer(256)
        _user32.GetClassNameW(hwnd, clase, 256)
        if clase.value in CLASES_ESCRITORIO:
            return True
        if _user32.MonitorFromWindow(hwnd, 2) != mon:
            return True
        rf = wintypes.RECT()
        if _user32.GetWindowRect(hwnd, ctypes.byref(rf)):
            if (rf.left <= m.left and rf.top <= m.top
                    and rf.right >= m.right and rf.bottom >= m.bottom):
                encontrada[0] = True
                return False
        return True

    _user32.EnumWindows(_WNDENUMPROC(_cb), 0)
    return encontrada[0]


def boton_inicio_visible(tray_hwnd, rect_inicio, ignorar_hwnds=()):
    """True solo si la barra y el botón Inicio están realmente visibles
    y no los tapa una ventana o juego a pantalla completa."""
    u = _user32
    if not tray_hwnd or not u.IsWindowVisible(tray_hwnd):
        return False
    mon, info = _info_monitor(tray_hwnd)
    if not info:
        return False
    m = info.rcMonitor

    # 1) Estado global de pantalla completa / juego D3D / presentación
    quns = _estado_notificacion_windows()
    if quns in (1, 2, 3, 4):
        if len(_barras_de_tareas()) <= 1:
            return False
        fg = u.GetForegroundWindow()
        if fg and fg not in ignorar_hwnds and u.MonitorFromWindow(fg, 2) == mon:
            clase_fg = ctypes.create_unicode_buffer(128)
            u.GetClassNameW(fg, clase_fg, 128)
            rf = wintypes.RECT()
            if (clase_fg.value not in CLASES_ESCRITORIO
                    and u.GetWindowRect(fg, ctypes.byref(rf))):
                if (rf.left <= m.left and rf.top <= m.top
                        and rf.right >= m.right and rf.bottom >= m.bottom):
                    return False

    # 2) Barra oculta automáticamente: casi no queda parte dentro del monitor
    rb = wintypes.RECT()
    if u.GetWindowRect(tray_hwnd, ctypes.byref(rb)):
        ancho = min(rb.right, m.right) - max(rb.left, m.left)
        alto = min(rb.bottom, m.bottom) - max(rb.top, m.top)
        if min(ancho, alto) < 8:
            return False

    # 3) Ventana a pantalla completa en ese monitor
    if _hay_pantalla_completa_en(mon, m, ignorar_hwnds):
        return False

    # 4) Comprobar que el punto central del botón Inicio cae dentro del monitor
    # y pertenece a la barra (no está tapado ni fuera de pantalla por cambio de resolución)
    sl, st, sr, sb = rect_inicio
    cx = (sl + sr) // 2
    cy = (st + sb) // 2
    if not (m.left <= cx < m.right and m.top <= cy < m.bottom):
        return False
    hwnd_pt = u.WindowFromPoint(wintypes.POINT(cx, cy))
    if not hwnd_pt:
        return False
    raiz = u.GetAncestor(hwnd_pt, 2)  # GA_ROOT = 2
    if raiz and raiz != tray_hwnd and raiz not in ignorar_hwnds:
        clase = ctypes.create_unicode_buffer(128)
        u.GetClassNameW(raiz, clase, 128)
        if clase.value not in CLASES_INICIO:
            return False
    return True


def barra_de_tareas_visible():
    """False si hay una ventana a pantalla completa en el monitor de la
    barra principal o si la barra está oculta (ocultar automáticamente)."""
    u = _user32
    barra = u.FindWindowW("Shell_TrayWnd", None)
    if not barra:
        return True
    if not u.IsWindowVisible(barra):
        return False
    mon, info = _info_monitor(barra)
    if not info:
        return True
    m = info.rcMonitor

    rb = wintypes.RECT()
    if u.GetWindowRect(barra, ctypes.byref(rb)):
        ancho = min(rb.right, m.right) - max(rb.left, m.left)
        alto = min(rb.bottom, m.bottom) - max(rb.top, m.top)
        if min(ancho, alto) < 8:
            return False

    return not _hay_pantalla_completa_en(mon, m)




class SeguidorInicio(QObject):
    """Vigila dónde está el botón Inicio en todas las pantallas."""
    posiciones = Signal(list)    # lista de (tray_hwnd, (left, top, right, bottom))

    def __init__(self, activo=True):
        super().__init__()
        self._parar = threading.Event()
        self._activo = threading.Event()
        if activo:
            self._activo.set()

    def set_activo(self, activo):
        if activo:
            self._activo.set()
        else:
            self._activo.clear()

    def iniciar(self):
        threading.Thread(target=self._bucle, daemon=True).start()

    def _bucle(self):
        ultimo_error = None
        try:
            with auto.UIAutomationInitializerInThread():
                while not self._parar.is_set():
                    if not self._activo.is_set():
                        self._parar.wait(0.5)
                        continue
                    encontrados = []
                    try:
                        for tray_hwnd in _barras_de_tareas():
                            if not _user32.IsWindowVisible(tray_hwnd):
                                continue
                            barra = auto.ControlFromHandle(tray_hwnd)
                            if not barra:
                                continue
                            boton = barra.ButtonControl(
                                AutomationId="StartButton")
                            if boton.Exists(0.5, 0.1) and not boton.IsOffscreen:
                                r = boton.BoundingRectangle
                                if r.right > r.left and r.bottom > r.top:
                                    encontrados.append(
                                        (int(tray_hwnd),
                                         (int(r.left), int(r.top),
                                          int(r.right), int(r.bottom))))
                        self.posiciones.emit(encontrados)
                    except Exception as e:
                        if repr(e) != ultimo_error:
                            ultimo_error = repr(e)
                            print("Error buscando el botón Inicio:",
                                  ultimo_error)
                    self._parar.wait(1)
        except Exception as e:
            print("El seguimiento del botón Inicio no ha podido arrancar:",
                  repr(e))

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
            self._color = color_nivel(
                d["nivel"], d["nivel_texto"], d.get("umbral_bajo"))
        else:
            self._color = t.bateria
        self._fuente = QFont("Segoe UI")
        self._fuente.setPixelSize(13)
        self._compacto = bool(AJ.get("modo_compacto"))
        ancho_texto = QFontMetrics(self._fuente).horizontalAdvance(texto)
        self._x_texto = 28 if self._compacto else 66
        self.setFixedWidth(self._x_texto + ancho_texto + 2)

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

        # Batería (se omite en modo compacto)
        if not self._compacto:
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
        color_txt = self._color if self._compacto else self._t.texto
        p.setPen(QColor(color_txt))
        p.drawText(QRectF(self._x_texto, 0, self.width() - self._x_texto, alto),
                   Qt.AlignVCenter | Qt.AlignLeft, self._texto)


class Indicador(QWidget):
    _aviso_swp = False

    def __init__(self, lector, al_salir=None):
        super().__init__(None, Qt.FramelessWindowHint
                         | Qt.WindowStaysOnTopHint | Qt.Tool)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self._lector = lector
        self._al_salir = al_salir or QApplication.quit
        self._inicios = []        # lista de (tray_hwnd, (l, t, r, b))
        self._objetivo = None     # (tray_hwnd, rect_inicio) activo
        self._colocando = False
        self._en_menu = False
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
        app = QApplication.instance()
        self._pantallas_conectadas = []
        if app is not None:
            for s in app.screens():
                self._conectar_pantalla(s)
            app.screenAdded.connect(self._conectar_pantalla)

    def _conectar_pantalla(self, pantalla):
        if pantalla not in self._pantallas_conectadas:
            pantalla.geometryChanged.connect(self._al_cambiar_geometria)
            self._pantallas_conectadas.append(pantalla)

    def _al_cambiar_geometria(self, _g=None):
        self.reposicionar()

    # ----- destello -----
    def parpadear(self):
        self._destello = 28          # pulso suave en 28 pasos (~840 ms)
        self._tim_destello.start(30)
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
        self.setUpdatesEnabled(False)
        try:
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
            self._colocando = True
            try:
                self.adjustSize()
            finally:
                self._colocando = False
            self.reposicionar()
            self.update()
        finally:
            self.setUpdatesEnabled(True)

    def mostrar(self, dispositivos):
        if not dispositivos:
            self._poner([self._etiqueta("Sin dispositivos")])
            return
        self._poner([ItemDispositivo(d) for d in dispositivos])

    # ----- posición -----
    def _pantalla_de_hwnd(self, hwnd):
        _, info = _info_monitor(hwnd)
        if info:
            ml, mt = info.rcMonitor.left, info.rcMonitor.top
            mr, mb = info.rcMonitor.right, info.rcMonitor.bottom
            pantallas = QApplication.screens()
            for s in pantallas:
                g = s.geometry()
                if g.left() == ml and g.top() == mt:
                    return s, info
            cx = (ml + mr) // 2
            cy = (mt + mb) // 2
            s = QApplication.screenAt(QPoint(cx, cy))
            if s is not None:
                return s, info
            if pantallas:
                return min(
                    pantallas,
                    key=lambda sc: abs(sc.geometry().left() - ml) + abs(sc.geometry().top() - mt)
                ), info
        return QApplication.primaryScreen(), info

    def pantalla_actual(self):
        if self._objetivo:
            s, _ = self._pantalla_de_hwnd(self._objetivo[0])
            return s
        return QApplication.primaryScreen()

    def _elegir_objetivo(self):
        try:
            ignorar = {int(self.winId())}
        except RuntimeError:
            ignorar = set()
        for tray_hwnd, rect_inicio in self._inicios:
            if boton_inicio_visible(tray_hwnd, rect_inicio, ignorar):
                return (tray_hwnd, rect_inicio)
        return None

    def al_cambiar_inicios(self, inicios):
        if inicios != self._inicios:
            self._inicios = list(inicios)
        self._revisar_visibilidad()

    def reposicionar(self):
        if self._colocando or not self._objetivo:
            return
        self._colocando = True
        try:
            tray_hwnd, rect_inicio = self._objetivo
            pantalla, info = self._pantalla_de_hwnd(tray_hwnd)
            ratio = pantalla.devicePixelRatio()
            rb = wintypes.RECT()
            if info and _user32.GetWindowRect(tray_hwnd, ctypes.byref(rb)):
                alto_barra = rb.bottom - rb.top
                ancho_barra = rb.right - rb.left
                if alto_barra > ancho_barra:
                    alto_fis = int(38 * ratio)
                    x_fis = int(max(info.rcMonitor.left + 8 * ratio,
                                    rb.left + 6 * ratio))
                    y_fis = int(min(info.rcMonitor.bottom - alto_fis - 8 * ratio,
                                    rect_inicio[3] + HUECO * ratio))
                else:
                    alto_fis = max(int(24 * ratio), alto_barra - int(10 * ratio))
                    x_fis = int(rect_inicio[0] - HUECO * ratio - self.width() * ratio)
                    y_fis = int(rb.top + 5 * ratio)
                self.setFixedHeight(max(24, int(alto_fis / ratio)))
                try:
                    # 0x0015 = SWP_NOSIZE | SWP_NOZORDER | SWP_NOACTIVATE
                    _user32.SetWindowPos(
                        int(self.winId()), 0, x_fis, y_fis, 0, 0, 0x0015)
                    return
                except RuntimeError:
                    pass
            g = pantalla.geometry()
            aba = g.bottom()
            arr = aba - 48
            borde_derecho = (g.left() + g.right()) / 2 - 380
            self.setFixedHeight(max(24, int(aba - arr - 10)))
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
        """Muestra el indicador solo si el ajuste está activo y el botón
        Inicio de alguna pantalla es visible."""
        if not AJ.get("mostrar_indicador"):
            if self._timer.isActive():
                self._timer.stop()
            if self.isVisible():
                self.hide()
            return False
        if not self._timer.isActive() and not self._cerrando:
            self._timer.start(250)
        if self._en_menu or QApplication.activePopupWidget() is not None:
            return self.isVisible()
        objetivo = self._elegir_objetivo()
        if objetivo is None:
            if self.isVisible():
                self.hide()
            return False
        cambio = objetivo != self._objetivo
        self._objetivo = objetivo
        if cambio:
            self.reposicionar()
        if not self.isVisible():
            self.reposicionar()
            self.show()
        return self.isVisible()

    def _encima_de_barra(self, my_hwnd, tray_hwnd):
        """True si my_hwnd ya está por encima de tray_hwnd en el orden Z."""
        cur = _user32.GetWindow(tray_hwnd, 3)  # 3 = GW_HWNDPREV
        pasos = 0
        while cur and pasos < 30:
            if cur == my_hwnd:
                return True
            cur = _user32.GetWindow(cur, 3)
            pasos += 1
        return False

    def _al_frente(self):
        if self._cerrando or self._en_menu:
            return
        if QApplication.activePopupWidget() is not None:
            return
        try:
            if not self._revisar_visibilidad():
                return
            my_hwnd = int(self.winId())
            if self._objetivo and self._encima_de_barra(my_hwnd, self._objetivo[0]):
                return
            # -1 = HWND_TOPMOST; 0x13 = NOMOVE | NOSIZE | NOACTIVATE
            ok = _user32.SetWindowPos(my_hwnd, HWND_TOPMOST,
                                      0, 0, 0, 0, 0x13)
        except RuntimeError:        # la ventana ya se ha destruido
            return
        if not ok and not self._aviso_swp:
            self._aviso_swp = True
            print("SetWindowPos ha fallado, error:", ctypes.GetLastError())

    def _instalar_hook(self):
        def callback(hook, evento, hwnd, id_obj, id_hijo, hilo, tiempo):
            if self._cerrando or not AJ.get("mostrar_indicador"):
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
        app = QApplication.instance()
        if app is not None:
            try:
                app.screenAdded.disconnect(self._conectar_pantalla)
            except (RuntimeError, TypeError):
                pass
        for s in self._pantallas_conectadas:
            try:
                s.geometryChanged.disconnect(self._al_cambiar_geometria)
            except (RuntimeError, TypeError):
                pass
        self._pantallas_conectadas.clear()
        if self._hook:
            _user32.UnhookWinEvent.argtypes = [wintypes.HANDLE]
            _user32.UnhookWinEvent.restype = wintypes.BOOL
            _user32.UnhookWinEvent(self._hook)
            self._hook = None

    # ----- aspecto y menú -----
    def paintEvent(self, _):
        import math
        intensidad = 0.0
        if self._destello > 0:
            intensidad = 0.5 - 0.5 * math.cos(self._destello * math.pi / 7.0)
        pintar_fondo(self, total=True, destello=intensidad)

    def contextMenuEvent(self, e):
        menu = aplicar_estilo_menu(QMenu(self))
        menu.addAction("Actualizar ahora", self._lector.actualizar_ya)
        menu.addSeparator()
        menu.addAction("Salir", self._al_salir)
        self._en_menu = True
        try:
            menu.raise_()
            menu.exec(e.globalPos())
        finally:
            self._en_menu = False


def main():
    app = QApplication(sys.argv)
    lector = Lector()
    seguidor = SeguidorInicio()
    ventana = Indicador(lector)
    lector.nuevos.connect(ventana.mostrar)
    seguidor.posiciones.connect(ventana.al_cambiar_inicios)
    app.aboutToQuit.connect(lector.parar)
    app.aboutToQuit.connect(seguidor.parar)
    lector.iniciar()
    seguidor.iniciar()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()