import ctypes
from ctypes import wintypes
import hashlib
import math
import os
import shutil
import sys
import tempfile
import threading
import time
import urllib.request
import winsound

import shiboken6
from PySide6.QtCore import (QAbstractNativeEventFilter, QEasingCurve, QObject,
                            QPointF, QPropertyAnimation, QRectF, Qt, QTimer,
                            Signal, Slot)
from PySide6.QtGui import (QColor, QCursor, QFont, QPainter, QPainterPath,
                           QPen, QPolygonF)
from PySide6.QtWidgets import (QAbstractButton, QApplication, QButtonGroup,
                               QFrame, QHBoxLayout, QInputDialog, QLabel,
                               QMenu, QMessageBox, QPushButton, QScrollArea,
                               QSizePolicy, QSlider, QSystemTrayIcon,
                               QVBoxLayout, QWidget)

from ajustes import AJ, inicio_activado, poner_inicio, sincronizar_inicio
from bandeja import Bandeja, Lector
from bateria_core import buscar_headsetcontrol
from iconos import ICONOS_DISPONIBLES, dibujar_icono, dibujar_logo, tipo_icono
from indicador import (ALERTA, FRACCION_NIVELES, VERDE_CARGA, Indicador,
                       ItemDispositivo, SeguidorInicio, en_pantalla_completa,
                       texto_y_color)
from temas import (ACENTOS, ESTILOS, PALETA_NIVELES, TEMAS,
                   aplicar_desenfoque_win11, aplicar_estilo_dialogo,
                   aplicar_estilo_menu, pintar_fondo, tema)


ANCHO_PANEL = 400
MARGEN_SCROLL = 12            # hueco fijo a la derecha para la barra de scroll
ANCHO_TARJETA = 270
ANCHO_AVISO = 295
SEGUNDOS_AVISO = 8


# ---------- Textos y utilidades ----------
def conexion(d):
    """Tipo de conexión, deducido de la fuente de datos."""
    if d["estado"] == "Por cable":
        return "Cable"
    if d["tipo"] == "auriculares":
        return "2.4 GHz"
    if d["tipo"] == "bluetooth":
        return "Bluetooth"
    if d["tipo"] == "sistema":
        return "Interna"
    return ""


def subtitulo_html(d, con_valor=True):
    """Subtítulo con el valor delante (opcional) y 'Cargando' en verde."""
    texto, color = texto_y_color(d)
    partes = []
    if con_valor and d["estado"] != "Cargando" and (d["nivel"] is not None or d["nivel_texto"]):
        partes.append(f'<span style="color:{color};">{texto}</span>')
    if d["estado"] == "Cargando":
        if con_valor:
            partes.append(f'<span style="color:{VERDE_CARGA};">⚡ Cargando</span>')
    else:
        partes.append(d["estado"])
    c = conexion(d)
    if c and c != d["estado"]:
        partes.append(c)
    uc = d.get("ultima_carga")
    if uc:
        partes.append(f"carga {uc}")
    return " · ".join(partes)


def fraccion(d):
    if d["nivel"] is not None:
        return d["nivel"] / 100
    return FRACCION_NIVELES.get(d["nivel_texto"])


def css_titulo(t, px=14):
    return (f"color: {t.texto}; font-size: {px}px; font-weight: bold;"
            "background: transparent;")


def css_suave(t, px=12):
    return f"color: {t.suave}; font-size: {px}px; background: transparent;"


def css_slider(t):
    return (f"QSlider::groove:horizontal {{ height: 4px; background: {t.ranura};"
            " border-radius: 2px; }"
            f"QSlider::sub-page:horizontal {{ background: {t.acento};"
            " border-radius: 2px; }"
            "QSlider::handle:horizontal { background: white; width: 14px;"
            " height: 14px; margin: -5px 0; border-radius: 7px; }")


def css_scroll(t):
    return ("QScrollArea { background: transparent; border: none; }"
            "QScrollArea > QWidget > QWidget { background: transparent; }"
            "QScrollBar:vertical { background: transparent; width: 8px;"
            " margin: 2px 0; }"
            f"QScrollBar::handle:vertical {{ background: {t.ranura};"
            " border-radius: 4px; min-height: 30px; }"
            f"QScrollBar::handle:vertical:hover {{ background: {t.suave}; }}"
            "QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical"
            " { height: 0px; }"
            "QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical"
            " { background: transparent; }")


# ---------- Piezas dibujadas ----------
class CuadroIcono(QWidget):
    def __init__(self, tipo, conectado, lado):
        super().__init__()
        t = tema()
        self.setFixedSize(lado, lado)
        self._tipo = tipo
        self._fondo = t.cuadro
        self._color = t.acento if conectado else t.apagado

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(self._fondo))
        p.drawRoundedRect(self.rect(), 8, 8)
        lado = self.width()
        p.translate(lado * 0.18, lado * 0.18)
        escala = lado * 0.64 / 100
        p.scale(escala, escala)
        dibujar_icono(p, self._tipo, self._color)


def cuadro_icono(d, lado):
    return CuadroIcono(tipo_icono(d), d.get("conectado", True), lado)

class LogoApp(QWidget):
    """Logo de la app, con los colores del tema."""

    def __init__(self, lado):
        super().__init__()
        self.setFixedSize(lado, lado)

    def paintEvent(self, _):
        t = tema()
        p = QPainter(self)
        p.scale(self.width() / 100, self.height() / 100)
        dibujar_logo(p, acento=t.acento, fondo=t.cuadro)

class IconoBateria(QWidget):
    def __init__(self, relleno, color, carga=False):
        super().__init__()
        self.setFixedSize(30, 14)
        self._relleno = relleno
        self._color = color
        self._carga = carga
        self._borde = VERDE_CARGA if carga else tema().bateria
        self._fase = 0.0
        if carga:
            self._tim = QTimer(self)
            self._tim.setInterval(80)
            self._tim.timeout.connect(self._latir)
            self._tim.start()

    def _latir(self):
        self._fase = (self._fase + 0.25) % (2 * math.pi)
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(QColor(self._borde), 1.4))
        p.drawRoundedRect(QRectF(1, 1, 24, 12), 3, 3)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(self._borde))
        p.drawRoundedRect(QRectF(26, 4.5, 3, 5), 1, 1)
        relleno = self._relleno
        if self._carga and relleno is None:
            relleno = 1.0
        if relleno is not None:
            col = QColor(self._color)
            if self._carga:
                col.setAlphaF(0.68 + 0.32 * (0.5 + 0.5 * math.sin(self._fase)))
            p.setBrush(col)
            p.drawRoundedRect(QRectF(3, 3, max(2.0, 20 * relleno), 8),
                              1.5, 1.5)
        if self._carga:
            p.setBrush(QColor("#FFFFFF"))
            p.drawPolygon(QPolygonF([QPointF(15, 3), QPointF(10, 7.6),
                                     QPointF(12.8, 7.6), QPointF(11, 11),
                                     QPointF(16.5, 6.4), QPointF(13.7, 6.4)]))


class OjoVisible(QWidget):
    """Ojo para mostrar u ocultar un dispositivo en el indicador de la barra."""

    def __init__(self, clave):
        super().__init__()
        self._clave = clave
        self.setFixedSize(26, 26)
        self.setCursor(Qt.PointingHandCursor)
        self.setToolTip("Mostrar u ocultar en el indicador de la barra de tareas")

    def _oculto(self):
        return self._clave in AJ.get("ocultos")

    def paintEvent(self, _):
        t = tema()
        oculto = self._oculto()
        color = QColor(t.apagado if oculto else t.suave)
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        lapiz = QPen(color, 1.8)
        lapiz.setCapStyle(Qt.RoundCap)
        p.setPen(lapiz)
        p.setBrush(Qt.NoBrush)
        ojo = QPainterPath()
        ojo.moveTo(4, 13)
        ojo.quadTo(13, 4, 22, 13)
        ojo.quadTo(13, 22, 4, 13)
        p.drawPath(ojo)
        p.setBrush(color)
        p.drawEllipse(QPointF(13, 13), 2.6, 2.6)
        if oculto:
            p.drawLine(QPointF(5, 21), QPointF(21, 5))

    def mouseReleaseEvent(self, e):
        if e.button() != Qt.LeftButton:
            return
        ocultos = list(AJ.get("ocultos"))
        if self._clave in ocultos:
            ocultos.remove(self._clave)
        else:
            ocultos.append(self._clave)
        AJ.set("ocultos", ocultos)
        self.update()


class Interruptor(QAbstractButton):
    def __init__(self, valor=False):
        super().__init__()
        t = tema()
        self._on = t.acento
        self._off = t.ranura
        self.setCheckable(True)
        self.setChecked(valor)
        self.setFixedSize(46, 24)
        self.setCursor(Qt.PointingHandCursor)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(self._on if self.isChecked() else self._off))
        p.drawRoundedRect(self.rect(), 12, 12)
        p.setBrush(QColor("#FFFFFF"))
        x = self.width() - 21 if self.isChecked() else 3
        p.drawEllipse(QRectF(x, 3, 18, 18))


def boton_icono(simbolo, accion):
    t = tema()
    b = QPushButton(simbolo)
    b.setFixedSize(30, 30)
    b.setCursor(Qt.PointingHandCursor)
    b.setStyleSheet(
        f"QPushButton {{ color: {t.texto}; background: transparent;"
        " border: none; border-radius: 15px; font-size: 15px; }"
        f"QPushButton:hover {{ background: {t.hover}; }}")
    b.clicked.connect(lambda _=False: accion())
    return b


def vaciar(layout):
    while layout.count():
        w = layout.takeAt(0).widget()
        if w:
            w.deleteLater()


def _animar_entrada(widget, duracion=140):
    anim = getattr(widget, "_anim_entrada", None)
    if anim is not None:
        anim.stop()
    if widget.isVisible() and widget.windowOpacity() > 0.9:
        widget.setWindowOpacity(1.0)
        return
    widget.setWindowOpacity(0.0)
    widget.show()
    anim = QPropertyAnimation(widget, b"windowOpacity", widget)
    anim.setDuration(duracion)
    anim.setStartValue(0.0)
    anim.setEndValue(1.0)
    anim.setEasingCurve(QEasingCurve.OutCubic)
    widget._anim_entrada = anim
    anim.start()


# ---------- Controles de la pestaña General y Diseño ----------
def fila_ajuste(titulo, descripcion, control):
    """Título y descripción a la izquierda, control a la derecha."""
    t = tema()
    marco = QFrame()
    marco.setObjectName("ajuste")
    marco.setStyleSheet(f"#ajuste {{ background: {t.fila}; border-radius: 8px; }}")
    caja = QHBoxLayout(marco)
    caja.setContentsMargins(14, 12, 14, 12)
    caja.setSpacing(12)
    textos = QVBoxLayout()
    textos.setSpacing(2)
    tit = QLabel(titulo)
    tit.setStyleSheet(css_titulo(t))
    des = QLabel(descripcion)
    des.setWordWrap(True)
    des.setStyleSheet(css_suave(t))
    textos.addWidget(tit)
    textos.addWidget(des)
    caja.addLayout(textos, 1)
    caja.addWidget(control, 0, Qt.AlignVCenter)
    return marco


def bloque_ajuste(titulo, descripcion, control):
    """Título y descripción arriba, control debajo a todo el ancho."""
    t = tema()
    marco = QFrame()
    marco.setObjectName("ajuste")
    marco.setStyleSheet(f"#ajuste {{ background: {t.fila}; border-radius: 8px; }}")
    caja = QVBoxLayout(marco)
    caja.setContentsMargins(14, 12, 14, 12)
    caja.setSpacing(6)
    tit = QLabel(titulo)
    tit.setStyleSheet(css_titulo(t))
    des = QLabel(descripcion)
    des.setWordWrap(True)
    des.setStyleSheet(css_suave(t))
    caja.addWidget(tit)
    caja.addWidget(des)
    caja.addWidget(control)
    return marco


class Deslizador(QSlider):
    """Deslizador que no captura la rueda del ratón: deja que haga scroll."""

    def wheelEvent(self, e):
        e.ignore()


def control_umbral():
    t = tema()
    cont = QWidget()
    lay = QHBoxLayout(cont)
    lay.setContentsMargins(0, 0, 0, 0)
    lay.setSpacing(8)
    s = Deslizador(Qt.Horizontal)
    s.setRange(5, 50)
    s.setValue(AJ.get("umbral_bajo"))
    s.setFixedWidth(120)
    s.setStyleSheet(css_slider(t))
    etiqueta = QLabel(f"{s.value()} %")
    etiqueta.setFixedWidth(40)
    etiqueta.setStyleSheet(css_titulo(t, 13))

    def cambiar(v):
        etiqueta.setText(f"{v} %")
        AJ.set("umbral_bajo", v)

    s.valueChanged.connect(cambiar)
    lay.addWidget(s)
    lay.addWidget(etiqueta)
    return cont


def control_opacidad():
    t = tema()
    cont = QWidget()
    lay = QHBoxLayout(cont)
    lay.setContentsMargins(0, 0, 0, 0)
    lay.setSpacing(10)
    s = Deslizador(Qt.Horizontal)
    s.setRange(30, 100)
    s.setValue(int(AJ.get("opacidad")))
    s.setStyleSheet(css_slider(t))
    etiqueta = QLabel(f"{s.value()} %")
    etiqueta.setFixedWidth(44)
    etiqueta.setStyleSheet(css_titulo(t, 13))

    def cambiar(v):
        etiqueta.setText(f"{v} %")
        AJ.set("opacidad", v)

    s.valueChanged.connect(cambiar)
    lay.addWidget(s, 1)
    lay.addWidget(etiqueta)
    return cont


class Segmentado(QWidget):
    """Fila de botones de los que solo uno está elegido."""

    def __init__(self, opciones, actual, al_elegir):
        super().__init__()
        t = tema()
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)
        estilo = (
            f"QPushButton {{ color: {t.suave}; background: {t.tabs};"
            " border: 1.5px solid transparent; border-radius: 8px;"
            " padding: 7px 8px; font-size: 13px; }"
            f"QPushButton:hover {{ background: {t.hover}; }}"
            f'QPushButton[sel="true"] {{ color: {t.texto};'
            f" background: {t.pestana_activa}; border: 1.5px solid {t.acento}; }}")
        for clave, texto in opciones:
            b = QPushButton(texto)
            b.setProperty("sel", "true" if clave == actual else "false")
            b.setCursor(Qt.PointingHandCursor)
            b.setStyleSheet(estilo)
            b.clicked.connect(lambda _=False, c=clave: al_elegir(c))
            lay.addWidget(b, 1)


def selector_acento():
    t = tema()
    cont = QWidget()
    lay = QHBoxLayout(cont)
    lay.setContentsMargins(0, 0, 0, 0)
    lay.setSpacing(10)
    actual = AJ.get("acento").lower()
    for nombre, hexa in ACENTOS:
        b = QPushButton()
        b.setFixedSize(30, 30)
        b.setToolTip(nombre)
        b.setCursor(Qt.PointingHandCursor)
        borde = f"3px solid {t.texto}" if hexa.lower() == actual \
            else "3px solid transparent"
        b.setStyleSheet(f"QPushButton {{ background: {hexa};"
                        f" border: {borde}; border-radius: 15px; }}")
        b.clicked.connect(lambda _=False, h=hexa: AJ.set("acento", h))
        lay.addWidget(b)
    lay.addStretch(1)
    return cont


class BateriaColor(QWidget):
    """Batería de muestra de un nivel; al hacer clic cambia su color."""

    def __init__(self, clave, nombre, relleno):
        super().__init__()
        self._clave = clave
        self._nombre = nombre
        self._relleno = relleno
        self.setFixedSize(60, 52)
        self.setCursor(Qt.PointingHandCursor)
        self.setToolTip("Clic para cambiar el color")

    def paintEvent(self, _):
        t = tema()
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(QColor(t.bateria), 1.6))
        p.drawRoundedRect(QRectF(6, 6, 42, 20), 5, 5)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(t.bateria))
        p.drawRoundedRect(QRectF(49, 12, 4, 8), 1.5, 1.5)
        p.setBrush(QColor(AJ.get(self._clave)))
        p.drawRoundedRect(QRectF(9, 9, max(4.0, 36 * self._relleno), 14), 3, 3)
        fuente = QFont("Segoe UI")
        fuente.setPixelSize(12)
        p.setFont(fuente)
        p.setPen(QColor(t.suave))
        p.drawText(QRectF(0, 30, 60, 20), Qt.AlignCenter, self._nombre)

    def mouseReleaseEvent(self, e):
        if e.button() != Qt.LeftButton:
            return
        actual = AJ.get(self._clave).lower()
        paleta = [c.lower() for c in PALETA_NIVELES]
        i = paleta.index(actual) if actual in paleta else -1
        AJ.set(self._clave, PALETA_NIVELES[(i + 1) % len(PALETA_NIVELES)])


def selector_niveles():
    cont = QWidget()
    lay = QHBoxLayout(cont)
    lay.setContentsMargins(0, 0, 0, 0)
    lay.setSpacing(18)
    for clave, nombre, relleno in (("color_alta", "Alta", 0.95),
                                   ("color_media", "Media", 0.55),
                                   ("color_baja", "Baja", 0.2)):
        lay.addWidget(BateriaColor(clave, nombre, relleno))
    lay.addStretch(1)
    return cont

# ---------- Descarga del instalador de HeadsetControl ----------
URL_HEADSETCONTROL = ("https://github.com/Sapd/HeadsetControl/releases/download/"
                      "4.3.0/headsetcontrol-windows-x86_64-setup.exe")
SHA256_HEADSETCONTROL = (
    "64b596827dfa5e023d356b525a51a8c97b094b8b13b6abbb72b74c59f7485611")


class DescargaHC(QObject):
    """Descarga el instalador oficial de HeadsetControl en un hilo aparte."""
    listo = Signal(str)
    error = Signal(str)

    def iniciar(self):
        threading.Thread(target=self._trabajo, daemon=True).start()

    def _trabajo(self):
        destino = os.path.join(tempfile.gettempdir(),
                               "headsetcontrol-windows-x86_64-setup.exe")
        try:
            with urllib.request.urlopen(URL_HEADSETCONTROL, timeout=30) as r:
                with open(destino, "wb") as f:
                    shutil.copyfileobj(r, f)
            with open(destino, "rb") as f:
                datos = f.read()
            if len(datos) < 100000 or datos[:2] != b"MZ":
                raise ValueError("el archivo descargado no parece un instalador")
            pe_offset = int.from_bytes(datos[60:64], "little")
            if datos[pe_offset:pe_offset + 4] != b"PE\x00\x00":
                raise ValueError("el archivo descargado no es un ejecutable PE válido")
            digest = hashlib.sha256(datos).hexdigest()
            if digest != SHA256_HEADSETCONTROL:
                raise ValueError("la firma SHA-256 del instalador no coincide")
            self.listo.emit(destino)
        except Exception as e:
            self.error.emit(str(e))

# ---------- Efecto y sonido al conectar o retirar ----------
class Eventos(QObject):
    probar = Signal()
    probar_aviso = Signal()


EV = Eventos()
EFECTOS = (("ninguno", "Ninguno"), ("parpadeo", "Parpadeo"))


def reproducir(tipo):
    """Sonido de Windows al conectar o retirar un dispositivo."""
    alias = "DeviceConnect" if tipo == "conectado" else "DeviceDisconnect"
    try:
        winsound.PlaySound(alias, winsound.SND_ALIAS | winsound.SND_ASYNC)
    except Exception:
        try:
            winsound.MessageBeep()
        except Exception:
            pass


def control_efecto():
    t = tema()
    cont = QWidget()
    lay = QHBoxLayout(cont)
    lay.setContentsMargins(0, 0, 0, 0)
    lay.setSpacing(8)
    lay.addWidget(Segmentado(EFECTOS, AJ.get("efecto"),
                             lambda v: AJ.set("efecto", v)), 1)
    b = QPushButton("Probar")
    b.setCursor(Qt.PointingHandCursor)
    b.setStyleSheet(
        f"QPushButton {{ color: {t.texto}; background: {t.tabs};"
        " border: 1.5px solid transparent; border-radius: 8px;"
        " padding: 6px 9px; font-size: 12px; }"
        f"QPushButton:hover {{ background: {t.hover}; }}")
    b.clicked.connect(lambda _=False: EV.probar.emit())
    lay.addWidget(b)
    b2 = QPushButton("Probar aviso")
    b2.setCursor(Qt.PointingHandCursor)
    b2.setStyleSheet(b.styleSheet())
    b2.clicked.connect(lambda _=False: EV.probar_aviso.emit())
    lay.addWidget(b2)
    return cont


class VistaPreviaIndicador(QWidget):
    """Muestra en vivo cómo queda el indicador de la barra de tareas."""

    def __init__(self):
        super().__init__()
        self.setFixedHeight(38)
        lay = QHBoxLayout(self)
        margen = 18 if tema().estilo == "capsula" else 12
        lay.setContentsMargins(margen, 0, margen, 0)
        lay.setSpacing(14)
        muestras = [
            {"nombre": "Auriculares", "tipo": "auriculares", "nivel": 82,
             "nivel_texto": None, "estado": "En uso"},
            {"nombre": "Logitech Mouse", "tipo": "bluetooth", "nivel": 15,
             "nivel_texto": None, "estado": "Conectado"},
        ]
        for m in muestras:
            lay.addWidget(ItemDispositivo(m))

    def paintEvent(self, _):
        pintar_fondo(self, total=True)


# ---------- Aviso propio ----------
class IconoAviso(QWidget):
    def __init__(self, tipo="aviso"):
        super().__init__()
        self._tipo = tipo            # aviso | conectado | retirado
        self.setFixedSize(40, 40)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        if self._tipo == "aviso":
            lapiz = QPen(QColor(ALERTA), 5)
            lapiz.setJoinStyle(Qt.RoundJoin)
            p.setPen(lapiz)
            p.setBrush(QColor(ALERTA))
            p.drawPolygon(QPolygonF([QPointF(20, 6), QPointF(36, 34),
                                     QPointF(4, 34)]))
            fuente = QFont("Segoe UI")
            fuente.setBold(True)
            fuente.setPixelSize(18)
            p.setFont(fuente)
            p.setPen(QColor("#1F1F1F"))
            p.drawText(QRectF(0, 14, 40, 22), Qt.AlignCenter, "!")
            return
        color = VERDE_CARGA if self._tipo == "conectado" else "#8A8F98"
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(color))
        p.drawEllipse(QRectF(4, 4, 32, 32))
        lapiz = QPen(QColor("#FFFFFF"), 4)
        lapiz.setCapStyle(Qt.RoundCap)
        p.setPen(lapiz)
        if self._tipo == "conectado":
            p.drawLine(QPointF(12, 21), QPointF(18, 27))
            p.drawLine(QPointF(18, 27), QPointF(29, 14))
        else:
            p.drawLine(QPointF(13, 13), QPointF(27, 27))
            p.drawLine(QPointF(27, 13), QPointF(13, 27))


class Aviso(QWidget):
    """Aviso propio: aparece abajo a la derecha y se cierra solo."""

    def __init__(self):
        super().__init__(None, Qt.Tool | Qt.FramelessWindowHint
                         | Qt.WindowStaysOnTopHint | Qt.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setFixedWidth(ANCHO_AVISO)
        self._raiz = QVBoxLayout(self)
        self._raiz.setContentsMargins(0, 0, 0, 0)
        self._contenido = None

        self._temporizador = QTimer(self)
        self._temporizador.setSingleShot(True)
        self._temporizador.setInterval(SEGUNDOS_AVISO * 1000)
        self._temporizador.timeout.connect(self.hide)

    def _crear_contenido(self, titulo, texto, tipo):
        t = tema()
        w = QWidget()
        raiz = QVBoxLayout(w)
        raiz.setContentsMargins(14, 8, 10, 14)
        raiz.setSpacing(4)

        cab = QHBoxLayout()
        app = QLabel("🔋  Batería de periféricos")
        app.setStyleSheet(css_suave(t))
        cab.addWidget(app, 1)
        cab.addWidget(boton_icono("✕", self.hide))
        raiz.addLayout(cab)

        fila = QHBoxLayout()
        fila.setSpacing(12)
        fila.addWidget(IconoAviso(tipo))
        textos = QVBoxLayout()
        textos.setSpacing(2)
        tit = QLabel(titulo)
        tit.setStyleSheet(css_titulo(t, 15))
        des = QLabel(texto)
        des.setWordWrap(True)
        des.setStyleSheet(css_suave(t, 13))
        textos.addWidget(tit)
        textos.addWidget(des)
        fila.addLayout(textos, 1)
        raiz.addLayout(fila)
        return w

    def _colocar(self, pantalla):
        g = pantalla.availableGeometry()
        self.move(int(g.right() - self.width() - 16),
                  int(g.bottom() - self.height() - 12))

    def mostrar(self, titulo, texto, tipo="aviso", pantalla=None):
        if self._contenido is not None:
            self._raiz.removeWidget(self._contenido)
            self._contenido.setParent(None)
            self._contenido.deleteLater()
        self._contenido = self._crear_contenido(titulo, texto, tipo)
        self._raiz.addWidget(self._contenido)
        self._raiz.invalidate()
        self._raiz.activate()
        h = self._raiz.totalHeightForWidth(ANCHO_AVISO)
        if h <= 0:
            h = self._raiz.sizeHint().height()
        if h > 0:
            self.setFixedHeight(int(h))
        pantalla = pantalla or QApplication.primaryScreen()
        self._colocar(pantalla)
        _animar_entrada(self)
        QTimer.singleShot(0, lambda p=pantalla: self._colocar(p))
        self._temporizador.start()

    def mouseReleaseEvent(self, e):
        self.hide()

    def paintEvent(self, _):
        pintar_fondo(self)


# ---------- Tarjeta al pasar el ratón ----------
class Tarjeta(QWidget):
    """Tarjeta que sale al pasar el ratón por el indicador de la barra."""

    def __init__(self):
        super().__init__(None, Qt.ToolTip | Qt.FramelessWindowHint
                         | Qt.WindowStaysOnTopHint | Qt.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setFixedWidth(ANCHO_TARJETA)
        raiz_t = QVBoxLayout(self)
        raiz_t.setContentsMargins(8, 8, 8, 8)
        raiz_t.setSpacing(0)
        cont_t = QWidget()
        self._lista = QVBoxLayout(cont_t)
        self._lista.setContentsMargins(4, 2, 6, 2)
        self._lista.setSpacing(8)
        self._scroll_t = QScrollArea()
        self._scroll_t.setWidgetResizable(True)
        self._scroll_t.setFrameShape(QFrame.NoFrame)
        self._scroll_t.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._scroll_t.viewport().setAutoFillBackground(False)
        self._scroll_t.setStyleSheet(css_scroll(tema()))
        self._scroll_t.setWidget(cont_t)
        raiz_t.addWidget(self._scroll_t)
        self._hay = False

    def actualizar(self, dispositivos):
        t = tema()
        vaciar(self._lista)
        self._hay = bool(dispositivos)
        for d in dispositivos:
            fila = QHBoxLayout()
            fila.setSpacing(10)
            fila.addWidget(cuadro_icono(d, 38))
            textos = QVBoxLayout()
            textos.setSpacing(1)
            nombre = QLabel(d["nombre"])
            nombre.setToolTip(d["nombre"])
            nombre.setStyleSheet(css_titulo(t))
            sub = QLabel(subtitulo_html(d))
            sub.setTextFormat(Qt.RichText)
            sub.setStyleSheet(css_suave(t))
            textos.addWidget(nombre)
            textos.addWidget(sub)
            fila.addLayout(textos, 1)
            contenedor = QWidget()
            contenedor.setLayout(fila)
            self._lista.addWidget(contenedor)
        if self.isVisible():
            self._ajustar_tarjeta()

    def _ajustar_tarjeta(self):
        self._lista.activate()
        h = self._lista.sizeHint().height()
        self._scroll_t.setFixedHeight(max(44, min(int(h), 240)))
        self.adjustSize()

    def mostrar_sobre(self, ventana):
        if not self._hay:
            return
        self._ajustar_tarjeta()
        pantalla = (ventana.pantalla_actual()
                    if hasattr(ventana, "pantalla_actual")
                    else QApplication.primaryScreen())
        g = pantalla.geometry()
        x = ventana.x() + ventana.width() // 2 - self.width() // 2
        x = max(g.left() + 8, min(x, g.right() - self.width() - 8))
        self.move(int(x), int(ventana.y() - self.height() - 8))
        _animar_entrada(self, 110)

    def paintEvent(self, _):
        pintar_fondo(self)


# ---------- Panel con pestañas ----------
class Panel(QWidget):
    """Panel de tamaño fijo con pestañas y scroll. Se cierra al hacer clic fuera."""
    cerrado = Signal()

    def __init__(self, lector, al_salir=None):
        super().__init__(None, Qt.Popup | Qt.FramelessWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setFixedWidth(ANCHO_PANEL)
        self._lector = lector
        self._al_salir = al_salir or QApplication.quit
        self._x = None
        self._y_arriba = False
        self._pantalla_abierta = None
        self._cerrado = 0.0
        self._desc_abierto = True
        self._n_desc = 0
        self._ultimo = None
        self._grupo = None
        self._scroll = None
        self._hc_estado = ""          # "", descargando, instalador, error
        self._hc_error = ""
        self._hc_ruta = None
        self._descarga = None
        self._sondeos = 0
        self._ultima_lectura = None
        self._refrescando = False
        self._tim_hc = QTimer(self)
        self._tim_hc.timeout.connect(self._sondear_hc)
        self._tim_rel = QTimer(self)
        self._tim_rel.setInterval(1000)
        self._tim_rel.timeout.connect(self._actualizar_subtitulo)
        self._construir(0)

    # ----- construcción (se repite al cambiar el tema) -----
    def _construir(self, pestana):
        t = tema()
        raiz = QVBoxLayout(self)
        raiz.setContentsMargins(16, 14, 16, 14)
        raiz.setSpacing(12)

        # Cabecera
        cab = QHBoxLayout()
        cab.setSpacing(10)
        cab.addWidget(LogoApp(40))
        textos = QVBoxLayout()
        textos.setSpacing(0)
        titulo = QLabel("Batería de periféricos")
        titulo.setStyleSheet(css_titulo(t, 16))
        self._sub = QLabel("Leyendo…")
        self._sub.setStyleSheet(css_suave(t))
        textos.addWidget(titulo)
        textos.addWidget(self._sub)
        cab.addLayout(textos, 1)
        self._btn_refrescar = boton_icono("⟳", self._refrescar_manual)
        cab.addWidget(self._btn_refrescar)
        cab.addWidget(boton_icono("✕", self.hide))
        raiz.addLayout(cab)

        # Barra de pestañas
        marco_tabs = QFrame()
        marco_tabs.setObjectName("tabs")
        marco_tabs.setStyleSheet(
            f"#tabs {{ background: {t.tabs}; border: 1px solid {t.tabs_borde};"
            " border-radius: 10px; }")
        caja_tabs = QHBoxLayout(marco_tabs)
        caja_tabs.setContentsMargins(4, 4, 4, 4)
        caja_tabs.setSpacing(4)
        self._grupo = QButtonGroup(self)
        self._grupo.setExclusive(True)
        for i, nombre in enumerate(("Dispositivos", "General", "Diseño")):
            b = QPushButton(nombre)
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            b.setStyleSheet(
                f"QPushButton {{ color: {t.suave}; background: transparent;"
                " border: 1.5px solid transparent; border-radius: 8px;"
                " padding: 7px 10px; font-size: 13px; }"
                f"QPushButton:hover {{ background: {t.hover}; }}"
                f"QPushButton:checked {{ color: {t.texto};"
                f" background: {t.pestana_activa};"
                f" border: 1.5px solid {t.acento}; }}")
            self._grupo.addButton(b, i)
            caja_tabs.addWidget(b, 1)
        self._grupo.idClicked.connect(self._cambiar_pestana)
        raiz.addWidget(marco_tabs)

        # Vista previa fija arriba (solo visible en la pestaña Diseño)
        cont_prev = QWidget()
        lay_prev = QHBoxLayout(cont_prev)
        lay_prev.setContentsMargins(0, 0, 0, 0)
        lay_prev.addStretch(1)
        lay_prev.addWidget(VistaPreviaIndicador())
        lay_prev.addStretch(1)
        self._marco_prev = bloque_ajuste(
            "Vista previa",
            "Así se verá el indicador en tu barra de tareas.",
            cont_prev)
        self._marco_prev.setVisible(pestana == 2)
        raiz.addWidget(self._marco_prev)

        # Páginas: solo se ve una, dentro de una zona con scroll de altura fija.
        self._paginas = [self._crear_dispositivos(t), self._crear_general(t),
                         self._crear_diseno(t)]
        contenido = QWidget()
        lay_cont = QVBoxLayout(contenido)
        lay_cont.setContentsMargins(0, 0, MARGEN_SCROLL, 0)
        lay_cont.setSpacing(0)
        for pagina in self._paginas:
            lay_cont.addWidget(pagina)
        lay_cont.addStretch(1)
        self._scroll = QScrollArea()
        self._scroll.setWidgetResizable(True)
        self._scroll.setFrameShape(QFrame.NoFrame)
        self._scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._scroll.viewport().setAutoFillBackground(False)
        self._scroll.setStyleSheet(css_scroll(t))
        self._scroll.setWidget(contenido)
        raiz.addWidget(self._scroll)

        # Pie
        salir = QPushButton("Salir de la aplicación")
        salir.setCursor(Qt.PointingHandCursor)
        salir.setStyleSheet(
            f"QPushButton {{ color: {t.suave}; background: transparent;"
            " border: none; padding: 4px 0; text-align: left; }"
            f"QPushButton:hover {{ color: {t.texto}; }}")
        salir.clicked.connect(lambda _=False: self._al_salir())
        raiz.addWidget(salir, 0, Qt.AlignLeft)

        self._grupo.button(pestana).setChecked(True)
        self._cambiar_pestana(pestana)

    def reconstruir(self):
        """Vuelve a crear el panel con los colores actuales."""
        pestana = self._grupo.checkedId() if self._grupo else 0
        self.setUpdatesEnabled(False)        # sin parpadeos mientras se rehace
        if self._grupo is not None:
            self._grupo.deleteLater()
        viejo = self.layout()
        if viejo is not None:
            QWidget().setLayout(viejo)       # el contenido viejo se destruye
        self._construir(max(pestana, 0))
        if self._ultimo is not None:
            self.actualizar(*self._ultimo)
        # Los widgets nuevos tardan un instante en contar como visibles:
        # la altura se recalcula cuando ya lo son.
        QTimer.singleShot(50, self._terminar_reconstruir)

    def _terminar_reconstruir(self):
        self._ajustar()
        if self.isVisible():
            self._colocar()
        self.setUpdatesEnabled(True)
        self.update()

    # ----- tamaño: compacto con scroll en todas las pestañas -----
    def _ajustar(self):
        ancho = ANCHO_PANEL - 32 - MARGEN_SCROLL
        lay_pag = self._paginas[1].layout()
        lay_pag.invalidate()
        lay_pag.activate()
        h = lay_pag.totalHeightForWidth(ancho)
        if h <= 0:
            h = lay_pag.sizeHint().height()
        pantalla = self._pantalla_abierta or QApplication.screenAt(QCursor.pos()) or QApplication.primaryScreen()
        disponible = pantalla.availableGeometry().height()
        tope = min(330, max(160, disponible - 340))
        h = max(160, min(int(h), tope))
        if hasattr(self, "_marco_prev") and not self._marco_prev.isHidden():
            prev_h = self._marco_prev.layout().totalHeightForWidth(ANCHO_PANEL - 32)
            if prev_h <= 0:
                prev_h = self._marco_prev.sizeHint().height()
            h = max(120, h - int(prev_h) - 12)
        self._scroll.setFixedHeight(h)
        lay = self.layout()
        lay.invalidate()
        lay.activate()
        if hasattr(self, "_marco_prev") and not self._marco_prev.isHidden() and getattr(self, "_altura_fija", 0) > 0:
            self.setFixedHeight(self._altura_fija)
            return
        total = lay.totalHeightForWidth(ANCHO_PANEL)
        if total <= 0:
            total = lay.sizeHint().height()
        self._altura_fija = max(int(total), 200)
        self.setFixedHeight(self._altura_fija)

    # ----- páginas -----
    def _crear_dispositivos(self, t):
        pagina = QWidget()
        lay = QVBoxLayout(pagina)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(12)

        etiqueta = QLabel("CONECTADOS")
        etiqueta.setStyleSheet(
            f"color: {t.suave}; font-size: 11px; font-weight: bold;"
            "background: transparent;")
        lay.addWidget(etiqueta)

        self._lista = QVBoxLayout()
        self._lista.setSpacing(8)
        lay.addLayout(self._lista)

        self._cab_desc = QPushButton()
        self._cab_desc.setCursor(Qt.PointingHandCursor)
        self._cab_desc.setStyleSheet(
            f"QPushButton {{ color: {t.suave}; background: transparent;"
            " border: none; padding: 2px 0; text-align: left; font-size: 13px; }"
            f"QPushButton:hover {{ color: {t.texto}; }}")
        self._cab_desc.clicked.connect(lambda _=False: self._alternar_desc())
        lay.addWidget(self._cab_desc, 0, Qt.AlignLeft)

        self._lista_desc = QVBoxLayout()
        self._lista_desc.setSpacing(8)
        self._lista_desc.setContentsMargins(0, 0, 0, 0)
        self._cont_desc = QWidget()
        self._cont_desc.setLayout(self._lista_desc)
        lay.addWidget(self._cont_desc)
        self._cab_desc.hide()
        self._cont_desc.hide()
        return pagina

    def _crear_general(self, t):
        pagina = QWidget()
        lay = QVBoxLayout(pagina)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)

        etiqueta = QLabel("AJUSTES")
        etiqueta.setStyleSheet(
            f"color: {t.suave}; font-size: 11px; font-weight: bold;"
            "background: transparent;")
        lay.addWidget(etiqueta)

        self._sw_inicio = Interruptor(inicio_activado())
        self._sw_inicio.toggled.connect(self._al_cambiar_inicio)
        lay.addWidget(fila_ajuste(
            "Iniciar con Windows",
            "Abre la aplicación al iniciar sesión.", self._sw_inicio))

        sw_ind = Interruptor(AJ.get("mostrar_indicador"))
        sw_ind.toggled.connect(lambda v: AJ.set("mostrar_indicador", bool(v)))
        lay.addWidget(fila_ajuste(
            "Indicador en la barra de tareas",
            "Muestra u oculta el indicador junto al botón Inicio.", sw_ind))

        sw_not = Interruptor(AJ.get("notificar_bateria_baja"))
        sw_not.toggled.connect(
            lambda v: AJ.set("notificar_bateria_baja", bool(v)))
        lay.addWidget(fila_ajuste(
            "Avisos de batería baja",
            "Muestra un aviso en pantalla que se cierra solo.", sw_not))

        sw_con = Interruptor(AJ.get("avisar_conexion"))
        sw_con.toggled.connect(lambda v: AJ.set("avisar_conexion", bool(v)))
        lay.addWidget(fila_ajuste(
            "Avisos de conexión",
            "Avisa cuando se conecta o se desconecta un dispositivo.", sw_con))

        sw_dnd = Interruptor(AJ.get("no_molestar_juego"))
        sw_dnd.toggled.connect(lambda v: AJ.set("no_molestar_juego", bool(v)))
        lay.addWidget(fila_ajuste(
            "No molestar en juegos",
            "Silencia avisos y sonidos cuando hay un juego o app a pantalla completa.",
            sw_dnd))

        lay.addWidget(fila_ajuste(
            "Umbral de batería baja",
            "Por debajo se muestra en rojo y se avisa.", control_umbral()))

        sw_res = Interruptor(AJ.get("bandeja_resumen"))
        sw_res.toggled.connect(lambda v: AJ.set("bandeja_resumen", bool(v)))
        lay.addWidget(fila_ajuste(
            "Un solo icono en la bandeja",
            "Muestra un único icono resumen en lugar de uno por dispositivo.",
            sw_res))

        sw_sis = Interruptor(AJ.get("mostrar_bateria_sistema"))
        sw_sis.toggled.connect(
            lambda v: AJ.set("mostrar_bateria_sistema", bool(v)))
        lay.addWidget(fila_ajuste(
            "Batería del equipo",
            "Muestra la batería interna del portátil si dispone de una.",
            sw_sis))

        sw_atajo = Interruptor(AJ.get("atajo_activo"))
        sw_atajo.toggled.connect(lambda v: AJ.set("atajo_activo", bool(v)))
        lay.addWidget(fila_ajuste(
            "Atajo global (Ctrl + Alt + B)",
            "Abre o cierra el panel desde cualquier aplicación.",
            sw_atajo))

        lay.addWidget(self._crear_fila_headset(t))

        b_rest = QPushButton("Restaurar")
        b_rest.setCursor(Qt.PointingHandCursor)
        b_rest.setStyleSheet(
            f"QPushButton {{ color: {t.texto}; background: {t.tabs};"
            f" border: 1.5px solid {t.tabs_borde}; border-radius: 8px;"
            " padding: 7px 12px; font-size: 13px; }"
            f"QPushButton:hover {{ background: {t.hover}; border-color: {t.acento}; }}")
        b_rest.clicked.connect(lambda _=False: self._restaurar_ajustes())
        lay.addWidget(fila_ajuste(
            "Restaurar ajustes",
            "Vuelve a los valores, colores, alias y orden por defecto.",
            b_rest))
        return pagina

    def _crear_diseno(self, t):
        pagina = QWidget()
        lay = QVBoxLayout(pagina)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)

        etiqueta = QLabel("APARIENCIA")
        etiqueta.setStyleSheet(
            f"color: {t.suave}; font-size: 11px; font-weight: bold;"
            "background: transparent;")
        lay.addWidget(etiqueta)

        lay.addWidget(bloque_ajuste(
            "Tema", "Claro, oscuro o el mismo que Windows.",
            Segmentado(TEMAS, AJ.get("tema"),
                       lambda v: AJ.set("tema", v))))
        lay.addWidget(bloque_ajuste(
            "Color de acento",
            "Color del borde, de los iconos y de los controles.",
            selector_acento()))
        lay.addWidget(bloque_ajuste(
            "Estilo del widget", "Con marco, sin bordes o en cápsula.",
            Segmentado(ESTILOS, AJ.get("estilo"),
                       lambda v: AJ.set("estilo", v))))
        sw_comp = Interruptor(AJ.get("modo_compacto"))
        sw_comp.toggled.connect(lambda v: AJ.set("modo_compacto", bool(v)))
        lay.addWidget(fila_ajuste(
            "Modo compacto en la barra",
            "Muestra solo el icono y el porcentaje para ahorrar espacio.",
            sw_comp))
        lay.addWidget(bloque_ajuste(
            "Opacidad del fondo", "Transparencia del fondo de las ventanas.",
            control_opacidad()))
        sw_blur = Interruptor(AJ.get("desenfoque_win11"))
        sw_blur.toggled.connect(lambda v: AJ.set("desenfoque_win11", bool(v)))
        lay.addWidget(fila_ajuste(
            "Desenfoque Windows 11",
            "Aplica efecto traslúcido Acrylic nativo en panel, tarjeta y avisos.",
            sw_blur))
        lay.addWidget(bloque_ajuste(
            "Colores del nivel de batería",
            "Baja hasta el umbral de General (20 % por defecto), Media hasta "
            "50 % y Alta por encima. Clic en una batería para cambiar su color.",
            selector_niveles()))
        lay.addWidget(bloque_ajuste(
            "Efecto al conectar o retirar",
            "Animación en el indicador al detectar un dispositivo o cuando "
            "se desconecta.",
            control_efecto()))
        sw_son = Interruptor(AJ.get("sonido"))
        sw_son.toggled.connect(lambda v: AJ.set("sonido", bool(v)))
        lay.addWidget(fila_ajuste(
            "Sonido al conectar o retirar",
            "Reproduce un sonido de Windows al conectar o desconectar un "
            "dispositivo.", sw_son))
        return pagina

    # ----- HeadsetControl (auriculares con dongle) -----
    def _crear_fila_headset(self, t):
        marco = QFrame()
        marco.setObjectName("ajuste")
        marco.setStyleSheet(
            f"#ajuste {{ background: {t.fila}; border-radius: 8px; }}")
        caja = QHBoxLayout(marco)
        caja.setContentsMargins(14, 12, 14, 12)
        caja.setSpacing(12)
        textos = QVBoxLayout()
        textos.setSpacing(2)
        tit = QLabel("Auriculares con dongle")
        tit.setStyleSheet(css_titulo(t))
        self._lbl_hc = QLabel()
        self._lbl_hc.setWordWrap(True)
        self._lbl_hc.setStyleSheet(css_suave(t))
        textos.addWidget(tit)
        textos.addWidget(self._lbl_hc)
        caja.addLayout(textos, 1)
        self._btn_hc = QPushButton("Instalar")
        self._btn_hc.setCursor(Qt.PointingHandCursor)
        self._btn_hc.setStyleSheet(
            f"QPushButton {{ color: {t.texto}; background: {t.tabs};"
            f" border: 1.5px solid {t.acento}; border-radius: 8px;"
            " padding: 7px 12px; font-size: 13px; }"
            f"QPushButton:hover {{ background: {t.hover}; }}"
            f"QPushButton:disabled {{ color: {t.apagado};"
            " border-color: transparent; }")
        self._btn_hc.clicked.connect(lambda _=False: self._descargar_hc())
        caja.addWidget(self._btn_hc, 0, Qt.AlignVCenter)
        self._pintar_hc()
        return marco

    def _pintar_hc(self):
        try:
            estado = self._hc_estado
            boton = self._btn_hc
            if estado == "descargando":
                texto = "Descargando el instalador oficial de HeadsetControl…"
                boton.setText("Descargando…")
                boton.setEnabled(False)
                boton.setVisible(True)
            elif estado == "instalador":
                texto = ("Instalador abierto: completa la instalación y esta "
                         "línea se actualizará sola. Si cambias la carpeta de "
                         "instalación, marca la opción de añadirlo al PATH.")
                boton.setVisible(False)
            elif estado == "error":
                texto = (f"No se pudo descargar ({self._hc_error}). También "
                         "puedes instalarlo desde github.com/Sapd/HeadsetControl.")
                boton.setText("Reintentar")
                boton.setEnabled(True)
                boton.setVisible(True)
            elif buscar_headsetcontrol():
                texto = ("HeadsetControl está instalado: se leen los "
                         "auriculares con dongle.")
                boton.setVisible(False)
            else:
                texto = ("Para ver la batería de auriculares con dongle (como "
                         "los Corsair) hace falta HeadsetControl, que no está "
                         "instalado.")
                boton.setText("Instalar")
                boton.setEnabled(True)
                boton.setVisible(True)
            self._lbl_hc.setText(texto)
        except RuntimeError:          # el panel se ha reconstruido
            pass

    def _actualizar_hc(self):
        self._pintar_hc()
        if self.isVisible():
            self._ajustar()
            self._colocar()

    def _descargar_hc(self):
        self._hc_estado = "descargando"
        self._actualizar_hc()
        self._descarga = DescargaHC()
        self._descarga.listo.connect(self._hc_descargado)
        self._descarga.error.connect(self._hc_fallo)
        self._descarga.iniciar()

    def _hc_descargado(self, ruta):
        self._hc_ruta = ruta
        try:
            os.startfile(ruta)        # se abre el instalador, visible
        except OSError as e:
            self._limpiar_hc()
            self._hc_fallo(f"no se pudo abrir el instalador: {e}")
            return
        self._hc_estado = "instalador"
        self._sondeos = 0
        self._tim_hc.start(3000)
        self._actualizar_hc()

    def _limpiar_hc(self):
        if self._hc_ruta and os.path.exists(self._hc_ruta):
            try:
                os.remove(self._hc_ruta)
            except OSError:
                pass
        self._hc_ruta = None

    def _hc_fallo(self, mensaje):
        self._limpiar_hc()
        self._hc_estado = "error"
        self._hc_error = mensaje
        self._actualizar_hc()

    def _sondear_hc(self):
        self._sondeos += 1
        if buscar_headsetcontrol() or self._sondeos > 200:    # 10 minutos
            self._tim_hc.stop()
            self._limpiar_hc()
            self._hc_estado = ""
            self._actualizar_hc()

    def _restaurar_ajustes(self):
        msg = QMessageBox(self)
        msg.setWindowTitle("Restaurar ajustes")
        msg.setText("¿Restaurar todos los ajustes, colores, alias y orden a sus valores por defecto?")
        msg.setStandardButtons(QMessageBox.Yes | QMessageBox.No)
        msg.setDefaultButton(QMessageBox.No)
        aplicar_estilo_dialogo(msg)
        resp = msg.exec()
        QTimer.singleShot(0, self.abrir)
        if resp == QMessageBox.Yes:
            AJ.restaurar()

    def _al_cambiar_inicio(self, activo):
        try:
            poner_inicio(bool(activo))
        except Exception as e:
            print("No se pudo cambiar el inicio con Windows:", e)
            self._sw_inicio.blockSignals(True)
            self._sw_inicio.setChecked(not activo)
            self._sw_inicio.blockSignals(False)
            self._sw_inicio.update()

    def _cambiar_pestana(self, i):
        for j, pagina in enumerate(self._paginas):
            pagina.setVisible(j == i)
        if hasattr(self, "_marco_prev") and shiboken6.isValid(self._marco_prev):
            self._marco_prev.setVisible(i == 2)
        self._scroll.verticalScrollBar().setValue(0)
        self._ajustar()
        if self.isVisible():
            self._colocar()

    # ----- filas -----
    def _marco(self, t):
        marco = QFrame()
        marco.setObjectName("fila")
        marco.setStyleSheet(f"#fila {{ background: {t.fila}; border-radius: 8px; }}")
        caja = QHBoxLayout(marco)
        caja.setContentsMargins(12, 10, 14, 10)
        caja.setSpacing(12)
        return marco, caja

    def _fila(self, d):
        t = tema()
        texto, color = texto_y_color(d)
        carga = d["estado"] == "Cargando"
        marco, caja = self._marco(t)
        caja.addWidget(cuadro_icono(d, 40))
        centro = QVBoxLayout()
        centro.setSpacing(2)
        nombre = QLabel(d["nombre"])
        nombre.setToolTip(d["nombre"])
        nombre.setStyleSheet(css_titulo(t))
        nombre.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        sub = QLabel(subtitulo_html(d, con_valor=False))
        sub.setTextFormat(Qt.RichText)
        sub.setStyleSheet(css_suave(t))
        sub.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        centro.addWidget(nombre)
        centro.addWidget(sub)
        caja.addLayout(centro, 1)
        caja.addWidget(IconoBateria(fraccion(d), color, carga))
        valor = QLabel(texto)
        valor.setStyleSheet(
            f"color: {color}; font-size: 15px; font-weight: bold;"
            "background: transparent;")
        caja.addWidget(valor)
        acciones = QHBoxLayout()
        acciones.setContentsMargins(0, 0, 0, 0)
        acciones.setSpacing(2)
        acciones.addWidget(OjoVisible(clave_evento(d)))
        acciones.addWidget(self._boton_opciones(d, conectado=True))
        caja.addLayout(acciones)
        return marco

    def _boton_opciones(self, d, conectado=True):
        clave = clave_evento(d)

        def abrir_menu():
            menu = aplicar_estilo_menu(QMenu(self))
            menu.addAction("Renombrar…", lambda: self._renombrar_disp(d, clave))
            sub_ico = aplicar_estilo_menu(menu.addMenu("Cambiar icono"))
            actual_ico = AJ.get("iconos_manuales").get(clave, "auto")
            for k_ico, nom_ico in ICONOS_DISPONIBLES:
                act = sub_ico.addAction(nom_ico)
                act.setCheckable(True)
                act.setChecked(k_ico == actual_ico)
                act.triggered.connect(
                    lambda _=False, k=k_ico: self._set_icono_manual(clave, k))
            if conectado:
                menu.addSeparator()
                menu.addAction("Subir en el orden", lambda: self._mover_orden(clave, -1))
                menu.addAction("Bajar en el orden", lambda: self._mover_orden(clave, 1))
            menu.addSeparator()
            menu.addAction("Umbral de batería baja…",
                           lambda: self._cambiar_umbral_disp(d, clave))
            menu.exec(QCursor.pos())

        b = boton_icono("⋮", abrir_menu)
        b.setToolTip("Opciones del dispositivo")
        return b

    def _renombrar_disp(self, d, clave):
        actual = d["nombre"]
        dlg = QInputDialog(self)
        dlg.setWindowTitle("Renombrar dispositivo")
        dlg.setLabelText("Nombre personalizado (vacío para restaurar):")
        dlg.setTextValue(actual)
        aplicar_estilo_dialogo(dlg)
        ok = dlg.exec() == QInputDialog.Accepted
        nuevo = dlg.textValue()
        QTimer.singleShot(0, self.abrir)
        if not ok:
            return
        alias = dict(AJ.get("alias"))
        nuevo = nuevo.strip()
        if nuevo and nuevo != d.get("nombre_original", actual):
            alias[clave] = nuevo
        else:
            alias.pop(clave, None)
        AJ.set("alias", alias)

    def _set_icono_manual(self, clave, tipo_ico):
        iconos_m = dict(AJ.get("iconos_manuales"))
        if tipo_ico == "auto":
            iconos_m.pop(clave, None)
        else:
            iconos_m[clave] = tipo_ico
        AJ.set("iconos_manuales", iconos_m)

    def _mover_orden(self, clave, delta):
        if self._ultimo is None:
            return
        claves = [clave_evento(x) for x in self._ultimo[0]]
        orden = [c for c in AJ.get("orden") if c in claves]
        for c in claves:
            if c not in orden:
                orden.append(c)
        if clave not in orden:
            return
        i = orden.index(clave)
        j = max(0, min(len(orden) - 1, i + delta))
        if i != j:
            orden[i], orden[j] = orden[j], orden[i]
            AJ.set("orden", orden)

    def _cambiar_umbral_disp(self, d, clave):
        umbrales = dict(AJ.get("umbrales_dispositivos"))
        actual = umbrales.get(clave, AJ.get("umbral_bajo"))
        dlg = QInputDialog(self)
        dlg.setWindowTitle("Umbral de batería baja")
        dlg.setLabelText(
            f"Porcentaje para {d['nombre']} (0 = usar umbral global):")
        dlg.setInputMode(QInputDialog.IntInput)
        dlg.setIntRange(0, 50)
        dlg.setIntValue(int(actual))
        aplicar_estilo_dialogo(dlg)
        ok = dlg.exec() == QInputDialog.Accepted
        val = dlg.intValue()
        QTimer.singleShot(0, self.abrir)
        if not ok:
            return
        if val == 0:
            umbrales.pop(clave, None)
        else:
            umbrales[clave] = max(5, val)
        AJ.set("umbrales_dispositivos", umbrales)

    def _fila_desconectada(self, d):
        t = tema()
        marco, caja = self._marco(t)
        caja.addWidget(cuadro_icono(d, 40))
        centro = QVBoxLayout()
        centro.setSpacing(2)
        nombre = QLabel(d["nombre"])
        nombre.setToolTip(d["nombre"])
        nombre.setStyleSheet(
            f"color: {t.nombre_desc}; font-size: 14px; font-weight: bold;"
            "background: transparent;")
        nombre.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        detalle = "Desconectado"
        if d["nivel"] is not None:
            detalle += f" · último nivel {d['nivel']} %"
        sub = QLabel(detalle)
        sub.setStyleSheet(
            f"color: {t.apagado}; font-size: 12px; background: transparent;")
        sub.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        centro.addWidget(nombre)
        centro.addWidget(sub)
        caja.addLayout(centro, 1)
        caja.addWidget(IconoBateria(fraccion(d), t.apagado))
        valor = QLabel(f"{d['nivel']}%" if d["nivel"] is not None else "–")
        valor.setStyleSheet(
            f"color: {t.apagado}; font-size: 15px; font-weight: bold;"
            "background: transparent;")
        caja.addWidget(valor)
        acciones = QHBoxLayout()
        acciones.setContentsMargins(0, 0, 0, 0)
        acciones.setSpacing(2)
        acciones.addWidget(OjoVisible(clave_evento(d)))
        acciones.addWidget(self._boton_opciones(d, conectado=False))
        caja.addLayout(acciones)
        return marco

    # ----- contenido -----
    def _texto_cab_desc(self):
        flecha = "▾" if self._desc_abierto else "▸"
        self._cab_desc.setText(f"{flecha} Desconectados ({self._n_desc})")

    def _alternar_desc(self):
        self._desc_abierto = not self._desc_abierto
        self._texto_cab_desc()
        self._cont_desc.setVisible(self._desc_abierto)
        self._ajustar()
        self._colocar()

    def _refrescar_manual(self):
        self._refrescando = True
        if shiboken6.isValid(self._btn_refrescar):
            self._btn_refrescar.setEnabled(False)
        self._actualizar_subtitulo()
        self._lector.actualizar_ya()

    def _actualizar_subtitulo(self):
        if not shiboken6.isValid(self._sub):
            return
        if self._refrescando:
            self._sub.setText("Actualizando…")
            return
        if self._ultimo is None:
            self._sub.setText("Leyendo…")
            return
        n = len(self._ultimo[0])
        base = ("Ningún dispositivo conectado" if n == 0
                else f"{n} dispositivo{'' if n == 1 else 's'} conectado{'' if n == 1 else 's'}")
        if self._ultima_lectura is not None:
            segs = max(0, int(time.monotonic() - self._ultima_lectura))
            if segs < 2:
                base += " · recién actualizado"
            elif segs < 60:
                base += f" · hace {segs} s"
            else:
                base += f" · hace {segs // 60} min"
        self._sub.setText(base)

    def actualizar(self, conectados, desconectados):
        t = tema()
        self._ultimo = (conectados, desconectados)
        self._ultima_lectura = time.monotonic()
        self._refrescando = False
        if shiboken6.isValid(self._btn_refrescar):
            self._btn_refrescar.setEnabled(True)
        if not (shiboken6.isValid(self._lista)
                and shiboken6.isValid(self._lista_desc)
                and shiboken6.isValid(self._sub)):
            return
        self.setUpdatesEnabled(False)
        try:
            vaciar(self._lista)
            n = len(conectados)
            if n == 0:
                vacio = QFrame()
                vacio.setObjectName("fila")
                vacio.setStyleSheet(
                    f"#fila {{ background: {t.fila}; border-radius: 8px; }}")
                lay_v = QVBoxLayout(vacio)
                lay_v.setContentsMargins(16, 18, 16, 18)
                lay_v.setSpacing(6)
                lay_v.setAlignment(Qt.AlignCenter)
                lay_v.addWidget(CuadroIcono("generico", False, 40),
                                0, Qt.AlignCenter)
                tit_v = QLabel("Sin dispositivos conectados")
                tit_v.setStyleSheet(css_titulo(t, 13))
                tit_v.setAlignment(Qt.AlignCenter)
                sub_v = QLabel("Conecta un dispositivo Bluetooth, mando o auriculares.")
                sub_v.setWordWrap(True)
                sub_v.setStyleSheet(css_suave(t, 12))
                sub_v.setAlignment(Qt.AlignCenter)
                lay_v.addWidget(tit_v)
                lay_v.addWidget(sub_v)
                self._lista.addWidget(vacio)
            self._actualizar_subtitulo()
            for d in conectados:
                self._lista.addWidget(self._fila(d))

            vaciar(self._lista_desc)
            self._n_desc = len(desconectados)
            for d in desconectados:
                self._lista_desc.addWidget(self._fila_desconectada(d))
            hay = self._n_desc > 0
            self._texto_cab_desc()
            self._cab_desc.setVisible(hay)
            self._cont_desc.setVisible(hay and self._desc_abierto)

            self._ajustar()
            if self.isVisible():
                self._colocar()
        finally:
            self.setUpdatesEnabled(True)

    # ----- posición -----
    def _colocar(self):
        pantalla = self._pantalla_abierta or QApplication.primaryScreen()
        g = pantalla.availableGeometry()
        x = self._x if self._x is not None else g.right() - self.width() - 8
        x = max(g.left() + 8, min(x, g.right() - self.width() - 8))
        if self._y_arriba:
            y = g.top() + 8
        else:
            y = g.bottom() - self.height() - 8
        self.move(int(x), int(y))

    def _reponer(self):
        # Se repite tras mostrarse por si Windows cambia el tamaño al abrir.
        if not self.isVisible():
            return
        self._ajustar()
        self._colocar()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if self.isVisible() and self._x is not None:
            self._colocar()

    def abrir(self, sobre=None):
        # Evita que el mismo clic que acaba de cerrar el panel lo reabra.
        if time.monotonic() - self._cerrado < 0.15:
            return
        if sobre is not None and sobre.isVisible():
            self._pantalla_abierta = (
                sobre.pantalla_actual()
                if hasattr(sobre, "pantalla_actual")
                else QApplication.primaryScreen()
            )
            g = self._pantalla_abierta.availableGeometry()
            centro_x = sobre.x() + sobre.width() // 2
            self._y_arriba = sobre.y() < g.center().y()
            self._x = centro_x - ANCHO_PANEL // 2
        else:
            pos = QCursor.pos()
            self._pantalla_abierta = QApplication.screenAt(pos) or QApplication.primaryScreen()
            g = self._pantalla_abierta.availableGeometry()
            self._y_arriba = pos.y() < g.top() + 120
            self._x = pos.x() - ANCHO_PANEL // 2
        if self._grupo is not None and self._grupo.button(0) is not None:
            self._grupo.button(0).setChecked(True)
            self._cambiar_pestana(0)
        self._actualizar_hc()
        self._ajustar()
        self._colocar()
        _animar_entrada(self)
        self.activateWindow()
        self._actualizar_subtitulo()
        self._tim_rel.start()
        QTimer.singleShot(0, self._reponer)

    def hideEvent(self, e):
        self._cerrado = time.monotonic()
        self._tim_rel.stop()
        super().hideEvent(e)
        self.cerrado.emit()

    def paintEvent(self, _):
        pintar_fondo(self)


class AtajoGlobal(QAbstractNativeEventFilter):
    """Registra Ctrl+Alt+B en Windows para abrir o cerrar el panel."""
    ID_ATAJO = 1
    WM_HOTKEY = 0x0312

    def __init__(self, al_pulsar, activo=True):
        super().__init__()
        self._al_pulsar = al_pulsar
        self._registrado = False
        self.set_activo(activo)

    def set_activo(self, activo):
        activo = bool(activo)
        if activo and not self._registrado:
            self._registrado = bool(
                ctypes.windll.user32.RegisterHotKey(None, self.ID_ATAJO, 0x0003, 0x42)
            )
        elif not activo and self._registrado:
            ctypes.windll.user32.UnregisterHotKey(None, self.ID_ATAJO)
            self._registrado = False

    def nativeEventFilter(self, event_type, message):
        if event_type in (b"windows_generic_MSG", b"windows_dispatcher_MSG"):
            msg = ctypes.cast(int(message), ctypes.POINTER(wintypes.MSG)).contents
            if msg.message == self.WM_HOTKEY and msg.wParam == self.ID_ATAJO:
                self._al_pulsar()
                return True, 0
        return False, 0

    def quitar(self):
        if self._registrado:
            ctypes.windll.user32.UnregisterHotKey(None, self.ID_ATAJO)
            self._registrado = False


class IndicadorClicable(Indicador):
    clicado = Signal()
    entrado = Signal()
    salido = Signal()

    def __init__(self, lector, esta_abierto=None, al_salir=None):
        super().__init__(lector, al_salir=al_salir)
        self._esta_abierto = esta_abierto
        self._ignorar_release = False

    def enterEvent(self, e):
        self.entrado.emit()
        super().enterEvent(e)

    def leaveEvent(self, e):
        self.salido.emit()
        super().leaveEvent(e)

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton and self._esta_abierto and self._esta_abierto():
            self._ignorar_release = True
        else:
            self._ignorar_release = False
        super().mousePressEvent(e)

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.LeftButton:
            if self._ignorar_release:
                self._ignorar_release = False
                return
            self.clicado.emit()


class BandejaClicable(Bandeja):
    clicado = Signal()

    def _crear(self, icono_):
        ti, menu = super()._crear(icono_)
        ti.activated.connect(self._al_activar)
        return ti, menu

    def _al_activar(self, motivo):
        if motivo == QSystemTrayIcon.Trigger:
            self.clicado.emit()


def clave_evento(d):
    """Identifica el dispositivo; el mando es el mismo por cable o Bluetooth."""
    base = d.get("nombre_original") or d.get("nombre") or ""
    nombre = base.lower()
    if d["tipo"] == "mando" or "xbox" in nombre or "controller" in nombre:
        return "mando"
    if d.get("id"):
        return f"{d['tipo']}|{d['id']}"
    return f"{d['tipo']}|{base}"


def _texto_tiempo(ts):
    seg = max(0, int(time.time() - ts))
    if seg < 60:
        return "recién"
    if seg < 3600:
        return f"hace {seg // 60} min"
    if seg < 86400:
        return f"hace {seg // 3600} h"
    return f"hace {seg // 86400} d"


def _registrar_historial(lista):
    hist = dict(AJ.get("historial"))
    cambio = False
    ahora = int(time.time())
    for d in lista:
        if not d.get("conectado", True) or d.get("nivel") is None:
            continue
        clave = clave_evento(d)
        nivel = int(d["nivel"])
        if nivel >= 98 or (d.get("estado") == "Cargando" and nivel >= 95):
            reg = dict(hist.get(clave, {}))
            if reg.get("ultima_carga") != ahora:
                reg["ultima_carga"] = ahora
                hist[clave] = reg
                cambio = True
    if cambio:
        AJ.set("historial", hist)


class Distribuidor(QObject):
    """Reparte cada lectura: conectados a todo, desconectados solo al panel."""

    def __init__(self, bandeja, ventana, tarjeta, panel, aviso):
        super().__init__()
        self._bandeja = bandeja
        self._ventana = ventana
        self._tarjeta = tarjeta
        self._panel = panel
        self._aviso = aviso
        self._ultima = None
        self._actual = None
        self._avisados = set()
        self._claves = None          # dispositivos conectados en la lectura previa
        self._ausentes = set()
        self._nombres = {}

    def _eventos(self, lista):
        conectados = {clave_evento(d): d["nombre"]
                      for d in lista if d.get("conectado", True)}
        actuales = set(conectados)
        self._nombres.update(conectados)
        if self._claves is None:     # la primera lectura solo fija la base
            self._claves = set(actuales)
            return
        nuevos = actuales - self._claves
        ausentes = self._claves - actuales
        # Una retirada solo cuenta si se repite en dos lecturas seguidas.
        confirmados = ausentes & self._ausentes
        self._ausentes = ausentes
        self._claves -= confirmados
        self._claves |= nuevos
        for c in sorted(nuevos):
            self.evento("conectado", self._nombres.get(c, c))
        for c in sorted(confirmados):
            self.evento("retirado", self._nombres.get(c, c))

    def _silenciado(self):
        return AJ.get("no_molestar_juego") and en_pantalla_completa()

    def evento(self, tipo, nombre=None):
        silenciado = self._silenciado()
        if AJ.get("sonido") and not silenciado:
            reproducir(tipo)
        if AJ.get("efecto") == "parpadeo":
            self._ventana.parpadear()
        if nombre and AJ.get("avisar_conexion") and not silenciado:
            titulo = ("Dispositivo conectado" if tipo == "conectado"
                      else "Dispositivo desconectado")
            self._aviso.mostrar(titulo, nombre, tipo,
                                pantalla=self._ventana.pantalla_actual())

    def probar(self):
        self.evento("conectado", "Dispositivo de prueba")

    def probar_aviso(self):
        self._aviso.mostrar(
            "Batería baja", "Dispositivo de prueba: 15%",
            pantalla=self._ventana.pantalla_actual())

    def _avisos(self, lista):
        umbral_global = AJ.get("umbral_bajo")
        umbrales = AJ.get("umbrales_dispositivos")
        silenciado = self._silenciado()
        for d in lista:
            if not d.get("conectado", True):
                continue
            if d["nivel"] is None or d["nivel"] < 0:
                continue
            clave = clave_evento(d)
            umbral = umbrales.get(clave, umbral_global)
            if d["estado"] == "Cargando" or d["nivel"] > umbral + 3:
                self._avisados.discard(clave)   # se rearma el aviso
                continue
            if d["nivel"] <= umbral and clave not in self._avisados:
                if silenciado:
                    continue
                self._avisados.add(clave)
                if AJ.get("notificar_bateria_baja"):
                    self._aviso.mostrar(
                        "Batería baja", f"{d['nombre']}: {d['nivel']}%",
                        pantalla=self._ventana.pantalla_actual())

    def _aplicar_preferencias(self, lista):
        alias = AJ.get("alias")
        iconos_m = AJ.get("iconos_manuales")
        umbrales = AJ.get("umbrales_dispositivos")
        umbral_global = AJ.get("umbral_bajo")
        hist = AJ.get("historial")
        orden = AJ.get("orden")
        pos_orden = {c: i for i, c in enumerate(orden)}
        salida = []
        for idx, d in enumerate(lista):
            copia = dict(d)
            clave = clave_evento(copia)
            copia["nombre_original"] = copia["nombre"]
            if clave in alias:
                copia["nombre"] = alias[clave]
            if clave in iconos_m:
                copia["icono_manual"] = iconos_m[clave]
            copia["umbral_bajo"] = umbrales.get(clave, umbral_global)
            uc = hist.get(clave, {}).get("ultima_carga")
            if uc:
                copia["ultima_carga"] = _texto_tiempo(uc)
            salida.append((pos_orden.get(clave, len(orden) + idx), copia))
        salida.sort(key=lambda par: par[0])
        return [par[1] for par in salida]

    def _pintar(self, lista):
        lista = self._aplicar_preferencias(lista)
        conectados = [d for d in lista if d.get("conectado", True)]
        desconectados = [d for d in lista if not d.get("conectado", True)]
        ocultos = set(AJ.get("ocultos"))
        visibles = [d for d in conectados if clave_evento(d) not in ocultos]
        self._bandeja.actualizar(conectados)
        self._ventana.mostrar(visibles)
        self._tarjeta.actualizar(conectados)
        self._panel.actualizar(conectados, desconectados)

    @Slot(list)
    def repartir(self, lista):
        self._eventos(lista)
        self._avisos(lista)
        _registrar_historial(lista)
        if lista == self._ultima:      # nada ha cambiado: no se redibuja
            return
        self._ultima = [dict(d) for d in lista]
        self._actual = self._ultima
        self._pintar(lista)

    def releer(self):
        """Vuelve a pintar con la última lectura (p. ej. si cambia el tema)."""
        if self._actual is None:
            return
        self._pintar([dict(d) for d in self._actual])


def main():
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    if not QSystemTrayIcon.isSystemTrayAvailable():
        print("La bandeja del sistema no está disponible.")
        sys.exit(1)

    sincronizar_inicio()
    lector = Lector()
    seguidor = SeguidorInicio(activo=AJ.get("mostrar_indicador"))

    def cerrar_app():
        atajo.quitar()
        lector.parar()
        seguidor.parar()
        ventana.cerrar_hook()
        AJ.flush()
        panel.hide()
        tarjeta.hide()
        aviso.hide()
        ventana.hide()
        for ti, _ in list(bandeja._iconos.values()):
            ti.hide()
        QApplication.quit()
        QTimer.singleShot(250, lambda: os._exit(0))

    bandeja = BandejaClicable(
        lector, al_salir=cerrar_app,
        al_mostrar_indicador=lambda: ventana.mostrar_ahora(),
        indicador_pausado=lambda: time.monotonic() < ventana._oculto_hasta)
    panel = Panel(lector, al_salir=cerrar_app)
    atajo = AtajoGlobal(
        lambda: panel.hide() if panel.isVisible() else panel.abrir(sobre=ventana),
        activo=AJ.get("atajo_activo"))
    app.installNativeEventFilter(atajo)
    app.aboutToQuit.connect(atajo.quitar)
    ventana = IndicadorClicable(lector, esta_abierto=panel.isVisible,
                                al_salir=cerrar_app)
    tarjeta = Tarjeta()
    aviso = Aviso()
    for w in (panel, tarjeta, aviso):
        aplicar_desenfoque_win11(w)
    distribuidor = Distribuidor(bandeja, ventana, tarjeta, panel, aviso)

    # Pequeña espera antes de enseñar la tarjeta, para evitar parpadeos.
    espera = QTimer()
    espera.setSingleShot(True)
    espera.setInterval(250)
    espera.timeout.connect(lambda: tarjeta.mostrar_sobre(ventana))

    def ocultar_tarjeta():
        espera.stop()
        tarjeta.hide()

    def al_cambiar_ajuste(clave):
        if clave == "mostrar_indicador":
            seguidor.set_activo(AJ.get("mostrar_indicador"))
            ventana._revisar_visibilidad()
            ocultar_tarjeta()
        elif clave == "mostrar_bateria_sistema":
            lector.actualizar_ya()
        elif clave == "atajo_activo":
            atajo.set_activo(AJ.get("atajo_activo"))
        elif clave in ("umbral_bajo", "ocultos", "bandeja_resumen",
                       "alias", "iconos_manuales", "orden",
                       "umbrales_dispositivos", "modo_compacto"):
            distribuidor.releer()
        elif clave == "opacidad":
            for w in (ventana, tarjeta, panel):
                w.update()
        elif clave == "desenfoque_win11":
            for w in (panel, tarjeta, aviso):
                aplicar_desenfoque_win11(w)
                w.update()
        elif clave == "restaurar":
            seguidor.set_activo(AJ.get("mostrar_indicador"))
            ventana._revisar_visibilidad()
            for w in (panel, tarjeta, aviso):
                aplicar_desenfoque_win11(w)
            distribuidor.releer()
            QTimer.singleShot(0, panel.reconstruir)
            ventana.update()
            tarjeta.update()
        elif clave in ("tema", "acento", "estilo", "efecto",
                       "color_alta", "color_media", "color_baja"):
            if clave == "tema":
                for w in (panel, tarjeta, aviso):
                    aplicar_desenfoque_win11(w)
            distribuidor.releer()
            QTimer.singleShot(0, panel.reconstruir)   # tras el clic actual
            ventana.update()
            tarjeta.update()

    AJ.cambiado.connect(al_cambiar_ajuste)
    EV.probar.connect(distribuidor.probar)
    EV.probar_aviso.connect(distribuidor.probar_aviso)
    lector.nuevos.connect(distribuidor.repartir)
    seguidor.posiciones.connect(ventana.al_cambiar_inicios)
    ventana.entrado.connect(espera.start)
    ventana.salido.connect(ocultar_tarjeta)
    ventana.clicado.connect(ocultar_tarjeta)
    ventana.clicado.connect(panel.abrir)
    panel.cerrado.connect(lambda: QTimer.singleShot(0, ventana._al_frente))
    panel.cerrado.connect(lambda: QTimer.singleShot(25, ventana._al_frente))
    bandeja.clicado.connect(panel.abrir)
    app.aboutToQuit.connect(lector.parar)
    app.aboutToQuit.connect(seguidor.parar)
    app.aboutToQuit.connect(ventana.cerrar_hook)
    app.aboutToQuit.connect(AJ.flush)

    bandeja.actualizar([{"nombre": "Leyendo…", "tipo": "otro", "nivel": None,
                         "nivel_texto": None, "estado": "…", "vacio": True}])
    lector.iniciar()
    seguidor.iniciar()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()