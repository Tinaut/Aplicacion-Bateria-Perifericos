import ctypes
from ctypes import wintypes
import os
import sys
import time

from PySide6.QtCore import QAbstractNativeEventFilter, QObject, Qt, QTimer, Signal, Slot
from PySide6.QtWidgets import QApplication, QSystemTrayIcon

from ajustes import AJ, sincronizar_inicio
from bandeja import Bandeja, Lector
from indicador import Indicador, SeguidorInicio, en_pantalla_completa
from panel import Panel
from temas import aplicar_desenfoque_win11
from ventanas import Aviso, Tarjeta
from widgets import (ANCHO_AVISO, ANCHO_PANEL, ANCHO_TARJETA, EV,
                     MARGEN_SCROLL, SEGUNDOS_AVISO, clave_evento, fraccion,
                     reproducir, subtitulo_html)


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


def _texto_tiempo(ts):
    seg = max(0, int(time.time() - ts))
    if seg < 60:
        return "recién"
    if seg < 3600:
        return f"hace {seg // 60} min"
    if seg < 86400:
        return f"hace {seg // 3600} h"
    return f"hace {seg // 86400} d"


def _estimar_restante(reg, nivel_actual):
    """Estima la autonomía restante a partir de los puntos de descarga."""
    puntos = reg.get("puntos") or []
    if len(puntos) < 2:
        return None
    dt = puntos[-1][0] - puntos[0][0]
    dn = puntos[0][1] - puntos[-1][1]
    if dt < 600 or dn < 2:
        return None
    tasa = dn / (dt / 3600.0)
    if tasa <= 0:
        return None
    horas = nivel_actual / tasa
    if not (0.1 <= horas <= 200):
        return None
    mins = int(round(horas * 60))
    if mins < 60:
        return f"~{mins} min"
    if mins % 60 == 0 or horas >= 10:
        return f"~{int(round(horas))} h"
    return f"~{mins // 60} h {mins % 60:02d} min"


def _registrar_historial(lista):
    hist = dict(AJ.get("historial") or {})
    cambio = False
    ahora = int(time.time())
    for d in lista:
        if not d.get("conectado", True):
            continue
        clave = clave_evento(d)
        reg = dict(hist.get(clave, {}))
        mod = False
        if ahora - reg.get("ultima_vez", 0) >= 900:
            reg["ultima_vez"] = ahora
            mod = True
        if d.get("nivel") is not None:
            nivel = int(d["nivel"])
            if nivel >= 98 or (d.get("estado") == "Cargando" and nivel >= 95):
                if reg.get("ultima_carga") != ahora:
                    reg["ultima_carga"] = ahora
                    mod = True
            if d.get("estado") == "Cargando":
                if reg.get("puntos"):
                    reg["puntos"] = []
                    mod = True
            elif nivel >= 0:
                puntos = [p for p in (reg.get("puntos") or [])
                          if ahora - p[0] <= 14400]
                if puntos and nivel > puntos[-1][1] + 3:
                    puntos = [[ahora, nivel]]
                    mod = True
                elif (not puntos or puntos[-1][1] != nivel
                      or ahora - puntos[-1][0] >= 600):
                    puntos.append([ahora, nivel])
                    puntos = puntos[-24:]
                    mod = True
                if mod:
                    reg["puntos"] = puntos
        if mod:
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
        self._criticos_avisados = set()
        self._cargando_prev = set()
        self._cargando_conocido = {}
        self._carga_completa_avisados = set()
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
        alias = AJ.get("alias") or {}
        silenciado = self._silenciado()
        for d in lista:
            clave = clave_evento(d)
            if not d.get("conectado", True):
                self._cargando_conocido.pop(clave, None)
                continue
            nombre = alias.get(clave, d["nombre"])
            cargando = d["estado"] == "Cargando"
            prev_cargando = self._cargando_conocido.get(clave)
            self._cargando_conocido[clave] = cargando
            if prev_cargando is False and cargando:
                self._carga_completa_avisados.discard(clave)
                if not silenciado and AJ.get("avisar_carga_completa"):
                    if AJ.get("sonido"):
                        reproducir("conectado")
                    self._aviso.mostrar(
                        "Cargando",
                        f"{nombre}: carga iniciada",
                        "cargando",
                        pantalla=self._ventana.pantalla_actual())
            elif prev_cargando is True and not cargando:
                if d["nivel"] is not None and d["nivel"] >= 98:
                    self._carga_completa_avisados.add(clave)
                    if not silenciado and AJ.get("avisar_carga_completa"):
                        if AJ.get("sonido"):
                            reproducir("carga_completa")
                        self._aviso.mostrar(
                            "Carga completa",
                            f"{nombre}: batería lista al {d['nivel']}%",
                            "carga_completa",
                            pantalla=self._ventana.pantalla_actual())
                elif not silenciado and AJ.get("avisar_carga_completa"):
                    if AJ.get("sonido"):
                        reproducir("retirado")
                    detalle = (f"{nombre}: carga detenida ({d['nivel']}%)"
                               if d["nivel"] is not None and d["nivel"] >= 0
                               else f"{nombre}: carga detenida")
                    self._aviso.mostrar(
                        "Carga detenida",
                        detalle,
                        "retirado",
                        pantalla=self._ventana.pantalla_actual())
            if cargando:
                self._cargando_prev.add(clave)
                self._avisados.discard(clave)   # se rearma el aviso de batería baja
                self._criticos_avisados.discard(clave)
                continue
            if d["nivel"] is None or d["nivel"] < 0:
                continue
            if (clave in self._cargando_prev
                    and d["nivel"] >= 98
                    and clave not in self._carga_completa_avisados):
                self._carga_completa_avisados.add(clave)
                self._cargando_prev.discard(clave)
                if not silenciado and AJ.get("avisar_carga_completa"):
                    if AJ.get("sonido"):
                        reproducir("carga_completa")
                    self._aviso.mostrar(
                        "Carga completa",
                        f"{nombre}: batería lista al {d['nivel']}%",
                        "carga_completa",
                        pantalla=self._ventana.pantalla_actual())
            elif d["nivel"] < 90:
                self._cargando_prev.discard(clave)
                self._carga_completa_avisados.discard(clave)
            umbral = umbrales.get(clave, umbral_global)
            if d["nivel"] > umbral + 3:
                self._avisados.discard(clave)   # se rearma el aviso
            if d["nivel"] > 13:
                self._criticos_avisados.discard(clave)
            if d["nivel"] <= 10 and clave not in self._criticos_avisados:
                self._criticos_avisados.add(clave)
                self._avisados.add(clave)
                if not silenciado and AJ.get("notificar_bateria_baja"):
                    if AJ.get("efecto") == "parpadeo":
                        self._ventana.parpadear()
                    self._aviso.mostrar(
                        "Batería crítica",
                        f"{nombre}: {d['nivel']}% — conéctalo pronto",
                        pantalla=self._ventana.pantalla_actual())
                continue
            if d["nivel"] <= umbral and clave not in self._avisados:
                if silenciado:
                    continue
                self._avisados.add(clave)
                if AJ.get("notificar_bateria_baja"):
                    self._aviso.mostrar(
                        "Batería baja", f"{nombre}: {d['nivel']}%",
                        pantalla=self._ventana.pantalla_actual())

    def _aplicar_preferencias(self, lista):
        alias = AJ.get("alias") or {}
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
            reg_h = hist.get(clave, {})
            uc = reg_h.get("ultima_carga")
            if uc:
                copia["ultima_carga"] = _texto_tiempo(uc)
            uv = reg_h.get("ultima_vez")
            if uv:
                copia["ultima_vez"] = _texto_tiempo(uv)
            if (copia.get("conectado", True)
                    and copia.get("estado") != "Cargando"
                    and copia.get("nivel") is not None):
                est = _estimar_restante(reg_h, int(copia["nivel"]))
                if est:
                    copia["restante"] = est
            salida.append((pos_orden.get(clave, len(orden) + idx), copia))
        salida.sort(key=lambda par: par[0])
        return [par[1] for par in salida]

    def _pintar(self, lista):
        lista = self._aplicar_preferencias(lista)
        conectados = [d for d in lista if d.get("conectado", True)]
        ignorados = set(AJ.get("ignorados") or [])
        desconectados = [d for d in lista
                         if not d.get("conectado", True)
                         and clave_evento(d) not in ignorados]
        ocultos = set(AJ.get("ocultos") or [])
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
        elif clave in ("umbral_bajo", "ocultos", "ignorados", "bandeja_resumen",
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
                       "color_alta", "color_media", "color_baja", "lote"):
            if clave in ("tema", "estilo", "lote"):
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