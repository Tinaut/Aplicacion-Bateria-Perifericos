import sys

from PySide6.QtCore import QObject, Qt, QTimer, Signal, Slot
from PySide6.QtWidgets import QApplication, QSystemTrayIcon

from ajustes import AJ
from bandeja import Bandeja, Lector
from indicador import Indicador, SeguidorInicio
from panel import Panel
from ventanas import Aviso, Tarjeta
from widgets_ui import EV, reproducir


class IndicadorClicable(Indicador):
    clicado = Signal()
    entrado = Signal()
    salido = Signal()

    def enterEvent(self, e):
        self.entrado.emit()
        super().enterEvent(e)

    def leaveEvent(self, e):
        self.salido.emit()
        super().leaveEvent(e)

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.LeftButton:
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
    nombre = d["nombre"].lower()
    if d["tipo"] == "mando" or "xbox" in nombre or "controller" in nombre:
        return "mando"
    return f"{d['tipo']}|{d['nombre']}"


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

    def evento(self, tipo, nombre=None):
        if AJ.get("sonido"):
            reproducir(tipo)
        if AJ.get("efecto") == "parpadeo":
            self._ventana.parpadear()
        if nombre and AJ.get("avisar_conexion"):
            titulo = ("Dispositivo conectado" if tipo == "conectado"
                      else "Dispositivo desconectado")
            self._aviso.mostrar(titulo, nombre, tipo)

    def probar(self):
        self.evento("conectado", "Dispositivo de prueba")

    def _avisos(self, lista):
        umbral = AJ.get("umbral_bajo")
        for d in lista:
            if not d.get("conectado", True):
                continue
            if d["nivel"] is None or d["nivel"] < 0:
                continue
            clave = f"{d['tipo']}|{d['nombre']}"
            if d["estado"] == "Cargando" or d["nivel"] > umbral + 3:
                self._avisados.discard(clave)   # se rearma el aviso
                continue
            if d["nivel"] <= umbral and clave not in self._avisados:
                self._avisados.add(clave)
                if AJ.get("notificar_bateria_baja"):
                    self._aviso.mostrar("Batería baja",
                                        f"{d['nombre']}: {d['nivel']}%")

    @Slot(list)
    def repartir(self, lista):
        self._eventos(lista)
        self._avisos(lista)
        if lista == self._ultima:      # nada ha cambiado: no se redibuja
            return
        self._ultima = [dict(d) for d in lista]
        self._actual = self._ultima
        conectados = [d for d in lista if d.get("conectado", True)]
        desconectados = [d for d in lista if not d.get("conectado", True)]
        ocultos = set(AJ.get("ocultos"))
        visibles = [d for d in conectados if clave_evento(d) not in ocultos]
        self._bandeja.actualizar(conectados)
        self._ventana.mostrar(visibles)
        self._tarjeta.actualizar(conectados)
        self._panel.actualizar(conectados, desconectados)

    def releer(self):
        """Vuelve a pintar con la última lectura (p. ej. si cambia el tema)."""
        if self._actual is None:
            return
        lista = [dict(d) for d in self._actual]
        self._ultima = None
        self.repartir(lista)


def main():
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    if not QSystemTrayIcon.isSystemTrayAvailable():
        print("La bandeja del sistema no está disponible.")
        sys.exit(1)

    lector = Lector()
    bandeja = BandejaClicable(lector)
    seguidor = SeguidorInicio()
    ventana = IndicadorClicable(lector)
    panel = Panel(lector)
    tarjeta = Tarjeta()
    aviso = Aviso()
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
            ventana.setVisible(AJ.get("mostrar_indicador"))
            ocultar_tarjeta()
        elif clave in ("umbral_bajo", "ocultos"):
            distribuidor.releer()
        elif clave == "opacidad":
            for w in (ventana, tarjeta, panel):
                w.update()
        elif clave in ("tema", "acento", "estilo", "efecto",
                       "color_alta", "color_media", "color_baja"):
            distribuidor.releer()
            QTimer.singleShot(0, panel.reconstruir)   # tras el clic actual
            ventana.update()
            tarjeta.update()

    AJ.cambiado.connect(al_cambiar_ajuste)
    EV.probar.connect(distribuidor.probar)
    lector.nuevos.connect(distribuidor.repartir)
    seguidor.posicion.connect(ventana.al_cambiar_inicio)
    ventana.entrado.connect(espera.start)
    ventana.salido.connect(ocultar_tarjeta)
    ventana.clicado.connect(ocultar_tarjeta)
    ventana.clicado.connect(panel.abrir)
    bandeja.clicado.connect(panel.abrir)
    app.aboutToQuit.connect(lector.parar)
    app.aboutToQuit.connect(seguidor.parar)
    app.aboutToQuit.connect(ventana.cerrar_hook)

    bandeja.actualizar([{"nombre": "Leyendo…", "tipo": "otro", "nivel": None,
                         "nivel_texto": None, "estado": "…", "vacio": True}])
    if AJ.get("mostrar_indicador"):
        ventana.show()
    lector.iniciar()
    seguidor.iniciar()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()