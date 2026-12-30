from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainterPath, QPen

MOVILES = ("redmi", "xiaomi", "poco", "iphone", "galaxy", "samsung", "pixel",
           "huawei", "honor", "oneplus", "oppo", "realme", "motorola",
           "móvil", "movil")


RATONES = ("mouse", "raton", "ratón", "g305", "g502", "g pro", "superlight",
           "viper", "deathadder", "basilisk", "mx master", "mx anywhere",
           "aerox", "model o", "kone", "rival")
TECLADOS = ("keyboard", "teclado", "keychron", "k380", "k780", "mx keys",
            "huntsman", "blackwidow", "anne pro", "ducky", "apex")
ALTAVOCES = ("speaker", "altavoz", "jbl", "bose", "marshall", "sonos",
             "soundbar", "boom", "flip", "charge", "ue ", "soundlink")
ICONOS_DISPONIBLES = (
    ("auto", "Automático"),
    ("auriculares", "Auriculares"),
    ("mando", "Mando"),
    ("raton", "Ratón"),
    ("teclado", "Teclado"),
    ("altavoz", "Altavoz"),
    ("movil", "Móvil"),
    ("sistema", "Equipo"),
    ("generico", "Bluetooth"),
)


def tipo_icono(d):
    manual = d.get("icono_manual")
    if manual and manual != "auto":
        return manual
    if d["tipo"] == "sistema":
        return "sistema"
    nombre = d["nombre"].lower()
    if d["tipo"] == "auriculares":
        return "auriculares"
    if d["tipo"] == "mando" or "xbox" in nombre or "controller" in nombre:
        return "mando"
    if d["tipo"] == "bluetooth":
        if any(r in nombre for r in RATONES):
            return "raton"
        if any(t in nombre for t in TECLADOS):
            return "teclado"
        if any(a in nombre for a in ALTAVOCES):
            return "altavoz"
        if any(m in nombre for m in MOVILES):
            return "movil"
    return "generico"


def dibujar_icono(p, tipo, color, grosor=6.5):
    """Dibuja el icono sobre una cuadrícula de 100 x 100."""
    c = QColor(color)
    lapiz = QPen(c, grosor)
    lapiz.setCapStyle(Qt.RoundCap)
    lapiz.setJoinStyle(Qt.RoundJoin)
    p.setPen(lapiz)
    p.setBrush(Qt.NoBrush)

    if tipo == "auriculares":
        banda = QPainterPath()
        banda.moveTo(20, 56)
        banda.lineTo(20, 50)
        banda.arcTo(QRectF(20, 20, 60, 60), 180, -180)
        banda.lineTo(80, 56)
        p.drawPath(banda)
        p.setBrush(c)
        p.drawRoundedRect(QRectF(13, 54, 15, 28), 6.5, 6.5)
        p.drawRoundedRect(QRectF(72, 54, 15, 28), 6.5, 6.5)

    elif tipo == "mando":
        p.save()
        p.translate(4, 3)
        p.scale(0.92, 0.92)
        cuerpo = QPainterPath()
        cuerpo.moveTo(28, 24)
        cuerpo.lineTo(72, 24)
        cuerpo.cubicTo(84, 24, 92, 32, 94, 46)
        cuerpo.lineTo(96, 66)
        cuerpo.cubicTo(97, 76, 92, 82, 85, 82)
        cuerpo.cubicTo(79, 82, 75, 78, 71, 72)
        cuerpo.cubicTo(67, 66, 60, 64, 50, 64)
        cuerpo.cubicTo(40, 64, 33, 66, 29, 72)
        cuerpo.cubicTo(25, 78, 21, 82, 15, 82)
        cuerpo.cubicTo(8, 82, 3, 76, 4, 66)
        cuerpo.lineTo(6, 46)
        cuerpo.cubicTo(8, 32, 16, 24, 28, 24)
        cuerpo.closeSubpath()
        p.drawPath(cuerpo)
        p.drawLine(28, 38, 28, 54)
        p.drawLine(20, 46, 36, 46)
        p.setPen(Qt.NoPen)
        p.setBrush(c)
        for x, y in ((72, 38), (79, 46), (65, 46), (72, 54)):
            p.drawEllipse(QPointF(x, y), 2.8, 2.8)
        p.restore()

    elif tipo == "movil":
        p.drawRoundedRect(QRectF(28, 10, 44, 80), 11, 11)
        p.drawLine(39, 66, 61, 66)
        p.drawLine(39, 76, 61, 76)
        p.setPen(Qt.NoPen)
        p.setBrush(c)
        p.drawEllipse(QPointF(60, 24), 3, 3)

    elif tipo == "raton":
        p.drawRoundedRect(QRectF(28, 14, 44, 72), 20, 20)
        p.drawLine(50, 14, 50, 42)
        p.drawLine(28, 42, 72, 42)
        p.setPen(Qt.NoPen)
        p.setBrush(c)
        p.drawRoundedRect(QRectF(47, 23, 6, 12), 3, 3)

    elif tipo == "teclado":
        p.drawRoundedRect(QRectF(10, 28, 80, 44), 8, 8)
        p.setPen(Qt.NoPen)
        p.setBrush(c)
        for fila_y in (38, 48, 58):
            cols = (20, 32, 44, 56, 68, 76) if fila_y < 58 else (20, 34, 64, 76)
            for kx in cols:
                w_k = 24 if (fila_y == 58 and kx == 34) else 7
                p.drawRoundedRect(QRectF(kx, fila_y, w_k, 5), 2, 2)

    elif tipo == "altavoz":
        p.drawRoundedRect(QRectF(26, 12, 48, 76), 10, 10)
        p.drawEllipse(QPointF(50, 32), 7, 7)
        p.drawEllipse(QPointF(50, 62), 14, 14)
        p.setPen(Qt.NoPen)
        p.setBrush(c)
        p.drawEllipse(QPointF(50, 62), 4.5, 4.5)

    elif tipo == "sistema":
        p.drawRoundedRect(QRectF(16, 20, 68, 46), 6, 6)
        p.drawLine(10, 74, 90, 74)

    else:                                  # genérico (Bluetooth)
        runa = QPainterPath()
        runa.moveTo(34, 34)
        runa.lineTo(66, 66)
        runa.lineTo(50, 82)
        runa.lineTo(50, 18)
        runa.lineTo(66, 34)
        runa.lineTo(34, 66)
        p.drawPath(runa)



from PySide6.QtGui import QPainter, QPolygonF


def dibujar_logo(p, acento="#0078D4", verde="#34C759", fondo="#202020"):
    """Logo de la aplicación sobre una cuadrícula de 100 x 100."""
    p.setRenderHint(QPainter.Antialiasing)
    # Fondo con marco, como las ventanas de la app
    p.setPen(QPen(QColor(acento), 5))
    p.setBrush(QColor(fondo))
    p.drawRoundedRect(QRectF(4, 4, 92, 92), 22, 22)
    # Batería
    lapiz = QPen(QColor(acento), 6.5)
    lapiz.setJoinStyle(Qt.RoundJoin)
    p.setPen(lapiz)
    p.setBrush(Qt.NoBrush)
    p.drawRoundedRect(QRectF(20, 33, 54, 34), 9, 9)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(acento))
    p.drawRoundedRect(QRectF(77, 44, 6, 12), 3, 3)
    # Nivel
    p.setBrush(QColor(verde))
    p.drawRoundedRect(QRectF(27, 40, 34, 20), 4, 4)
    # Rayo
    p.setBrush(QColor("#FFFFFF"))
    p.drawPolygon(QPolygonF([QPointF(53, 39), QPointF(44, 52),
                             QPointF(50, 52), QPointF(47, 61),
                             QPointF(59, 47), QPointF(53, 47),
                             QPointF(56, 39)]))