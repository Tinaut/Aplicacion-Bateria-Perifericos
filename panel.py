import time

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from ajustes import AJ, inicio_activado, poner_inicio
from indicador import ALERTA, rect_barra, texto_y_color
from temas import ESTILOS, TEMAS, pintar_fondo, tema
from widgets_ui import (
    ANCHO_PANEL,
    MARGEN_SCROLL,
    Interruptor,
    LogoApp,
    OjoVisible,
    Segmentado,
    arriba_de_la_barra,
    bloque_ajuste,
    boton_icono,
    control_efecto,
    control_opacidad,
    control_umbral,
    css_scroll,
    css_suave,
    css_titulo,
    cuadro_icono,
    fraccion,
    selector_acento,
    selector_niveles,
    subtitulo_html,
    vaciar,
)


# ---------- Panel con pestañas ----------
class Panel(QWidget):
    """Panel de tamaño fijo con pestañas y scroll. Se cierra al hacer clic fuera."""

    def __init__(self, lector):
        super().__init__(None, Qt.Popup | Qt.FramelessWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setFixedWidth(ANCHO_PANEL)
        self._lector = lector
        self._x = None
        self._cerrado = 0.0
        self._desc_abierto = True
        self._n_desc = 0
        self._ultimo = None
        self._grupo = None
        self._scroll = None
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
        cab.addWidget(boton_icono("⟳", self._lector.actualizar_ya))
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
        salir.clicked.connect(lambda _=False: QApplication.quit())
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
        QTimer.singleShot(40, self._terminar_reconstruir)
        QTimer.singleShot(150, self._terminar_reconstruir)

    def _terminar_reconstruir(self):
        self._ajustar()
        if self.isVisible():
            self._colocar()
        self.setUpdatesEnabled(True)
        self.update()

    # ----- tamaño: siempre el de la pestaña General -----
    def _ajustar(self):
        ancho = ANCHO_PANEL - 32 - MARGEN_SCROLL
        lay_pag = self._paginas[1].layout()
        lay_pag.invalidate()
        lay_pag.activate()
        h = lay_pag.totalHeightForWidth(ancho)
        if h <= 0:
            h = lay_pag.sizeHint().height()
        disponible = QApplication.primaryScreen().availableGeometry().height()
        h = min(int(h), disponible - 330)
        self._scroll.setFixedHeight(max(h, 160))
        lay = self.layout()
        lay.invalidate()
        lay.activate()
        total = lay.totalHeightForWidth(ANCHO_PANEL)
        if total <= 0:
            total = lay.sizeHint().height()
        self.setFixedHeight(max(int(total), 200))

    # ----- páginas -----
    def _crear_dispositivos(self, t):
        pagina = QWidget()
        lay = QVBoxLayout(pagina)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(12)

        etiqueta = QLabel("CONECTADOS")
        etiqueta.setStyleSheet(
            f"color: {t.suave}; font-size: 11px; font-weight: bold;"
            "background: transparent;")
        lay.addWidget(etiqueta)

        self._lista = QVBoxLayout()
        self._lista.setSpacing(8)
        lay.addLayout(self._lista)

        self._cab_desc = QPushButton()
        self._cab_desc.setCursor(Qt.PointingHandCursor)
        self._cab_desc.setStyleSheet(
            f"QPushButton {{ color: {t.suave}; background: transparent;"
            " border: none; padding: 2px 0; text-align: left; font-size: 13px; }"
            f"QPushButton:hover {{ color: {t.texto}; }}")
        self._cab_desc.clicked.connect(lambda _=False: self._alternar_desc())
        lay.addWidget(self._cab_desc, 0, Qt.AlignLeft)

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

        sw_con = Interruptor(AJ.get("avisar_conexion"))
        sw_con.toggled.connect(lambda v: AJ.set("avisar_conexion", bool(v)))
        lay.addWidget(fila_ajuste(
            "Avisos de conexión",
            "Avisa cuando se conecta o se desconecta un dispositivo.", sw_con))

        lay.addWidget(fila_ajuste(
            "Umbral de batería baja",
            "Por debajo se muestra en rojo y se avisa.", control_umbral()))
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
        lay.addWidget(bloque_ajuste(
            "Opacidad del fondo", "Transparencia del fondo de las ventanas.",
            control_opacidad()))
        lay.addWidget(bloque_ajuste(
            "Colores del nivel de batería",
            "Baja hasta el umbral de General (20 % por defecto), Media hasta "
            "50 % y Alta por encima. Clic en una batería para cambiar su color.",
            selector_niveles()))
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
        return pagina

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
        self._scroll.verticalScrollBar().setValue(0)
        self._ajustar()
        if self.isVisible():
            self._colocar()

    # ----- filas -----
    def _marco(self, t):
        marco = QFrame()
        marco.setObjectName("fila")
        marco.setStyleSheet(f"#fila {{ background: {t.fila}; border-radius: 8px; }}")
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
        centro.setSpacing(2)
        nombre = QLabel(d["nombre"])
        nombre.setStyleSheet(css_titulo(t))
        nombre.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        sub = QLabel(subtitulo_html(d, con_valor=False))
        sub.setTextFormat(Qt.RichText)
        sub.setStyleSheet(css_suave(t))
        sub.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        centro.addWidget(nombre)
        centro.addWidget(sub)
        caja.addLayout(centro, 1)
        caja.addWidget(IconoBateria(fraccion(d), color, carga))
        valor = QLabel(texto)
        valor.setStyleSheet(
            f"color: {color}; font-size: 15px; font-weight: bold;"
            "background: transparent;")
        caja.addWidget(valor)
        caja.addWidget(OjoVisible(clave_evento(d)))
        return marco

    def _fila_desconectada(self, d):
        t = tema()
        marco, caja = self._marco(t)
        caja.addWidget(cuadro_icono(d, 40))
        centro = QVBoxLayout()
        centro.setSpacing(2)
        nombre = QLabel(d["nombre"])
        nombre.setStyleSheet(
            f"color: {t.nombre_desc}; font-size: 14px; font-weight: bold;"
            "background: transparent;")
        nombre.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        detalle = "Desconectado"
        if d["nivel"] is not None:
            detalle += f" · último nivel {d['nivel']} %"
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
        caja.addWidget(OjoVisible(clave_evento(d)))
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

    def actualizar(self, conectados, desconectados):
        t = tema()
        self._ultimo = (conectados, desconectados)
        vaciar(self._lista)
        n = len(conectados)
        if n == 0:
            self._sub.setText("Ningún dispositivo conectado")
            ninguno = QLabel("Ninguno")
            ninguno.setStyleSheet(
                f"color: {t.apagado}; font-size: 12px; background: transparent;")
            self._lista.addWidget(ninguno)
        else:
            s = "" if n == 1 else "s"
            self._sub.setText(f"{n} dispositivo{s} conectado{s}")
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

    # ----- posición -----
    def _colocar(self):
        g = QApplication.primaryScreen().geometry()
        x = self._x if self._x is not None else g.right() - self.width() - 8
        x = max(g.left() + 8, min(x, g.right() - self.width() - 8))
        self.move(int(x), int(arriba_de_la_barra() - self.height() - 8))

    def _reponer(self):
        # Se repite tras mostrarse por si Windows cambia el tamaño al abrir.
        if not self.isVisible():
            return
        self._ajustar()
        self._colocar()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if self.isVisible() and self._x is not None:
            self._colocar()

    def abrir(self):
        # Evita que el clic que acaba de cerrar el panel lo reabra.
        if time.monotonic() - self._cerrado < 0.3:
            return
        self._x = QCursor.pos().x() - ANCHO_PANEL // 2
        self._ajustar()
        self._colocar()
        self.show()
        self.activateWindow()
        QTimer.singleShot(0, self._reponer)
        QTimer.singleShot(80, self._reponer)

    def hideEvent(self, e):
        self._cerrado = time.monotonic()
        super().hideEvent(e)

    def paintEvent(self, _):
        pintar_fondo(self)


