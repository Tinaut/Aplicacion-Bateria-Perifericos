import ctypes
from ctypes import wintypes
import sys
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
    blur = bool(AJ.get("desenfoque_win11")) and not total
    if t.estilo == "capsula":
        radio = min(widget.width(), widget.height()) / 2 if total else 18
    else:
        radio = 8 if total else 10
    if blur:
        zona = QRectF(widget.rect()).adjusted(0.75, 0.75, -0.75, -0.75)
    else:
        zona = QRectF(widget.rect()).adjusted(2, 2, -2, -2)
        # Sombra sutil exterior para separar la ventana del fondo (estilo Win11)
        sombra = QColor(0, 0, 0, 55 if t.oscuro else 30)
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(sombra, 2.0))
        p.drawRoundedRect(zona.adjusted(-0.8, -0.5, 0.8, 1.2), radio + 0.5, radio + 0.5)

    fondo = QColor(t.fondo)
    opacidad = min(t.opacidad, 0.48) if blur else t.opacidad
    fondo.setAlphaF(opacidad)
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


def aplicar_estilo_menu(menu):
    """Aplica a un QMenu los colores, bordes y acento del tema actual."""
    t = tema()
    borde = t.acento if t.estilo != "sin_bordes" else (
        "#3A3A3A" if t.oscuro else "#D0D0D0")
    menu.setAttribute(Qt.WA_TranslucentBackground)
    menu.setWindowFlags(menu.windowFlags() | Qt.NoDropShadowWindowHint)
    menu.setStyleSheet(
        f"QMenu {{ background-color: {t.fondo}; color: {t.texto};"
        f" border: 1.5px solid {borde}; border-radius: 8px; padding: 5px; }}"
        "QMenu::item { padding: 6px 24px 6px 12px; border-radius: 6px;"
        " font-size: 13px; background: transparent; }"
        f"QMenu::item:selected {{ background-color: {t.hover}; }}"
        f"QMenu::separator {{ height: 1px; background: {t.tabs_borde};"
        " margin: 4px 8px; }}"
        f"QMenu::indicator {{ width: 10px; height: 10px; margin-left: 6px;"
        f" border-radius: 5px; border: 1.5px solid {t.suave}; }}"
        f"QMenu::indicator:checked {{ background-color: {t.acento};"
        f" border-color: {t.acento}; }}")
    return menu


def aplicar_estilo_dialogo(dlg):
    """Aplica el tema actual a un QInputDialog."""
    t = tema()
    borde = t.acento if t.estilo != "sin_bordes" else t.tabs_borde
    dlg.setStyleSheet(
        f"QDialog {{ background-color: {t.fondo}; color: {t.texto};"
        f" border: 1px solid {borde}; }}"
        f"QLabel {{ color: {t.texto}; font-size: 13px; }}"
        f"QLineEdit, QSpinBox {{ background-color: {t.fila}; color: {t.texto};"
        f" border: 1.5px solid {t.tabs_borde}; border-radius: 6px;"
        " padding: 5px 8px; font-size: 13px; }"
        f"QLineEdit:focus, QSpinBox:focus {{ border-color: {t.acento}; }}"
        f"QPushButton {{ background-color: {t.tabs}; color: {t.texto};"
        f" border: 1.5px solid {t.tabs_borde}; border-radius: 6px;"
        " padding: 5px 14px; font-size: 13px; }"
        f"QPushButton:hover {{ background-color: {t.hover};"
        f" border-color: {t.acento}; }}")
    return dlg


def actualizar_region_win11(widget, total=False):
    """Recorta el HWND al borde redondeado para que el blur Acrylic no sobresalga."""
    try:
        if sys.getwindowsversion().build < 22000:
            return
        hwnd = int(widget.winId())
        user32 = ctypes.windll.user32
        if not AJ.get("desenfoque_win11"):
            user32.SetWindowRgn(hwnd, 0, True)
            return
        w_log, h_log = widget.width(), widget.height()
        if w_log <= 0 or h_log <= 0:
            return
        dpr = float(widget.devicePixelRatioF() or 1.0)
        w = max(1, int(round(w_log * dpr)))
        h = max(1, int(round(h_log * dpr)))
        t = tema()
        if t.estilo == "capsula":
            radio = min(w_log, h_log) / 2.0 if total else 18.0
        else:
            radio = 8.0 if total else 10.0
        diam = max(2, int(round(radio * 2.0 * dpr)))
        hrgn = ctypes.windll.gdi32.CreateRoundRectRgn(0, 0, w + 1, h + 1, diam, diam)
        if hrgn:
            if not user32.SetWindowRgn(hwnd, hrgn, True):
                ctypes.windll.gdi32.DeleteObject(hrgn)
    except Exception:
        pass


def aplicar_desenfoque_win11(widget):
    """Activa o desactiva el efecto Acrylic nativo en Windows 11 (build >= 22000)."""
    try:
        if sys.getwindowsversion().build < 22000:
            return
        dwmapi = ctypes.windll.dwmapi
        hwnd = int(widget.winId())
        oscuro = ctypes.c_int(1 if tema().oscuro else 0)
        dwmapi.DwmSetWindowAttribute(
            hwnd, 20, ctypes.byref(oscuro), ctypes.sizeof(oscuro))
        activo = bool(AJ.get("desenfoque_win11"))
        # 33 = DWMWA_WINDOW_CORNER_PREFERENCE: 2 = DWMWCP_ROUND, 0 = DWMWCP_DEFAULT
        esquinas = ctypes.c_int(2 if activo else 0)
        dwmapi.DwmSetWindowAttribute(
            hwnd, 33, ctypes.byref(esquinas), ctypes.sizeof(esquinas))
        # 3 = DWMSBT_TRANSIENTWINDOW (Acrylic), 1 = DWMSBT_NONE
        tipo = ctypes.c_int(3 if activo else 1)
        dwmapi.DwmSetWindowAttribute(
            hwnd, 38, ctypes.byref(tipo), ctypes.sizeof(tipo))
        actualizar_region_win11(widget)
    except Exception:
        pass