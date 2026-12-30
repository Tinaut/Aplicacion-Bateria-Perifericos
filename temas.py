from types import SimpleNamespace

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPen

from ajustes import AJ, windows_usa_tema_oscuro

ACENTOS = [("Azul", "#0078D4"), ("Verde", "#34C759"), ("Morado", "#8E5CF7"),
           ("Rosa", "#E8548C"), ("Naranja", "#F5A623"), ("Turquesa", "#1FB6C1")]
TEMAS = (("oscuro", "Oscuro"), ("claro", "Claro"),
         ("windows", "Igual que Windows"))
ESTILOS = (("marco", "Con marco"), ("sin_bordes", "Sin bordes"),
           ("capsula", "Cápsula"))

_OSCURO = dict(fondo="#202020", fila="#2B2B2B", cuadro="#242424",
               tabs="#1A1A1A", tabs_borde="#333333", pestana_activa="#1E1E1E",
               hover="#3A3A3A", texto="#FFFFFF", suave="#A0A0A0",
               apagado="#6E6E6E", nombre_desc="#B0B0B0", bateria="#CFCFCF",
               ranura="#4A4A4A")
_CLARO = dict(fondo="#F5F5F5", fila="#FFFFFF", cuadro="#E4E4E4",
              tabs="#E8E8E8", tabs_borde="#D0D0D0", pestana_activa="#FFFFFF",
              hover="#DADADA", texto="#1F1F1F", suave="#5F5F5F",
              apagado="#8C8C8C", nombre_desc="#555555", bateria="#4A4A4A",
              ranura="#C8C8C8")


def tema():
    """Colores actuales según los ajustes."""
    modo = AJ.get("tema")
    oscuro = windows_usa_tema_oscuro() if modo == "windows" else modo != "claro"
    t = SimpleNamespace(**(_OSCURO if oscuro else _CLARO))
    t.oscuro = oscuro
    t.acento = AJ.get("acento")
    t.estilo = AJ.get("estilo")
    t.opacidad = max(0.3, min(1.0, AJ.get("opacidad") / 100))
    return t


def pintar_fondo(widget, total=False, destello=False):
    """Fondo de las ventanas. 'total' redondea del todo en cápsula."""
    t = tema()
    p = QPainter(widget)
    p.setRenderHint(QPainter.Antialiasing)
    if t.estilo == "capsula":
        radio = min(widget.width(), widget.height()) / 2 if total else 18
    else:
        radio = 8 if total else 10
    zona = QRectF(widget.rect()).adjusted(2, 2, -2, -2)
    # Sombra sutil exterior para separar la ventana del fondo (estilo Win11)
    sombra = QColor(0, 0, 0, 55 if t.oscuro else 30)
    p.setBrush(Qt.NoBrush)
    p.setPen(QPen(sombra, 2.0))
    p.drawRoundedRect(zona.adjusted(-0.8, -0.5, 0.8, 1.2), radio + 0.5, radio + 0.5)

    fondo = QColor(t.fondo)
    fondo.setAlphaF(t.opacidad)
    p.setBrush(fondo)
    if t.estilo == "sin_bordes":
        borde_sutil = QColor(255, 255, 255, 26) if t.oscuro else QColor(0, 0, 0, 22)
        p.setPen(QPen(borde_sutil, 1.0))
    else:
        p.setPen(QPen(QColor(t.acento), 1.5))
    p.drawRoundedRect(zona, radio, radio)
    if destello:
        intensidad = float(destello) if not isinstance(destello, bool) else 1.0
        brillo = QColor(t.acento)
        brillo.setAlphaF(max(0.0, min(1.0, 0.45 * intensidad)))
        p.setBrush(brillo)
        p.setPen(QPen(QColor(t.acento), 2.5))
        p.drawRoundedRect(zona, radio, radio)


UMBRAL_MEDIO = 50
PALETA_NIVELES = ["#34C759", "#F5A623", "#E5484D",
                  "#0078D4", "#8E5CF7", "#9AA0A6"]


def color_nivel(nivel, nivel_texto=None, umbral=None):
    """Color de la batería según su nivel: baja, media o alta."""
    if umbral is None:
        umbral = AJ.get("umbral_bajo")
    if nivel is not None:
        if nivel <= umbral:
            clave = "color_baja"
        elif nivel <= UMBRAL_MEDIO:
            clave = "color_media"
        else:
            clave = "color_alta"
    else:
        clave = {"Lleno": "color_alta",
                 "Medio": "color_media"}.get(nivel_texto, "color_baja")
    return AJ.get(clave)