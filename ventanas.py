from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QCursor, QFont, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import (QApplication, QFrame, QHBoxLayout, QLabel,
                               QScrollArea, QVBoxLayout, QWidget)

from ajustes import AJ
from indicador import ALERTA, VERDE_CARGA, texto_y_color
from temas import actualizar_region_win11, pintar_fondo, tema
from widgets import (ANCHO_AVISO, ANCHO_TARJETA, SEGUNDOS_AVISO, BarraNivel,
                     IconoBateria, _animar_entrada, boton_icono, css_scroll,
                     css_suave, css_titulo, cuadro_icono, fraccion,
                     subtitulo_html, vaciar)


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
        color = VERDE_CARGA if self._tipo in ("conectado", "carga_completa", "cargando") else "#8A8F98"
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(color))
        p.drawEllipse(QRectF(4, 4, 32, 32))
        lapiz = QPen(QColor("#FFFFFF"), 4)
        lapiz.setCapStyle(Qt.RoundCap)
        p.setPen(lapiz)
        if self._tipo == "cargando":
            p.setPen(Qt.NoPen)
            p.setBrush(QColor("#FFFFFF"))
            p.drawPolygon(QPolygonF([
                QPointF(22, 9), QPointF(13, 21), QPointF(19, 21),
                QPointF(17, 31), QPointF(27, 18), QPointF(21, 18),
            ]))
        elif self._tipo in ("conectado", "carga_completa"):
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

    def resizeEvent(self, e):
        super().resizeEvent(e)
        actualizar_region_win11(self)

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
            textos.setSpacing(2)
            nombre = QLabel(d["nombre"])
            nombre.setToolTip(d["nombre"])
            nombre.setStyleSheet(css_titulo(t))
            sub = QLabel(subtitulo_html(d))
            sub.setTextFormat(Qt.RichText)
            sub.setStyleSheet(css_suave(t))
            textos.addWidget(nombre)
            textos.addWidget(sub)
            textos.addWidget(BarraNivel(fraccion(d), texto_y_color(d)[1]))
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

    def resizeEvent(self, e):
        super().resizeEvent(e)
        actualizar_region_win11(self)

    def paintEvent(self, _):
        pintar_fondo(self)


# ---------- Panel con pestañas ----------
