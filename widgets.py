import hashlib
import math
import os
import shutil
import tempfile
import threading
import urllib.request
import winsound

from PySide6.QtCore import (QEasingCurve, QObject, QPointF, QPropertyAnimation,
                            QRectF, Qt, QTimer, Signal)
from PySide6.QtGui import (QColor, QCursor, QFont, QPainter, QPainterPath,
                           QPen, QPolygonF)
from PySide6.QtWidgets import (QAbstractButton, QApplication, QFrame,
                               QHBoxLayout, QLabel, QMessageBox, QPushButton,
                               QSizePolicy, QSlider, QVBoxLayout, QWidget)

from ajustes import AJ
from bateria_core import buscar_headsetcontrol
from iconos import dibujar_icono, dibujar_logo, tipo_icono
from indicador import ALERTA, FRACCION_NIVELES, VERDE_CARGA, ItemDispositivo, texto_y_color
from temas import ACENTOS, ESTILOS, PALETA_NIVELES, TEMAS, aplicar_estilo_dialogo, pintar_fondo, tema


ANCHO_PANEL = 400
MARGEN_SCROLL = 12            # hueco fijo a la derecha para la barra de scroll
ANCHO_TARJETA = 270
ANCHO_AVISO = 295
SEGUNDOS_AVISO = 8


def clave_evento(d):
    """Identifica el dispositivo; el mando es el mismo por cable o Bluetooth."""
    base = d.get("nombre_original") or d.get("nombre") or ""
    nombre = base.lower()
    if d["tipo"] == "mando" or "xbox" in nombre or "controller" in nombre:
        return "mando"
    if d.get("id"):
        return f"{d['tipo']}|{d['id']}"
    return f"{d['tipo']}|{base}"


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
    if d.get("restante") and d.get("estado") != "Cargando":
        partes.append(d["restante"])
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


class BarraNivel(QWidget):
    """Barra de progreso fina (3 px) para visualizar el nivel de batería."""

    def __init__(self, fraccion_val, color, parent=None):
        super().__init__(parent)
        self._frac = fraccion_val
        self._color = QColor(color)
        self.setFixedHeight(3)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        t = tema()
        pista = QColor(255, 255, 255, 24) if t.oscuro else QColor(0, 0, 0, 20)
        p.setPen(Qt.NoPen)
        p.setBrush(pista)
        r = QRectF(0, 0, self.width(), self.height())
        p.drawRoundedRect(r, 1.5, 1.5)
        if self._frac is not None:
            f = max(0.0, min(1.0, float(self._frac)))
            if f > 0:
                p.setBrush(self._color)
                p.drawRoundedRect(
                    QRectF(0, 0, max(3.0, self.width() * f), self.height()),
                    1.5, 1.5)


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


PERFILES_DISENO = [
    ("Oscuro", {"tema": "oscuro", "estilo": "marco", "acento": "#0078D4",
                "modo_compacto": False, "opacidad": 95, "desenfoque_win11": False}),
    ("Cristal", {"tema": "windows", "estilo": "sin_bordes", "acento": "#0078D4",
                 "modo_compacto": False, "opacidad": 80, "desenfoque_win11": True}),
    ("Compacto", {"tema": "oscuro", "estilo": "capsula", "acento": "#8E5CF7",
                  "modo_compacto": True, "opacidad": 92, "desenfoque_win11": False}),
    ("Claro", {"tema": "claro", "estilo": "marco", "acento": "#0078D4",
               "modo_compacto": False, "opacidad": 96, "desenfoque_win11": False}),
]


def selector_perfiles():
    t = tema()
    cont = QWidget()
    lay = QHBoxLayout(cont)
    lay.setContentsMargins(0, 0, 0, 0)
    lay.setSpacing(6)

    def aplicar(vals):
        AJ.actualizar_lote(vals)
        AJ.flush()

    for nombre, vals in PERFILES_DISENO:
        activo = all(AJ.get(k) == v for k, v in vals.items())
        b = QPushButton(nombre)
        b.setCursor(Qt.PointingHandCursor)
        borde = t.acento if activo else t.tabs_borde
        fondo = t.hover if activo else t.tabs
        b.setStyleSheet(
            f"QPushButton {{ color: {t.texto}; background: {fondo};"
            f" border: 1.5px solid {borde}; border-radius: 8px;"
            " padding: 6px 4px; font-size: 12px; font-weight: 600; }"
            f"QPushButton:hover {{ background: {t.hover}; border-color: {t.acento}; }}")
        b.clicked.connect(lambda _=False, v=vals: aplicar(v))
        lay.addWidget(b, 1)
    return cont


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
    """Sonido de Windows al conectar, retirar o completar carga."""
    if tipo == "conectado":
        alias = "DeviceConnect"
    elif tipo == "carga_completa":
        alias = "Notification.Default"
    else:
        alias = "DeviceDisconnect"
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
