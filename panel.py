import ctypes
from ctypes import wintypes
import os
import time

import shiboken6
from PySide6.QtCore import QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QCursor, QPainter, QPen
from PySide6.QtWidgets import (QApplication, QButtonGroup, QDialog, QFrame,
                               QHBoxLayout, QInputDialog, QLabel, QMenu,
                               QMessageBox, QPlainTextEdit, QPushButton,
                               QScrollArea, QSizePolicy, QVBoxLayout, QWidget)

from ajustes import AJ, inicio_activado, poner_inicio
from bateria_core import buscar_headsetcontrol, obtener_dispositivos
from iconos import ICONOS_DISPONIBLES, tipo_icono
from indicador import (ALERTA, VERDE_CARGA, _barras_de_tareas,
                       _estado_notificacion_windows, en_pantalla_completa,
                       texto_y_color)
from temas import (ESTILOS, TEMAS, actualizar_region_win11,
                   aplicar_estilo_dialogo, aplicar_estilo_menu, pintar_fondo,
                   tema)
from widgets import (ANCHO_PANEL, MARGEN_SCROLL, BarraNivel, CuadroIcono,
                     DescargaHC, IconoBateria, Interruptor, LogoApp, OjoVisible,
                     Segmentado, VistaPreviaIndicador, _animar_entrada,
                     bloque_ajuste, boton_icono, clave_evento, control_efecto,
                     control_opacidad, control_umbral, css_scroll, css_suave,
                     css_titulo, cuadro_icono, fila_ajuste, fraccion,
                     selector_acento, selector_niveles, selector_perfiles,
                     subtitulo_html, vaciar)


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
        tope = min(440, max(200, disponible - 240))
        h = max(200, min(int(h), tope))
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

        cab_con = QHBoxLayout()
        cab_con.setContentsMargins(0, 0, 0, 0)
        self._lbl_con = QLabel("CONECTADOS")
        self._lbl_con.setStyleSheet(
            f"color: {t.suave}; font-size: 11px; font-weight: bold;"
            "background: transparent;")
        cab_con.addWidget(self._lbl_con, 1)

        self._btn_mostrar_ocultos = QPushButton("Mostrar ocultos")
        self._btn_mostrar_ocultos.setCursor(Qt.PointingHandCursor)
        self._btn_mostrar_ocultos.setStyleSheet(
            f"QPushButton {{ color: {t.acento}; background: transparent;"
            " border: none; padding: 0; font-size: 11px; font-weight: 600; }"
            f"QPushButton:hover {{ color: {t.texto}; }}")
        self._btn_mostrar_ocultos.clicked.connect(
            lambda _=False: AJ.set("ocultos", []))
        self._btn_mostrar_ocultos.setVisible(bool(AJ.get("ocultos")))
        cab_con.addWidget(self._btn_mostrar_ocultos)
        lay.addLayout(cab_con)

        self._lista = QVBoxLayout()
        self._lista.setSpacing(8)
        lay.addLayout(self._lista)

        fila_desc = QHBoxLayout()
        fila_desc.setContentsMargins(0, 0, 0, 0)
        self._cab_desc = QPushButton()
        self._cab_desc.setCursor(Qt.PointingHandCursor)
        self._cab_desc.setStyleSheet(
            f"QPushButton {{ color: {t.suave}; background: transparent;"
            " border: none; padding: 2px 0; text-align: left; font-size: 13px; }"
            f"QPushButton:hover {{ color: {t.texto}; }}")
        self._cab_desc.clicked.connect(lambda _=False: self._alternar_desc())
        fila_desc.addWidget(self._cab_desc, 1, Qt.AlignLeft)

        self._btn_mostrar_ignorados = QPushButton("Mostrar ignorados")
        self._btn_mostrar_ignorados.setCursor(Qt.PointingHandCursor)
        self._btn_mostrar_ignorados.setStyleSheet(
            f"QPushButton {{ color: {t.acento}; background: transparent;"
            " border: none; padding: 0; font-size: 11px; font-weight: 600; }"
            f"QPushButton:hover {{ color: {t.texto}; }}")
        self._btn_mostrar_ignorados.clicked.connect(
            lambda _=False: AJ.set("ignorados", []))
        self._btn_mostrar_ignorados.setVisible(bool(AJ.get("ignorados")))
        fila_desc.addWidget(self._btn_mostrar_ignorados)
        lay.addLayout(fila_desc)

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

        sw_full = Interruptor(AJ.get("avisar_carga_completa"))
        sw_full.toggled.connect(
            lambda v: AJ.set("avisar_carga_completa", bool(v)))
        lay.addWidget(fila_ajuste(
            "Avisos de carga",
            "Avisa al empezar o dejar de cargar y al llegar al 100%.",
            sw_full))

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

        b_diag = QPushButton("Ver")
        b_diag.setCursor(Qt.PointingHandCursor)
        b_diag.setStyleSheet(
            f"QPushButton {{ color: {t.texto}; background: {t.tabs};"
            f" border: 1.5px solid {t.tabs_borde}; border-radius: 8px;"
            " padding: 7px 12px; font-size: 13px; }"
            f"QPushButton:hover {{ background: {t.hover}; border-color: {t.acento}; }}")
        b_diag.clicked.connect(lambda _=False: self._mostrar_diagnostico())
        lay.addWidget(fila_ajuste(
            "Diagnóstico del sistema",
            "Muestra dispositivos detectados, HeadsetControl y barras de tareas.",
            b_diag))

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
            "Perfiles rápidos",
            "Aplica una combinación de tema, estilo y opacidad en un clic.",
            selector_perfiles()))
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
        marco.setStyleSheet(
            f"#fila {{ background: {t.fila}; border-radius: 8px; }}"
            f"#fila:hover {{ background: {t.hover}; }}")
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
        centro.setSpacing(3)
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
        centro.addWidget(BarraNivel(fraccion(d), color))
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
            else:
                menu.addSeparator()
                menu.addAction("No mostrar en desconectados",
                               lambda: self._ignorar_desc(clave))
            menu.addSeparator()
            menu.addAction("Umbral de batería baja…",
                           lambda: self._cambiar_umbral_disp(d, clave))
            menu.exec(QCursor.pos())

        b = boton_icono("⋮", abrir_menu)
        b.setToolTip("Opciones del dispositivo")
        return b

    def _ignorar_desc(self, clave):
        ignorados = list(AJ.get("ignorados") or [])
        if clave not in ignorados:
            ignorados.append(clave)
            AJ.set("ignorados", ignorados)

    def _mostrar_diagnostico(self):
        t = tema()
        hc = buscar_headsetcontrol() or "No instalado"
        devs = (list(self._ultimo[0]) + list(self._ultimo[1])
                if self._ultimo is not None
                else obtener_dispositivos(incluir_sistema=AJ.get("mostrar_bateria_sistema")))
        lineas = [
            f"HeadsetControl: {hc}",
            f"QUNS Windows: {_estado_notificacion_windows()}",
            f"Barras de tareas: {len(_barras_de_tareas())}",
            "",
            f"Dispositivos ({len(devs)}):",
        ]
        for d in devs:
            lineas.append(
                f"- {d['nombre']} [{d['tipo']}] | {d['estado']} | "
                f"nivel={d.get('nivel')} | conectado={d.get('conectado', True)}")
        texto = "\n".join(lineas)
        dlg = QDialog(self)
        dlg.setWindowTitle("Diagnóstico del sistema")
        dlg.resize(420, 300)
        lay = QVBoxLayout(dlg)
        lay.setSpacing(10)
        caja = QPlainTextEdit(texto)
        caja.setReadOnly(True)
        caja.setStyleSheet(
            f"background: {t.fila}; color: {t.texto}; border: 1px solid {t.tabs_borde};"
            "border-radius: 6px; padding: 6px; font-family: Consolas, monospace; font-size: 12px;")
        lay.addWidget(caja, 1)
        btns = QHBoxLayout()
        b_copiar = QPushButton("Copiar")
        b_copiar.clicked.connect(lambda _=False: QApplication.clipboard().setText(texto))
        b_cerrar = QPushButton("Cerrar")
        b_cerrar.clicked.connect(dlg.accept)
        btns.addStretch(1)
        btns.addWidget(b_copiar)
        btns.addWidget(b_cerrar)
        lay.addLayout(btns)
        aplicar_estilo_dialogo(dlg)
        dlg.exec()
        QTimer.singleShot(0, lambda: self.abrir(pestana=1))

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
        if d.get("ultima_vez"):
            detalle += f" · visto {d['ultima_vez']}"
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
        if hasattr(self, "_lbl_con") and shiboken6.isValid(self._lbl_con):
            niveles = [int(d["nivel"]) for d in conectados
                       if d.get("nivel") is not None and d["nivel"] >= 0]
            if niveles:
                media = round(sum(niveles) / len(niveles))
                self._lbl_con.setText(f"CONECTADOS · Media {media}%")
            else:
                self._lbl_con.setText("CONECTADOS")
        if hasattr(self, "_btn_mostrar_ocultos") and shiboken6.isValid(self._btn_mostrar_ocultos):
            ocultos = AJ.get("ocultos") or []
            self._btn_mostrar_ocultos.setVisible(bool(ocultos))
            if ocultos:
                self._btn_mostrar_ocultos.setText(f"Mostrar ocultos ({len(ocultos)})")
        if hasattr(self, "_btn_mostrar_ignorados") and shiboken6.isValid(self._btn_mostrar_ignorados):
            ignorados = AJ.get("ignorados") or []
            self._btn_mostrar_ignorados.setVisible(bool(ignorados))
            if ignorados:
                self._btn_mostrar_ignorados.setText(f"Mostrar ignorados ({len(ignorados)})")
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
                b_buscar = QPushButton("Buscar ahora")
                b_buscar.setCursor(Qt.PointingHandCursor)
                b_buscar.setStyleSheet(
                    f"QPushButton {{ color: {t.texto}; background: {t.tabs};"
                    f" border: 1.5px solid {t.acento}; border-radius: 8px;"
                    " padding: 5px 12px; font-size: 12px; }"
                    f"QPushButton:hover {{ background: {t.hover}; }}")
                b_buscar.clicked.connect(lambda _=False: self._refrescar_manual())
                lay_v.addWidget(b_buscar, 0, Qt.AlignCenter)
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
        actualizar_region_win11(self)
        if self.isVisible() and self._x is not None:
            self._colocar()

    def abrir(self, sobre=None, pestana=0):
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
        if self._grupo is not None and self._grupo.button(pestana) is not None:
            self._grupo.button(pestana).setChecked(True)
            self._cambiar_pestana(pestana)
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


