import ctypes
from ctypes import wintypes
import glob
import json
import os
import re
import shutil
import subprocess
import threading
import time
import uuid

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
BT_CADA_S = 20            # cada cuántos segundos se relee Bluetooth


# ---------- Auriculares Corsair (vía HeadsetControl) ----------
_headset_visto = {}       # nombre -> último nivel válido (mientras la app está abierta)

def buscar_headsetcontrol():
    """Ruta de headsetcontrol.exe: primero en el PATH y después en las
    carpetas de instalación habituales. None si no está instalado."""
    if os.environ.get("BATERIA_SIN_HC"):       # solo para probar la descarga
        return None
    exe = shutil.which("headsetcontrol")
    if exe:
        return exe
    bases = [os.environ.get("ProgramFiles"),
             os.environ.get("ProgramFiles(x86)"),
             os.path.join(os.environ.get("LOCALAPPDATA", ""), "Programs")]
    for base in bases:
        if not base:
            continue
        for patron in (r"headsetcontrol*\bin\headsetcontrol.exe",
                       r"headsetcontrol*\headsetcontrol.exe"):
            encontrados = sorted(glob.glob(os.path.join(base, patron)))
            if encontrados:
                return encontrados[-1]
    return None

def _headset_desconectado(nombre):
    return {"nombre": nombre, "tipo": "auriculares",
            "nivel": _headset_visto.get(nombre), "estado": "Desconectado",
            "conectado": False}


def _headsets():
    exe = buscar_headsetcontrol()
    if not exe:
        return []
    try:
        r = subprocess.run([exe, "-b", "-o", "json"], capture_output=True,
                           text=True, timeout=10, creationflags=NO_WINDOW)
        datos = json.loads(r.stdout)
    except Exception:
        return []

    salida = []
    vistos = set()
    for d in datos.get("devices", []):
        bat = d.get("battery")
        if not bat:
            continue
        nombre = d.get("device", "Auriculares")
        vistos.add(nombre)
        estado = bat.get("status", "")
        nivel = bat.get("level")
        valido = isinstance(nivel, (int, float)) and nivel >= 0
        if estado == "BATTERY_CHARGING":
            nivel = int(nivel) if valido else None
            if nivel is not None:
                _headset_visto[nombre] = nivel
            salida.append({"nombre": nombre, "tipo": "auriculares",
                           "nivel": nivel, "estado": "Cargando"})
        elif estado == "BATTERY_AVAILABLE" and valido:
            _headset_visto[nombre] = int(nivel)
            salida.append({"nombre": nombre, "tipo": "auriculares",
                           "nivel": int(nivel), "estado": "En uso"})
        else:
            # Dongle presente pero auriculares apagados o sin dato de batería.
            salida.append(_headset_desconectado(nombre))

    # Auriculares vistos antes que ahora no aparecen (p. ej. dongle fuera).
    for nombre in _headset_visto:
        if nombre not in vistos:
            salida.append(_headset_desconectado(nombre))
    return salida


# ---------- Mando Xbox (XInput) ----------
class _BATERIA(ctypes.Structure):
    _fields_ = [("tipo", ctypes.c_ubyte), ("nivel", ctypes.c_ubyte)]


class _GAMEPAD(ctypes.Structure):
    _fields_ = [("botones", ctypes.c_ushort), ("lt", ctypes.c_ubyte),
                ("rt", ctypes.c_ubyte), ("lx", ctypes.c_short),
                ("ly", ctypes.c_short), ("rx", ctypes.c_short),
                ("ry", ctypes.c_short)]


class _ESTADO(ctypes.Structure):
    _fields_ = [("paquete", ctypes.c_uint), ("gamepad", _GAMEPAD)]


_XINPUT_NIVELES = {0: "Muy bajo", 1: "Bajo", 2: "Medio", 3: "Lleno"}


def _mandos():
    """Mandos que XInput ve conectados. Si Bluetooth también los ve
    conectados, obtener_dispositivos se queda con la lectura Bluetooth."""
    salida = []
    try:
        xinput = ctypes.WinDLL("xinput1_4")
    except OSError:
        return salida
    for i in range(4):
        estado = _ESTADO()
        if xinput.XInputGetState(i, ctypes.byref(estado)) != 0:
            continue                          # no hay mando en este slot
        info = _BATERIA()
        ok = xinput.XInputGetBatteryInformation(i, 0, ctypes.byref(info)) == 0
        d = {"nombre": "Mando Xbox", "tipo": "mando", "nivel": None,
             "estado": "Por cable" if (ok and info.tipo == 1) else "Conectado"}
        if ok and info.tipo in (2, 3):        # pilas: hay nivel en 4 pasos
            d["estado"] = "En uso"
            d["nivel_texto"] = _XINPUT_NIVELES.get(info.nivel, "?")
        salida.append(d)
    return salida


# ---------- Bluetooth: dispositivos emparejados (conectados o no) ----------
# Lectura directa vía Win32 SetupAPI (sin abrir powershell.exe).
class _GUID(ctypes.Structure):
    _fields_ = [
        ("Data1", wintypes.DWORD),
        ("Data2", wintypes.WORD),
        ("Data3", wintypes.WORD),
        ("Data4", ctypes.c_ubyte * 8),
    ]

    @classmethod
    def desde_str(cls, texto):
        u = uuid.UUID(texto)
        return cls(u.time_low, u.time_mid, u.time_hi_version,
                   (ctypes.c_ubyte * 8)(*u.bytes[8:]))


class _DEVPROPKEY(ctypes.Structure):
    _fields_ = [("fmtid", _GUID), ("pid", wintypes.ULONG)]


class _SP_DEVINFO_DATA(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("ClassGuid", _GUID),
        ("DevInst", wintypes.DWORD),
        ("Reserved", ctypes.c_void_p),
    ]


_KEY_BAT = _DEVPROPKEY(_GUID.desde_str("{104EA319-6EE2-4701-BD47-8DDBF425BBE5}"), 2)
_KEY_CON = _DEVPROPKEY(_GUID.desde_str("{83DA6326-97A6-4088-9453-A1923F573B29}"), 15)
_KEY_NOMBRE = _DEVPROPKEY(_GUID.desde_str("{A45C254E-DF1C-4EFD-8020-67D146A850E0}"), 14)
_KEY_DESC = _DEVPROPKEY(_GUID.desde_str("{A45C254E-DF1C-4EFD-8020-67D146A850E0}"), 2)

_DIGCF_ALLCLASSES = 0x04
_INVALID_HANDLE = wintypes.HANDLE(-1).value
_RE_MAC = re.compile(r"([0-9A-Fa-f]{12})")


def _setupapi():
    api = ctypes.windll.setupapi
    if getattr(api, "_bt_configurado", False):
        return api
    api.SetupDiGetClassDevsW.argtypes = [
        ctypes.POINTER(_GUID), wintypes.LPCWSTR, wintypes.HWND, wintypes.DWORD]
    api.SetupDiGetClassDevsW.restype = wintypes.HANDLE
    api.SetupDiEnumDeviceInfo.argtypes = [
        wintypes.HANDLE, wintypes.DWORD, ctypes.POINTER(_SP_DEVINFO_DATA)]
    api.SetupDiEnumDeviceInfo.restype = wintypes.BOOL
    api.SetupDiGetDeviceInstanceIdW.argtypes = [
        wintypes.HANDLE, ctypes.POINTER(_SP_DEVINFO_DATA),
        wintypes.LPWSTR, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD)]
    api.SetupDiGetDeviceInstanceIdW.restype = wintypes.BOOL
    api.SetupDiGetDevicePropertyW.argtypes = [
        wintypes.HANDLE, ctypes.POINTER(_SP_DEVINFO_DATA),
        ctypes.POINTER(_DEVPROPKEY), ctypes.POINTER(wintypes.ULONG),
        ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD),
        wintypes.DWORD]
    api.SetupDiGetDevicePropertyW.restype = wintypes.BOOL
    api.SetupDiDestroyDeviceInfoList.argtypes = [wintypes.HANDLE]
    api.SetupDiDestroyDeviceInfoList.restype = wintypes.BOOL
    api._bt_configurado = True
    return api


def _leer_prop_dev(api, h_dev, dev_info, key):
    ptype = wintypes.ULONG()
    req = wintypes.DWORD()
    buf = (ctypes.c_ubyte * 512)()
    ok = api.SetupDiGetDevicePropertyW(
        h_dev, ctypes.byref(dev_info), ctypes.byref(key),
        ctypes.byref(ptype), buf, 512, ctypes.byref(req), 0)
    if not ok:
        return None
    t = ptype.value
    if t == 3:     # DEVPROP_TYPE_BYTE
        return int(buf[0])
    if t == 6:     # DEVPROP_TYPE_INT32
        return int(ctypes.c_int32.from_buffer(buf).value)
    if t == 7:     # DEVPROP_TYPE_UINT32
        return int(ctypes.c_uint32.from_buffer(buf).value)
    if t == 17:    # DEVPROP_TYPE_BOOLEAN
        return buf[0] != 0
    if t == 18:    # DEVPROP_TYPE_STRING
        return ctypes.wstring_at(buf)
    return None


def _enumerar_bt_setupapi():
    api = _setupapi()
    h_dev = api.SetupDiGetClassDevsW(None, None, None, _DIGCF_ALLCLASSES)
    if not h_dev or h_dev == _INVALID_HANDLE:
        return []
    devs = []
    gatt_bat = {}
    try:
        dev_info = _SP_DEVINFO_DATA(cbSize=ctypes.sizeof(_SP_DEVINFO_DATA))
        buf_id = ctypes.create_unicode_buffer(512)
        idx = 0
        while api.SetupDiEnumDeviceInfo(h_dev, idx, ctypes.byref(dev_info)):
            idx += 1
            if not api.SetupDiGetDeviceInstanceIdW(
                    h_dev, ctypes.byref(dev_info), buf_id, 512, None):
                continue
            iid = buf_id.value
            iid_up = iid.upper()
            if iid_up.startswith("BTHLEDEVICE\\{0000180F-"):
                bat = _leer_prop_dev(api, h_dev, dev_info, _KEY_BAT)
                if bat is not None:
                    m = _RE_MAC.search(iid)
                    if m:
                        gatt_bat[m.group(1).upper()] = bat
            elif iid_up.startswith("BTHENUM\\DEV_") or iid_up.startswith("BTHLE\\DEV_"):
                nombre = (_leer_prop_dev(api, h_dev, dev_info, _KEY_NOMBRE)
                          or _leer_prop_dev(api, h_dev, dev_info, _KEY_DESC))
                devs.append({
                    "Id": iid,
                    "Nombre": nombre,
                    "Bateria": _leer_prop_dev(api, h_dev, dev_info, _KEY_BAT),
                    "Conectado": bool(_leer_prop_dev(api, h_dev, dev_info, _KEY_CON) is True),
                })
    finally:
        api.SetupDiDestroyDeviceInfoList(h_dev)

    for d in devs:
        if d["Bateria"] is None:
            m = _RE_MAC.search(d["Id"])
            if m and m.group(1).upper() in gatt_bat:
                d["Bateria"] = gatt_bat[m.group(1).upper()]
    return devs


def _es_mando_bt(d):
    nombre = (d.get("nombre") or "").lower()
    return "xbox" in nombre or "controller" in nombre


def _bluetooth():
    try:
        datos = _enumerar_bt_setupapi()
    except Exception:
        return []
    if isinstance(datos, dict):
        datos = [datos]

    salida = []
    for d in datos:
        nombre = (d.get("Nombre") or "").strip() or "Dispositivo Bluetooth"
        dev_id = (d.get("Id") or "").strip() or None
        nivel = d.get("Bateria")
        nivel = int(nivel) if nivel is not None else None
        item = {"nombre": nombre, "tipo": "bluetooth", "nivel": nivel,
                "estado": "Conectado" if d.get("Conectado") else "Desconectado",
                "conectado": bool(d.get("Conectado"))}
        if dev_id:
            item["id"] = dev_id
        salida.append(item)
    return salida


# Bluetooth tarda unos segundos, así que se guarda el último resultado
# y solo se vuelve a leer cada BT_CADA_S segundos (o al forzarlo).
_cache_bt = {"t": -1e9, "datos": [], "leyendo": False,
             "inicializado": False, "forzado": False}
_cache_lock = threading.Lock()
_bt_fetch_lock = threading.Lock()


def _refrescar_bluetooth_bg():
    with _bt_fetch_lock:
        try:
            datos = _bluetooth()
        except Exception:
            datos = None
        with _cache_lock:
            if datos is not None:
                _cache_bt["datos"] = datos
                _cache_bt["t"] = time.monotonic()
                _cache_bt["inicializado"] = True
            _cache_bt["forzado"] = False
            _cache_bt["leyendo"] = False


def forzar_bluetooth():
    """Hace que la próxima lectura vuelva a consultar Bluetooth."""
    with _cache_lock:
        _cache_bt["t"] = -1e9
        _cache_bt["forzado"] = True


def _bluetooth_con_cache():
    with _cache_lock:
        sincrono = not _cache_bt["inicializado"] or _cache_bt["forzado"]
        caducado = time.monotonic() - _cache_bt["t"] >= BT_CADA_S
        debe_lanzar = not sincrono and caducado and not _cache_bt["leyendo"]
        if debe_lanzar:
            _cache_bt["leyendo"] = True
        copia = [dict(d) for d in _cache_bt["datos"]]
    if sincrono:
        _refrescar_bluetooth_bg()
        with _cache_lock:
            return [dict(d) for d in _cache_bt["datos"]]
    if debe_lanzar:
        threading.Thread(target=_refrescar_bluetooth_bg, daemon=True).start()
    return copia


class _SYSTEM_POWER_STATUS(ctypes.Structure):
    _fields_ = [
        ("ACLineStatus", ctypes.c_ubyte),
        ("BatteryFlag", ctypes.c_ubyte),
        ("BatteryLifePercent", ctypes.c_ubyte),
        ("SystemStatusFlag", ctypes.c_ubyte),
        ("BatteryLifeTime", ctypes.c_uint),
        ("BatteryFullLifeTime", ctypes.c_uint),
    ]


def _bateria_sistema():
    """Devuelve la batería interna del portátil si existe."""
    sps = _SYSTEM_POWER_STATUS()
    try:
        ok = ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(sps))
    except Exception:
        return []
    if not ok or (sps.BatteryFlag & 128) or sps.BatteryLifePercent > 100:
        return []
    cargando = sps.ACLineStatus == 1 and bool(sps.BatteryFlag & 8)
    estado = "Cargando" if cargando else ("Conectado" if sps.ACLineStatus == 1 else "En uso")
    return [{"nombre": "Batería del equipo", "tipo": "sistema",
             "nivel": int(sps.BatteryLifePercent), "estado": estado}]


def obtener_dispositivos(incluir_sistema=False):
    bluetooth = _bluetooth_con_cache()
    mandos = _mandos()
    # Si hay mandos conectados por Bluetooth, se descuenta uno de XInput por cada
    # uno para no duplicarlo, sin ocultar otros mandos por cable o dongle.
    bt_mandos_conectados = sum(
        1 for d in bluetooth if d["conectado"] and _es_mando_bt(d)
    )
    if bt_mandos_conectados and mandos:
        mandos = mandos[bt_mandos_conectados:]
    # Si algún mando se ve por XInput, no se lista además como desconectado.
    if mandos:
        bluetooth = [d for d in bluetooth
                     if d["conectado"] or not _es_mando_bt(d)]
    sistema = _bateria_sistema() if incluir_sistema else []
    lista = sistema + _headsets() + mandos + bluetooth
    for d in lista:
        d.setdefault("nivel_texto", None)  # solo el mando por XInput lo rellena
        d.setdefault("conectado", True)
    return lista


if __name__ == "__main__":
    for d in obtener_dispositivos():
        if d["nivel"] is not None:
            valor = f"{d['nivel']}%"
        elif d["nivel_texto"]:
            valor = d["nivel_texto"]
        else:
            valor = "—"
        print(f"{d['nombre']:<28} {d['estado']:<13} {valor}")