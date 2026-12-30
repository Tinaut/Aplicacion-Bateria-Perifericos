import sys
import threading

from PySide6.QtCore import QObject, QPointF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QIcon, QPainter, QPixmap, QPolygonF
from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon

import bateria_core
from ajustes import AJ
from temas import aplicar_estilo_menu

INTERVALO_S = 5           # cada cuántos segundos se leen las baterías
AZUL, VERDE, GRIS, AMBAR = "#0078D4", "#107C10", "#5C5C5C", "#F5A623"
LETRAS = {"Lleno": "L", "Medio": "M", "Bajo": "B", "Muy bajo": "!"}


def es_mando(d):
    nombre = d["nombre"].lower()
    return d["tipo"] == "mando" or "xbox" in nombre or "controller" in nombre


def es_bajo(d):
    if d["nivel"] is not None:
        umbral = d.get("umbral_bajo")
        if umbral is None:
            umbral = AJ.get("umbral_bajo")
        return d["nivel"] <= umbral
    return d["nivel_texto"] in ("Bajo", "Muy bajo")


def fondo(d):
    if d["tipo"] == "auriculares":
        return AZUL
    if es_mando(d):
        return VERDE
    return GRIS


def texto_icono(d):
    """Devuelve (texto, dibujar_rayo)."""
    if d["estado"] == "Cargando":
        return "", True
    if d["nivel"] is not None:
        return str(d["nivel"]), False
    if d["nivel_texto"]:
        return LETRAS.get(d["nivel_texto"], "?"), False
    if d["estado"] == "Por cable":
        return "C", False
    return "?", False


def dibujar(d):
    pm = QPixmap(64, 64)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    bajo = es_bajo(d)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(AMBAR if bajo else fondo(d)))
    p.drawRoundedRect(0, 0, 64, 64, 14, 14)

    texto, rayo = texto_icono(d)
    if rayo:
        p.setBrush(QColor("#FFD84D"))
        p.drawPolygon(QPolygonF([QPointF(38, 4), QPointF(14, 36),
                                 QPointF(29, 36), QPointF(24, 60),
                                 QPointF(50, 26), QPointF(35, 26),
                                 QPointF(42, 4)]))
    else:
        fuente = QFont("Segoe UI")
        fuente.setBold(True)
        fuente.setPixelSize(44 if len(texto) <= 2 else 32)
        p.setFont(fuente)
        p.setPen(QColor("#1F1F1F" if bajo else "#FFFFFF"))
        p.drawText(pm.rect(), Qt.AlignCenter, texto)
    p.end()
    return QIcon(pm)


def linea(d):
    if d["estado"] == "Cargando":
        return f"{d['nombre']}: Cargando"
    if d["nivel"] is not None:
        return f"{d['nombre']}: {d['nivel']}% ({d['estado']})"
    if d["nivel_texto"]:
        return f"{d['nombre']}: {d['nivel_texto']} ({d['estado']})"
    return f"{d['nombre']}: {d['estado']}"


class Lector(QObject):
    """Lee las baterías en un hilo aparte para no bloquear nada."""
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
                datos = bateria_core.obtener_dispositivos(
                    incluir_sistema=AJ.get("mostrar_bateria_sistema"))
            except Exception:
                datos = []
            self.nuevos.emit(datos)
            self._ahora.wait(INTERVALO_S)
            self._ahora.clear()

    def actualizar_ya(self):
        bateria_core.forzar_bluetooth()
        self._ahora.set()

    def parar(self):
        self._parar.set()
        self._ahora.set()


class Bandeja(QObject):
    def __init__(self, lector, al_salir=None, al_mostrar_indicador=None,
                 indicador_pausado=None):
        super().__init__()
        self._lector = lector
        self._al_salir = al_salir or QApplication.quit
        self._al_mostrar_indicador = al_mostrar_indicador
        self._indicador_pausado = indicador_pausado or (lambda: False)
        self._iconos = {}      # clave -> (QSystemTrayIcon, QMenu)

    def _crear(self, icono):
        menu = aplicar_estilo_menu(QMenu())
        menu.aboutToShow.connect(lambda m=menu: self._actualizar_menu(m))
        menu.addAction("Actualizar ahora", self._lector.actualizar_ya)
        if self._al_mostrar_indicador is not None:
            act_mostrar = menu.addAction(
                "Mostrar indicador ahora", self._al_mostrar_indicador)
            act_mostrar.setVisible(bool(self._indicador_pausado()))
            menu._act_mostrar_indicador = act_mostrar
        menu.addSeparator()
        menu.addAction("Salir", self._al_salir)
        ti = QSystemTrayIcon(icono, self)
        ti.setContextMenu(menu)
        ti.show()
        return ti, menu

    def _actualizar_menu(self, menu):
        aplicar_estilo_menu(menu)
        act = getattr(menu, "_act_mostrar_indicador", None)
        if act is not None:
            act.setVisible(bool(self._indicador_pausado()))

    def _clave(self, d):
        if d.get("vacio"):
            return "vacio"
        if d.get("id"):
            return f"{d['tipo']}|{d['id']}"
        return f"{d['tipo']}|{d['nombre']}"

    def _prioridad_nivel(self, d):
        if d["nivel"] is not None:
            return d["nivel"]
        return {"Muy bajo": 10, "Bajo": 30, "Medio": 60, "Lleno": 100}.get(
            d.get("nivel_texto"), 101)

    def actualizar(self, dispositivos):
        if not dispositivos:
            dispositivos = [{"nombre": "Sin dispositivos", "tipo": "otro",
                             "nivel": None, "nivel_texto": None,
                             "estado": "—", "vacio": True}]
        elif AJ.get("bandeja_resumen"):
            principal_d = min(dispositivos, key=self._prioridad_nivel)
            tooltip = "\n".join(linea(d) for d in dispositivos)
            claves = {"resumen"}
            if "resumen" not in self._iconos:
                self._iconos["resumen"] = self._crear(dibujar(principal_d))
            ti, _ = self._iconos["resumen"]
            ti.setIcon(dibujar(principal_d))
            ti.setToolTip(tooltip)
            for clave in list(self._iconos):
                if clave not in claves:
                    ti_old, menu_old = self._iconos.pop(clave)
                    ti_old.hide()
                    ti_old.deleteLater()
                    menu_old.deleteLater()
            return

        claves = set()
        for d in dispositivos:
            clave = self._clave(d)
            claves.add(clave)
            if clave not in self._iconos:
                self._iconos[clave] = self._crear(dibujar(d))
            ti, _ = self._iconos[clave]
            ti.setIcon(dibujar(d))
            ti.setToolTip(d["nombre"] if d.get("vacio") else linea(d))
        for clave in list(self._iconos):
            if clave not in claves:
                ti, menu = self._iconos.pop(clave)
                ti.hide()
                ti.deleteLater()
                menu.deleteLater()


def main():
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    if not QSystemTrayIcon.isSystemTrayAvailable():
        print("La bandeja del sistema no está disponible.")
        sys.exit(1)

    lector = Lector()
    bandeja = Bandeja(lector)
    lector.nuevos.connect(bandeja.actualizar)
    app.aboutToQuit.connect(lector.parar)

    bandeja.actualizar([{"nombre": "Leyendo…", "tipo": "otro", "nivel": None,
                         "nivel_texto": None, "estado": "…", "vacio": True}])
    lector.iniciar()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()