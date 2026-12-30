import ctypes
import glob
import json
import os
import shutil
import subprocess
import threading
import time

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
# Filtro 'DEV_': solo dispositivos reales, no servicios. Tarda ~4 s.
_PS = r"""
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$bat = '{104EA319-6EE2-4701-BD47-8DDBF425BBE5} 2'
$con = '{83DA6326-97A6-4088-9453-A1923F573B29} 15'
$bth = @(Get-PnpDevice -ErrorAction SilentlyContinue | Where-Object {
    $_.InstanceId -like 'BTH*'
})
$gattBat = @($bth | Where-Object {
    $_.InstanceId -like 'BTHLEDevice\{0000180F-*'
})
@($bth | Where-Object {
    $_.InstanceId -like 'BTHENUM\DEV_*' -or $_.InstanceId -like 'BTHLE\DEV_*' } |
  ForEach-Object {
    $b = Get-PnpDeviceProperty -InstanceId $_.InstanceId -KeyName $bat -ErrorAction SilentlyContinue
    $nivel = $b.Data
    if ($nivel -eq $null -and $_.InstanceId -match '([0-9A-Fa-f]{12})') {
        $mac = $matches[1]
        $nodo = $gattBat | Where-Object { $_.InstanceId -like "*$mac*" } | Select-Object -First 1
        if ($nodo) {
            $bg = Get-PnpDeviceProperty -InstanceId $nodo.InstanceId -KeyName $bat -ErrorAction SilentlyContinue
            $nivel = $bg.Data
        }
    }
    $c = Get-PnpDeviceProperty -InstanceId $_.InstanceId -KeyName $con -ErrorAction SilentlyContinue
    [pscustomobject]@{
        Id = $_.InstanceId
        Nombre = $_.FriendlyName
        Bateria = $nivel
        Conectado = [bool]($c.Data -eq $true)
    }
  }) | ConvertTo-Json
"""


def _es_mando_bt(d):
    nombre = (d.get("nombre") or "").lower()
    return "xbox" in nombre or "controller" in nombre


def _bluetooth():
    try:
        r = subprocess.run(["powershell", "-NoProfile", "-Command", _PS],
                           capture_output=True, text=True, encoding="utf-8",
                           timeout=15, creationflags=NO_WINDOW)
        datos = json.loads(r.stdout.strip()) if r.stdout.strip() else []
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