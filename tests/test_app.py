import ctypes
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QRect
from PySide6.QtWidgets import QApplication, QInputDialog, QMenu

import ajustes
import bandeja
import bateria_core
import iconos
import indicador
import principal
import temas

_APP = QApplication.instance() or QApplication(sys.argv)


class TestBateriaCore(unittest.TestCase):
    def test_bluetooth_nombre_nulo_y_conectado_sin_bateria(self):
        salida_bt = [
            {"Id": "BTHLE\\DEV_1", "Nombre": None, "Bateria": 80, "Conectado": True},
            {"Id": "BTHENUM\\DEV_2", "Nombre": "Auriculares BT", "Bateria": None, "Conectado": True},
            {"Id": "BTHLE\\DEV_3", "Nombre": "Raton BT", "Bateria": 45, "Conectado": False},
        ]
        with patch("bateria_core._enumerar_bt_setupapi", return_value=salida_bt):
            res = bateria_core._bluetooth()

        self.assertEqual(len(res), 3)
        self.assertEqual(res[0]["nombre"], "Dispositivo Bluetooth")
        self.assertEqual(res[0]["id"], "BTHLE\\DEV_1")
        self.assertEqual(res[0]["nivel"], 80)
        self.assertTrue(res[0]["conectado"])
        self.assertEqual(res[1]["nombre"], "Auriculares BT")
        self.assertIsNone(res[1]["nivel"])
        self.assertTrue(res[1]["conectado"])
        self.assertEqual(res[2]["estado"], "Desconectado")
        self.assertFalse(res[2]["conectado"])

    def test_deduplicacion_mandos_conserva_segundo_mando(self):
        bt = [{"nombre": "Xbox Wireless Controller", "tipo": "bluetooth",
               "nivel": 70, "estado": "Conectado", "conectado": True}]
        mandos = [
            {"nombre": "Mando Xbox", "tipo": "mando", "nivel": None,
             "estado": "En uso", "nivel_texto": "Medio"},
            {"nombre": "Mando Xbox", "tipo": "mando", "nivel": None,
             "estado": "Por cable"},
        ]
        with patch("bateria_core._bluetooth_con_cache", return_value=bt), \
             patch("bateria_core._mandos", return_value=mandos), \
             patch("bateria_core._headsets", return_value=[]):
            res = bateria_core.obtener_dispositivos()

        nombres = [d["nombre"] for d in res]
        self.assertEqual(nombres, ["Mando Xbox", "Xbox Wireless Controller"])

    def test_bateria_sistema_en_portatil_y_sobremesa(self):
        def fake_portatil(ptr):
            sps = ctypes.cast(ptr, ctypes.POINTER(bateria_core._SYSTEM_POWER_STATUS)).contents
            sps.ACLineStatus = 0
            sps.BatteryFlag = 1
            sps.BatteryLifePercent = 72
            return 1

        with patch.object(ctypes.windll.kernel32, "GetSystemPowerStatus", side_effect=fake_portatil):
            res = bateria_core._bateria_sistema()
        self.assertEqual(len(res), 1)
        self.assertEqual(res[0]["nivel"], 72)
        self.assertEqual(res[0]["tipo"], "sistema")

        def fake_sobremesa(ptr):
            sps = ctypes.cast(ptr, ctypes.POINTER(bateria_core._SYSTEM_POWER_STATUS)).contents
            sps.BatteryFlag = 128
            sps.BatteryLifePercent = 255
            return 1

        with patch.object(ctypes.windll.kernel32, "GetSystemPowerStatus", side_effect=fake_sobremesa):
            self.assertEqual(bateria_core._bateria_sistema(), [])

    def test_cache_bluetooth_sincrono_al_inicio_y_al_forzar(self):
        bateria_core._cache_bt.update(
            {"t": -1e9, "datos": [], "leyendo": False,
             "inicializado": False, "forzado": False})
        dev1 = [{"nombre": "Raton", "tipo": "bluetooth", "nivel": 80,
                 "estado": "Conectado", "conectado": True}]
        dev2 = [{"nombre": "Raton", "tipo": "bluetooth", "nivel": 75,
                 "estado": "Conectado", "conectado": True}]
        with patch("bateria_core._bluetooth", return_value=dev1):
            res1 = bateria_core._bluetooth_con_cache()
        self.assertEqual(res1, dev1)
        bateria_core.forzar_bluetooth()
        with patch("bateria_core._bluetooth", return_value=dev2):
            res2 = bateria_core._bluetooth_con_cache()
        self.assertEqual(res2, dev2)


class TestDistribuidor(unittest.TestCase):
    def test_releer_no_resetea_ausentes_ni_dispara_eventos(self):
        bd = MagicMock()
        ventana = MagicMock()
        tarjeta = MagicMock()
        panel = MagicMock()
        aviso = MagicMock()
        dist = principal.Distribuidor(bd, ventana, tarjeta, panel, aviso)

        dev = [{"nombre": "Raton", "tipo": "bluetooth", "nivel": 80,
                "nivel_texto": None, "estado": "Conectado", "conectado": True}]
        dist.repartir(dev)
        dist.repartir([])
        self.assertEqual(dist._ausentes, {"bluetooth|Raton"})
        with patch.object(dist, "_eventos", wraps=dist._eventos) as spy_ev:
            dist.releer()
            spy_ev.assert_not_called()
        self.assertEqual(dist._ausentes, {"bluetooth|Raton"})

    def test_clave_evento_desambigua_por_id(self):
        d1 = {"nombre": "Raton", "tipo": "bluetooth", "id": "BTHLE\\DEV_A"}
        d2 = {"nombre": "Raton", "tipo": "bluetooth", "id": "BTHLE\\DEV_B"}
        self.assertNotEqual(principal.clave_evento(d1),
                            principal.clave_evento(d2))

    def test_clave_evento_mantiene_clave_con_alias(self):
        d = {"nombre": "Cascos", "nombre_original": "Corsair Headset Device",
             "tipo": "auriculares"}
        self.assertEqual(principal.clave_evento(d),
                         "auriculares|Corsair Headset Device")


class TestBandejaYAjustes(unittest.TestCase):
    def test_bandeja_resumen_crea_un_solo_icono(self):
        lector = MagicMock()
        bd = bandeja.Bandeja(lector)
        fake_ti = MagicMock()
        fake_menu = MagicMock()
        with patch.object(ajustes.AJ, "get",
                          side_effect=lambda k: True if k == "bandeja_resumen" else 20), \
             patch.object(bd, "_crear", return_value=(fake_ti, fake_menu)) as mock_crear:
            bd.actualizar([
                {"nombre": "Auriculares", "tipo": "auriculares", "nivel": 60,
                 "nivel_texto": None, "estado": "En uso"},
                {"nombre": "Raton", "tipo": "bluetooth", "nivel": 15,
                 "nivel_texto": None, "estado": "Conectado"},
            ])
        mock_crear.assert_called_once()
        self.assertEqual(list(bd._iconos.keys()), ["resumen"])
        fake_ti.setToolTip.assert_called_with(
            "Auriculares: 60% (En uso)\nRaton: 15% (Conectado)")

    def test_ajustes_flush_escribe_en_disco(self):
        with tempfile.TemporaryDirectory() as tmp:
            ruta_tmp = Path(tmp) / "ajustes.json"
            with patch.object(ajustes, "RUTA", ruta_tmp):
                aj = ajustes.Ajustes()
                aj.set("opacidad", 75)
                aj.flush()
                leido = json.loads(ruta_tmp.read_text(encoding="utf-8"))
                self.assertEqual(leido["opacidad"], 75)
                aj.restaurar()
                self.assertEqual(aj.get("opacidad"), 95)


class TestIndicadorMultipantalla(unittest.TestCase):
    def test_pasa_a_segunda_pantalla_si_principal_esta_tapada(self):
        lector = MagicMock()
        ind = indicador.Indicador(lector)
        try:
            ind._inicios = [
                (101, (100, 1000, 140, 1040)),
                (202, (2000, 1000, 2040, 1040)),
            ]
            with patch("indicador.boton_inicio_visible",
                       side_effect=lambda hwnd, rect, ign: hwnd == 202):
                obj = ind._elegir_objetivo()
            self.assertEqual(obj, (202, (2000, 1000, 2040, 1040)))

            with patch("indicador.boton_inicio_visible", return_value=False):
                self.assertIsNone(ind._elegir_objetivo())
        finally:
            ind.cerrar_hook()
            ind.close()

    def test_boton_inicio_visible_permite_menu_inicio_y_bloquea_otras_ventanas(self):
        info_mock = MagicMock()
        info_mock.rcMonitor = MagicMock(left=0, top=0, right=1920, bottom=1080)

        def fake_get_class(hwnd, buf, _n):
            buf.value = "Windows.UI.Core.CoreWindow" if hwnd == 999 else "Chrome_WidgetWin_1"
            return len(buf.value)

        with patch("indicador._info_monitor", return_value=(1, info_mock)), \
             patch("indicador._estado_notificacion_windows", return_value=5), \
             patch("indicador._hay_pantalla_completa_en", return_value=False), \
             patch.object(indicador._user32, "IsWindowVisible", return_value=1), \
             patch.object(indicador._user32, "GetWindowRect", return_value=0), \
             patch.object(indicador._user32, "WindowFromPoint", return_value=500), \
             patch.object(indicador._user32, "GetAncestor", return_value=999), \
             patch.object(indicador._user32, "GetClassNameW", side_effect=fake_get_class):
            self.assertTrue(
                indicador.boton_inicio_visible(101, (100, 1040, 140, 1080)))

        with patch("indicador._info_monitor", return_value=(1, info_mock)), \
             patch("indicador._estado_notificacion_windows", return_value=5), \
             patch("indicador._hay_pantalla_completa_en", return_value=False), \
             patch.object(indicador._user32, "IsWindowVisible", return_value=1), \
             patch.object(indicador._user32, "GetWindowRect", return_value=0), \
             patch.object(indicador._user32, "WindowFromPoint", return_value=500), \
             patch.object(indicador._user32, "GetAncestor", return_value=888), \
             patch.object(indicador._user32, "GetClassNameW", side_effect=fake_get_class):
            self.assertFalse(
                indicador.boton_inicio_visible(101, (100, 1040, 140, 1080)))

    def test_pantalla_de_hwnd_empareja_por_coordenadas(self):
        lector = MagicMock()
        ind = indicador.Indicador(lector)
        try:
            s1 = MagicMock()
            s1.name.return_value = "G2490W1G4"
            s1.geometry.return_value = QRect(0, 0, 1920, 1080)
            s2 = MagicMock()
            s2.name.return_value = "SAMSUNG"
            s2.geometry.return_value = QRect(-1360, 306, 1360, 768)
            info2 = MagicMock()
            info2.szDevice = r"\\.\DISPLAY2"
            info2.rcMonitor = MagicMock(left=-1360, top=306, right=0, bottom=1074)
            with patch("indicador._info_monitor", return_value=(2, info2)), \
                 patch.object(QApplication, "screens", return_value=[s1, s2]):
                pantalla, _ = ind._pantalla_de_hwnd(65770)
            self.assertIs(pantalla, s2)
        finally:
            ind.cerrar_hook()
            ind.close()


class TestPanelYSeguidor(unittest.TestCase):
    def test_panel_misma_altura_en_todas_las_pestanas(self):
        lector = MagicMock()
        panel = principal.Panel(lector)
        try:
            alturas = []
            for i in range(3):
                panel._grupo.button(i).setChecked(True)
                panel._cambiar_pestana(i)
                alturas.append(panel.height())
            self.assertEqual(len(set(alturas)), 1)
        finally:
            panel.close()

    def test_seguidor_inicio_set_activo(self):
        seg = indicador.SeguidorInicio(activo=False)
        self.assertFalse(seg._activo.is_set())
        seg.set_activo(True)
        self.assertTrue(seg._activo.is_set())
        seg.set_activo(False)
        self.assertFalse(seg._activo.is_set())

    def test_panel_siempre_abre_en_dispositivos_y_no_salta_al_cambiar_pestana(self):
        lector = MagicMock()
        panel = principal.Panel(lector)
        try:
            panel.abrir()
            y_inicial = panel.y()
            panel._grupo.button(2).setChecked(True)
            panel._cambiar_pestana(2)
            # Cambiar de pestaña no debe mover el panel verticalmente
            self.assertEqual(panel.y(), y_inicial)
            panel.hide()
            panel._cerrado = 0.0
            panel.abrir()
            # Al reabrir siempre vuelve a la pestaña 0 (Dispositivos)
            self.assertEqual(panel._grupo.checkedId(), 0)
            self.assertTrue(panel.isVisible())
        finally:
            panel.close()

    def test_panel_abrir_sobre_indicador_usa_posicion_del_indicador(self):
        lector = MagicMock()
        panel = principal.Panel(lector)
        sobre = MagicMock()
        sobre.isVisible.return_value = True
        sobre.x.return_value = 400
        sobre.y.return_value = 1030
        sobre.width.return_value = 120
        sobre.pantalla_actual.return_value = QApplication.primaryScreen()
        try:
            panel.abrir(sobre=sobre)
            esperado_x = 400 + 60 - principal.ANCHO_PANEL // 2
            self.assertEqual(panel._x, esperado_x)
        finally:
            panel.close()

    def test_panel_usa_callback_al_salir(self):
        lector = MagicMock()
        salir_mock = MagicMock()
        panel = principal.Panel(lector, al_salir=salir_mock)
        try:
            panel._al_salir()
            salir_mock.assert_called_once()
        finally:
            panel.close()

    def test_menus_y_dialogos_tienen_estilo_del_tema(self):
        menu = temas.aplicar_estilo_menu(QMenu())
        dlg = temas.aplicar_estilo_dialogo(QInputDialog())
        try:
            self.assertIn("QMenu", menu.styleSheet())
            self.assertIn("border-radius", menu.styleSheet())
            self.assertIn("QDialog", dlg.styleSheet())
        finally:
            menu.close()
            dlg.close()

    def test_indicador_no_se_pone_encima_si_hay_menu_abierto(self):
        lector = MagicMock()
        ind = indicador.Indicador(lector)
        try:
            ind._en_menu = True
            ind._objetivo = (101, (100, 1040, 140, 1080))
            with patch.object(indicador._user32, "SetWindowPos") as mock_swp:
                ind._al_frente()
            mock_swp.assert_not_called()
            with patch.object(ind, "_elegir_objetivo") as mock_obj:
                ind.al_cambiar_inicios([(202, (-1078, 1026, -1033, 1074))])
            mock_obj.assert_not_called()
            self.assertEqual(ind._objetivo, (101, (100, 1040, 140, 1080)))
        finally:
            ind.cerrar_hook()
            ind.close()

    def test_indicador_ocultar_temporalmente(self):
        lector = MagicMock()
        ind = indicador.Indicador(lector)
        try:
            ind.ocultar_temporalmente(3600)
            self.assertFalse(ind._revisar_visibilidad())
            ind._oculto_hasta = 0.0
        finally:
            ind.cerrar_hook()
            ind.close()

    def test_aviso_mantiene_posicion_al_mostrar_dos_veces(self):
        aviso = principal.Aviso()
        try:
            aviso.mostrar("Dispositivo conectado", "Dispositivo de prueba", "conectado")
            pos1 = aviso.pos()
            h1 = aviso.height()
            aviso.mostrar("Dispositivo conectado", "Dispositivo de prueba", "conectado")
            self.assertEqual(aviso.pos(), pos1)
            self.assertEqual(aviso.height(), h1)
        finally:
            aviso.close()

    def test_cargando_solo_muestra_cargando_sin_porcentaje(self):
        d = {"nombre": "Cascos", "tipo": "auriculares", "nivel": 100,
             "nivel_texto": None, "estado": "Cargando"}
        texto, _ = indicador.texto_y_color(d)
        self.assertEqual(texto, "Cargando")
        self.assertEqual(bandeja.linea(d), "Cascos: Cargando")
        self.assertNotIn("100%", principal.subtitulo_html(d))


class TestIntegracionWindows(unittest.TestCase):
    def test_lectura_real_y_barras_windows(self):
        bateria_core._cache_bt.update(
            {"t": -1e9, "datos": [], "leyendo": False,
             "inicializado": False, "forzado": False})
        dispositivos = bateria_core.obtener_dispositivos()
        self.assertIsInstance(dispositivos, list)
        for d in dispositivos:
            self.assertIn("nombre", d)
            self.assertIn("estado", d)
            self.assertIn("nivel", d)
        quns = indicador._estado_notificacion_windows()
        self.assertIn(quns, range(1, 8))
        barras = indicador._barras_de_tareas()
        self.assertIsInstance(barras, list)


class TestIconos(unittest.TestCase):
    def test_detecta_raton_teclado_altavoz_y_movil(self):
        self.assertEqual(iconos.tipo_icono({"nombre": "Logitech MX Master 3", "tipo": "bluetooth"}), "raton")
        self.assertEqual(iconos.tipo_icono({"nombre": "Keychron K2 Keyboard", "tipo": "bluetooth"}), "teclado")
        self.assertEqual(iconos.tipo_icono({"nombre": "JBL Flip 6", "tipo": "bluetooth"}), "altavoz")
        self.assertEqual(iconos.tipo_icono({"nombre": "Redmi Jorge", "tipo": "bluetooth"}), "movil")
        self.assertEqual(iconos.tipo_icono({"nombre": "Redmi Jorge", "tipo": "bluetooth", "icono_manual": "auriculares"}), "auriculares")

    def test_alias_y_orden_en_distribuidor(self):
        bd, ven, tar, pan, av = MagicMock(), MagicMock(), MagicMock(), MagicMock(), MagicMock()
        dist = principal.Distribuidor(bd, ven, tar, pan, av)
        lista = [
            {"nombre": "Raton", "tipo": "bluetooth", "id": "A", "nivel": 80, "nivel_texto": None, "estado": "Conectado", "conectado": True},
            {"nombre": "Teclado", "tipo": "bluetooth", "id": "B", "nivel": 60, "nivel_texto": None, "estado": "Conectado", "conectado": True},
        ]
        with patch.object(ajustes.AJ, "get", side_effect=lambda k: {"bluetooth|B": "Mi Teclado"} if k == "alias" else (["bluetooth|B", "bluetooth|A"] if k == "orden" else ({} if k in ("iconos_manuales", "umbrales_dispositivos", "historial") else ([] if k == "ocultos" else 20)))):
            res = dist._aplicar_preferencias(lista)
        self.assertEqual([d["nombre"] for d in res], ["Mi Teclado", "Raton"])

    def test_no_molestar_silencia_avisos_en_pantalla_completa(self):
        bd, ven, tar, pan, av = MagicMock(), MagicMock(), MagicMock(), MagicMock(), MagicMock()
        dist = principal.Distribuidor(bd, ven, tar, pan, av)
        with patch("principal.en_pantalla_completa", return_value=True), \
             patch("principal.reproducir") as mock_son:
            dist.evento("conectado", "Raton")
        av.mostrar.assert_not_called()
        mock_son.assert_not_called()

    def test_umbral_individual_por_dispositivo(self):
        bd, ven, tar, pan, av = MagicMock(), MagicMock(), MagicMock(), MagicMock(), MagicMock()
        dist = principal.Distribuidor(bd, ven, tar, pan, av)
        dev = [{"nombre": "Cascos", "tipo": "auriculares", "nivel": 28,
                "nivel_texto": None, "estado": "En uso", "conectado": True}]
        with patch.object(ajustes.AJ, "get", side_effect=lambda k: {"auriculares|Cascos": 30} if k == "umbrales_dispositivos" else (20 if k == "umbral_bajo" else (True if k == "notificar_bateria_baja" else False))):
            dist._avisos(dev)
        av.mostrar.assert_called_once()

    def test_historial_registra_ultima_carga(self):
        hist_mem = {}
        with patch.object(ajustes.AJ, "get", side_effect=lambda k: hist_mem if k == "historial" else 20), \
             patch.object(ajustes.AJ, "set", side_effect=lambda k, v: hist_mem.update(v)):
            principal._registrar_historial([
                {"nombre": "Cascos", "tipo": "auriculares", "nivel": 100,
                 "estado": "En uso", "conectado": True}
            ])
        self.assertIn("auriculares|Cascos", hist_mem)
        self.assertIn("ultima_carga", hist_mem["auriculares|Cascos"])

    def test_item_dispositivo_modo_compacto_reduce_ancho(self):
        dev = {"nombre": "Cascos", "tipo": "auriculares", "nivel": 50,
               "nivel_texto": None, "estado": "En uso"}
        with patch.object(ajustes.AJ, "get", side_effect=lambda k: False if k == "modo_compacto" else (95 if k == "opacidad" else (20 if k == "umbral_bajo" else "#34C759"))):
            normal = indicador.ItemDispositivo(dev)
        with patch.object(ajustes.AJ, "get", side_effect=lambda k: True if k == "modo_compacto" else (95 if k == "opacidad" else (20 if k == "umbral_bajo" else "#34C759"))):
            compacto = indicador.ItemDispositivo(dev)
        self.assertLess(compacto.width(), normal.width())

    def test_aviso_carga_completa_al_llegar_al_100(self):
        bd, ven, tar, pan, av = MagicMock(), MagicMock(), MagicMock(), MagicMock(), MagicMock()
        dist = principal.Distribuidor(bd, ven, tar, pan, av)
        prefs = {
            "umbral_bajo": 20,
            "umbrales_dispositivos": {},
            "no_molestar_juego": False,
            "avisar_carga_completa": True,
            "notificar_bateria_baja": True,
            "sonido": False,
        }
        with patch.object(ajustes.AJ, "get", side_effect=lambda k: prefs.get(k)):
            dist._avisos([{"nombre": "Cascos", "tipo": "auriculares", "nivel": 85,
                          "nivel_texto": None, "estado": "Cargando", "conectado": True}])
            av.mostrar.assert_not_called()
            dist._avisos([{"nombre": "Cascos", "tipo": "auriculares", "nivel": 100,
                          "nivel_texto": None, "estado": "Cargando", "conectado": True}])
            av.mostrar.assert_called_once()
            self.assertEqual(av.mostrar.call_args[0][0], "Carga completa")
            self.assertEqual(av.mostrar.call_args[0][2], "carga_completa")
            # No vuelve a avisar en la siguiente lectura mientras siga al 100%
            dist._avisos([{"nombre": "Cascos", "tipo": "auriculares", "nivel": 100,
                          "nivel_texto": None, "estado": "En uso", "conectado": True}])
            av.mostrar.assert_called_once()

    def test_oculta_con_juego_d3d_y_window_from_point_nulo(self):
        info_mock = MagicMock()
        info_mock.rcMonitor = MagicMock(left=0, top=0, right=1280, bottom=960)

        # Juego DirectX/Vulkan en pantalla completa (QUNS_RUNNING_D3D_FULL_SCREEN = 3)
        with patch("indicador._info_monitor", return_value=(1, info_mock)), \
             patch("indicador._estado_notificacion_windows", return_value=3), \
             patch("indicador._barras_de_tareas", return_value=[101]), \
             patch.object(indicador._user32, "IsWindowVisible", return_value=1), \
             patch.object(indicador._user32, "GetForegroundWindow", return_value=777), \
             patch.object(indicador._user32, "MonitorFromWindow", return_value=1):
            self.assertFalse(
                indicador.boton_inicio_visible(101, (100, 920, 140, 960)))

        # Punto fuera de pantalla por cambio de resolución o WindowFromPoint == 0
        with patch("indicador._info_monitor", return_value=(1, info_mock)), \
             patch("indicador._estado_notificacion_windows", return_value=5), \
             patch("indicador._hay_pantalla_completa_en", return_value=False), \
             patch.object(indicador._user32, "IsWindowVisible", return_value=1), \
             patch.object(indicador._user32, "GetWindowRect", return_value=0), \
             patch.object(indicador._user32, "WindowFromPoint", return_value=0):
            self.assertFalse(
                indicador.boton_inicio_visible(101, (100, 1040, 140, 1080)))

    def test_no_oculta_segunda_pantalla_si_ventana_activa_no_es_pantalla_completa(self):
        info2 = MagicMock()
        info2.rcMonitor = MagicMock(left=-1360, top=306, right=0, bottom=1074)

        def fake_rect(hwnd, ptr):
            rect = ctypes.cast(ptr, ctypes.POINTER(indicador.wintypes.RECT)).contents
            if hwnd == 202:
                rect.left, rect.top, rect.right, rect.bottom = -1360, 1026, 0, 1074
            else:
                # Ventana normal en segunda pantalla (no cubre todo el monitor)
                rect.left, rect.top, rect.right, rect.bottom = -1000, 400, -200, 900
            return 1

        def fake_class(hwnd, buf, _n):
            buf.value = "Shell_SecondaryTrayWnd" if hwnd == 202 else "ApplicationFrameWindow"
            return len(buf.value)

        with patch("indicador._info_monitor", return_value=(2, info2)), \
             patch("indicador._estado_notificacion_windows", return_value=3), \
             patch("indicador._barras_de_tareas", return_value=[101, 202]), \
             patch("indicador._hay_pantalla_completa_en", return_value=False), \
             patch.object(indicador._user32, "IsWindowVisible", return_value=1), \
             patch.object(indicador._user32, "GetForegroundWindow", return_value=888), \
             patch.object(indicador._user32, "MonitorFromWindow", return_value=2), \
             patch.object(indicador._user32, "GetWindowRect", side_effect=fake_rect), \
             patch.object(indicador._user32, "WindowFromPoint", return_value=202), \
             patch.object(indicador._user32, "GetAncestor", return_value=202), \
             patch.object(indicador._user32, "GetClassNameW", side_effect=fake_class):
            self.assertTrue(
                indicador.boton_inicio_visible(202, (-1078, 1026, -1033, 1074)))

    def test_pantalla_de_hwnd_empareja_por_coordenadas(self):
        lector = MagicMock()
        ind = indicador.Indicador(lector)
        try:
            s1 = MagicMock()
            s1.name.return_value = "G2490W1G4"
            s1.geometry.return_value = QRect(0, 0, 1920, 1080)
            s2 = MagicMock()
            s2.name.return_value = "SAMSUNG"
            s2.geometry.return_value = QRect(-1360, 306, 1360, 768)
            info2 = MagicMock()
            info2.szDevice = r"\\.\DISPLAY2"
            info2.rcMonitor = MagicMock(left=-1360, top=306, right=0, bottom=1074)
            with patch("indicador._info_monitor", return_value=(2, info2)), \
                 patch.object(QApplication, "screens", return_value=[s1, s2]):
                pantalla, _ = ind._pantalla_de_hwnd(65770)
            self.assertIs(pantalla, s2)
        finally:
            ind.cerrar_hook()
            ind.close()


class TestPanelYSeguidor(unittest.TestCase):
    def test_panel_misma_altura_en_todas_las_pestanas(self):
        lector = MagicMock()
        panel = principal.Panel(lector)
        try:
            alturas = []
            for i in range(3):
                panel._grupo.button(i).setChecked(True)
                panel._cambiar_pestana(i)
                alturas.append(panel.height())
            self.assertEqual(len(set(alturas)), 1)
        finally:
            panel.close()

    def test_seguidor_inicio_set_activo(self):
        seg = indicador.SeguidorInicio(activo=False)
        self.assertFalse(seg._activo.is_set())
        seg.set_activo(True)
        self.assertTrue(seg._activo.is_set())
        seg.set_activo(False)
        self.assertFalse(seg._activo.is_set())

    def test_panel_siempre_abre_en_dispositivos_y_no_salta_al_cambiar_pestana(self):
        lector = MagicMock()
        panel = principal.Panel(lector)
        try:
            panel.abrir()
            y_inicial = panel.y()
            panel._grupo.button(2).setChecked(True)
            panel._cambiar_pestana(2)
            # Cambiar de pestaña no debe mover el panel verticalmente
            self.assertEqual(panel.y(), y_inicial)
            panel.hide()
            panel._cerrado = 0.0
            panel.abrir()
            # Al reabrir siempre vuelve a la pestaña 0 (Dispositivos)
            self.assertEqual(panel._grupo.checkedId(), 0)
            self.assertTrue(panel.isVisible())
        finally:
            panel.close()

    def test_panel_abrir_sobre_indicador_usa_posicion_del_indicador(self):
        lector = MagicMock()
        panel = principal.Panel(lector)
        sobre = MagicMock()
        sobre.isVisible.return_value = True
        sobre.x.return_value = 400
        sobre.y.return_value = 1030
        sobre.width.return_value = 120
        sobre.pantalla_actual.return_value = QApplication.primaryScreen()
        try:
            panel.abrir(sobre=sobre)
            esperado_x = 400 + 60 - principal.ANCHO_PANEL // 2
            self.assertEqual(panel._x, esperado_x)
        finally:
            panel.close()

    def test_panel_usa_callback_al_salir(self):
        lector = MagicMock()
        salir_mock = MagicMock()
        panel = principal.Panel(lector, al_salir=salir_mock)
        try:
            panel._al_salir()
            salir_mock.assert_called_once()
        finally:
            panel.close()

    def test_menus_y_dialogos_tienen_estilo_del_tema(self):
        menu = temas.aplicar_estilo_menu(QMenu())
        dlg = temas.aplicar_estilo_dialogo(QInputDialog())
        try:
            self.assertIn("QMenu", menu.styleSheet())
            self.assertIn("border-radius", menu.styleSheet())
            self.assertIn("QDialog", dlg.styleSheet())
        finally:
            menu.close()
            dlg.close()

    def test_indicador_no_se_pone_encima_si_hay_menu_abierto(self):
        lector = MagicMock()
        ind = indicador.Indicador(lector)
        try:
            ind._en_menu = True
            ind._objetivo = (101, (100, 1040, 140, 1080))
            with patch.object(indicador._user32, "SetWindowPos") as mock_swp:
                ind._al_frente()
            mock_swp.assert_not_called()
            with patch.object(ind, "_elegir_objetivo") as mock_obj:
                ind.al_cambiar_inicios([(202, (-1078, 1026, -1033, 1074))])
            mock_obj.assert_not_called()
            self.assertEqual(ind._objetivo, (101, (100, 1040, 140, 1080)))
        finally:
            ind.cerrar_hook()
            ind.close()

    def test_indicador_ocultar_temporalmente(self):
        lector = MagicMock()
        ind = indicador.Indicador(lector)
        try:
            ind.ocultar_temporalmente(3600)
            self.assertFalse(ind._revisar_visibilidad())
            ind._oculto_hasta = 0.0
        finally:
            ind.cerrar_hook()
            ind.close()

    def test_aviso_mantiene_posicion_al_mostrar_dos_veces(self):
        aviso = principal.Aviso()
        try:
            aviso.mostrar("Dispositivo conectado", "Dispositivo de prueba", "conectado")
            pos1 = aviso.pos()
            h1 = aviso.height()
            aviso.mostrar("Dispositivo conectado", "Dispositivo de prueba", "conectado")
            self.assertEqual(aviso.pos(), pos1)
            self.assertEqual(aviso.height(), h1)
        finally:
            aviso.close()

    def test_cargando_solo_muestra_cargando_sin_porcentaje(self):
        d = {"nombre": "Cascos", "tipo": "auriculares", "nivel": 100,
             "nivel_texto": None, "estado": "Cargando"}
        texto, _ = indicador.texto_y_color(d)
        self.assertEqual(texto, "Cargando")
        self.assertEqual(bandeja.linea(d), "Cascos: Cargando")
        self.assertNotIn("100%", principal.subtitulo_html(d))


class TestIntegracionWindows(unittest.TestCase):
    def test_lectura_real_y_barras_windows(self):
        bateria_core._cache_bt.update(
            {"t": -1e9, "datos": [], "leyendo": False,
             "inicializado": False, "forzado": False})
        dispositivos = bateria_core.obtener_dispositivos()
        self.assertIsInstance(dispositivos, list)
        for d in dispositivos:
            self.assertIn("nombre", d)
            self.assertIn("estado", d)
            self.assertIn("nivel", d)
        quns = indicador._estado_notificacion_windows()
        self.assertIn(quns, range(1, 8))
        barras = indicador._barras_de_tareas()
        self.assertIsInstance(barras, list)


class TestIconos(unittest.TestCase):
    def test_detecta_raton_teclado_altavoz_y_movil(self):
        self.assertEqual(iconos.tipo_icono({"nombre": "Logitech MX Master 3", "tipo": "bluetooth"}), "raton")
        self.assertEqual(iconos.tipo_icono({"nombre": "Keychron K2 Keyboard", "tipo": "bluetooth"}), "teclado")
        self.assertEqual(iconos.tipo_icono({"nombre": "JBL Flip 6", "tipo": "bluetooth"}), "altavoz")
        self.assertEqual(iconos.tipo_icono({"nombre": "Redmi Jorge", "tipo": "bluetooth"}), "movil")
        self.assertEqual(iconos.tipo_icono({"nombre": "Redmi Jorge", "tipo": "bluetooth", "icono_manual": "auriculares"}), "auriculares")

    def test_alias_y_orden_en_distribuidor(self):
        bd, ven, tar, pan, av = MagicMock(), MagicMock(), MagicMock(), MagicMock(), MagicMock()
        dist = principal.Distribuidor(bd, ven, tar, pan, av)
        lista = [
            {"nombre": "Raton", "tipo": "bluetooth", "id": "A", "nivel": 80, "nivel_texto": None, "estado": "Conectado", "conectado": True},
            {"nombre": "Teclado", "tipo": "bluetooth", "id": "B", "nivel": 60, "nivel_texto": None, "estado": "Conectado", "conectado": True},
        ]
        with patch.object(ajustes.AJ, "get", side_effect=lambda k: {"bluetooth|B": "Mi Teclado"} if k == "alias" else (["bluetooth|B", "bluetooth|A"] if k == "orden" else ({} if k in ("iconos_manuales", "umbrales_dispositivos", "historial") else ([] if k == "ocultos" else 20)))):
            res = dist._aplicar_preferencias(lista)
        self.assertEqual([d["nombre"] for d in res], ["Mi Teclado", "Raton"])

    def test_no_molestar_silencia_avisos_en_pantalla_completa(self):
        bd, ven, tar, pan, av = MagicMock(), MagicMock(), MagicMock(), MagicMock(), MagicMock()
        dist = principal.Distribuidor(bd, ven, tar, pan, av)
        with patch("principal.en_pantalla_completa", return_value=True), \
             patch("principal.reproducir") as mock_son:
            dist.evento("conectado", "Raton")
        av.mostrar.assert_not_called()
        mock_son.assert_not_called()

    def test_umbral_individual_por_dispositivo(self):
        bd, ven, tar, pan, av = MagicMock(), MagicMock(), MagicMock(), MagicMock(), MagicMock()
        dist = principal.Distribuidor(bd, ven, tar, pan, av)
        dev = [{"nombre": "Cascos", "tipo": "auriculares", "nivel": 28,
                "nivel_texto": None, "estado": "En uso", "conectado": True}]
        with patch.object(ajustes.AJ, "get", side_effect=lambda k: {"auriculares|Cascos": 30} if k == "umbrales_dispositivos" else (20 if k == "umbral_bajo" else (True if k == "notificar_bateria_baja" else False))):
            dist._avisos(dev)
        av.mostrar.assert_called_once()

    def test_historial_registra_ultima_carga(self):
        hist_mem = {}
        with patch.object(ajustes.AJ, "get", side_effect=lambda k: hist_mem if k == "historial" else 20), \
             patch.object(ajustes.AJ, "set", side_effect=lambda k, v: hist_mem.update(v)):
            principal._registrar_historial([
                {"nombre": "Cascos", "tipo": "auriculares", "nivel": 100,
                 "estado": "En uso", "conectado": True}
            ])
        self.assertIn("auriculares|Cascos", hist_mem)
        self.assertIn("ultima_carga", hist_mem["auriculares|Cascos"])

    def test_item_dispositivo_modo_compacto_reduce_ancho(self):
        dev = {"nombre": "Cascos", "tipo": "auriculares", "nivel": 50,
               "nivel_texto": None, "estado": "En uso"}
        with patch.object(ajustes.AJ, "get", side_effect=lambda k: False if k == "modo_compacto" else (95 if k == "opacidad" else (20 if k == "umbral_bajo" else "#34C759"))):
            normal = indicador.ItemDispositivo(dev)
        with patch.object(ajustes.AJ, "get", side_effect=lambda k: True if k == "modo_compacto" else (95 if k == "opacidad" else (20 if k == "umbral_bajo" else "#34C759"))):
            compacto = indicador.ItemDispositivo(dev)
        self.assertLess(compacto.width(), normal.width())

    def test_aviso_carga_completa_al_llegar_al_100(self):
        bd, ven, tar, pan, av = MagicMock(), MagicMock(), MagicMock(), MagicMock(), MagicMock()
        dist = principal.Distribuidor(bd, ven, tar, pan, av)
        prefs = {
            "umbral_bajo": 20,
            "umbrales_dispositivos": {},
            "no_molestar_juego": False,
            "avisar_carga_completa": True,
            "notificar_bateria_baja": True,
            "sonido": False,
        }
        with patch.object(ajustes.AJ, "get", side_effect=lambda k: prefs.get(k)):
            dist._avisos([{"nombre": "Cascos", "tipo": "auriculares", "nivel": 85,
                          "nivel_texto": None, "estado": "Cargando", "conectado": True}])
            av.mostrar.assert_not_called()
            dist._avisos([{"nombre": "Cascos", "tipo": "auriculares", "nivel": 100,
                          "nivel_texto": None, "estado": "Cargando", "conectado": True}])
            av.mostrar.assert_called_once()
            self.assertEqual(av.mostrar.call_args[0][0], "Carga completa")
            self.assertEqual(av.mostrar.call_args[0][2], "carga_completa")
            # No vuelve a avisar en la siguiente lectura mientras siga al 100%
            dist._avisos([{"nombre": "Cascos", "tipo": "auriculares", "nivel": 100,
                          "nivel_texto": None, "estado": "En uso", "conectado": True}])
            av.mostrar.assert_called_once()


if __name__ == "__main__":
    unittest.main()
