from PySide6.QtCore import QPointF, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import QHBoxLayout, QLabel, QVBoxLayout, QWidget

from indicador import ALERTA, texto_y_color
from temas import pintar_fondo, tema
from widgets_ui import (
    ANCHO_AVISO,
    ANCHO_TARJETA,
    SEGUNDOS_AVISO,
    boton_icono,
    css_suave,
    css_titulo,
    cuadro_icono,
    fraccion,
    subtitulo_html,
    vaciar,
)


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

    def mostrar(self, titulo, texto, tipo="aviso"):
        if self._contenido is not None:
            self._raiz.removeWidget(self._contenido)
            self._contenido.setParent(None)
            self._contenido.deleteLater()
        self._contenido = self._crear_contenido(titulo, texto, tipo)
        self._raiz.addWidget(self._contenido)
        self.layout().activate()
        self.adjustSize()
        g = QApplication.primaryScreen().geometry()
        self.move(int(g.right() - self.width() - 16),
                  int(arriba_de_la_barra() - self.height() - 12))
        self.show()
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
        self._lista = QVBoxLayout(self)
        self._lista.setContentsMargins(12, 10, 12, 10)
        self._lista.setSpacing(8)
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
            self.adjustSize()

    def mostrar_sobre(self, ventana):
        if not self._hay:
            return
        self.adjustSize()
        g = QApplication.primaryScreen().geometry()
        x = ventana.x() + ventana.width() // 2 - self.width() // 2
        x = max(g.left() + 8, min(x, g.right() - self.width() - 8))
        self.move(int(x), int(ventana.y() - self.height() - 8))
        self.show()

    def paintEvent(self, _):
        pintar_fondo(self)


