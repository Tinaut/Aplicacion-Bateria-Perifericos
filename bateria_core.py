import ctypes
import json
import shutil
import subprocess
import time

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
BT_CADA_S = 20            # cada cuántos segundos se relee Bluetooth


# ---------- Auriculares Corsair (vía HeadsetControl) ----------
_headset_visto = {}       # nombre -> último nivel válido (mientras la app está abierta)


def _headset_desconectado(nombre):
    return {"nombre": nombre, "tipo": "auriculares",
            "nivel": _headset_visto.get(nombre), "estado": "Desconectado",
            "conectado": False}


def _headsets():
    exe = shutil.which("headsetcontrol")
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
             "estado": "Por cable"}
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
@(Get-PnpDevice | Where-Object {
    $_.InstanceId -like 'BTHENUM\DEV_*' -or $_.InstanceId -like 'BTHLE\DEV_*' } |
  ForEach-Object {
    $b = Get-PnpDeviceProperty -InstanceId $_.InstanceId -KeyName $bat -ErrorAction SilentlyContinue
    $c = Get-PnpDeviceProperty -InstanceId $_.InstanceId -KeyName $con -ErrorAction SilentlyContinue
    [pscustomobject]@{
        Nombre = $_.FriendlyName
        Bateria = $b.Data
        Conectado = [bool]($c.Data -eq $true)
    }
  }) | ConvertTo-Json
"""


def _bluetooth():
    try:
        r = subprocess.run(["powershell", "-NoProfile", "-Command", _PS],
                           capture_output=True, text=True, encoding="utf-8",
                           timeout=40, creationflags=NO_WINDOW)
        datos = json.loads(r.stdout.strip()) if r.stdout.strip() else []
    except Exception:
        return []
    if isinstance(datos, dict):
        datos = [datos]

    salida = []
    for d in datos:
        nivel = d.get("Bateria")
        nivel = int(nivel) if nivel is not None else None
        if d.get("Conectado"):
            if nivel is None:        # conectado pero sin batería: se ignora
                continue
            salida.append({"nombre": d["Nombre"], "tipo": "bluetooth",
                           "nivel": nivel, "estado": "Conectado",
                           "conectado": True})
        else:
            # Desconectado: el nivel es el último que guardó Windows.
            salida.append({"nombre": d["Nombre"], "tipo": "bluetooth",
                           "nivel": nivel, "estado": "Desconectado",
                           "conectado": False})
    return salida


# Bluetooth tarda unos segundos, así que se guarda el último resultado
# y solo se vuelve a leer cada BT_CADA_S segundos (o al forzarlo).
_cache_bt = {"t": -1e9, "datos": []}


def forzar_bluetooth():
    """Hace que la próxima lectura vuelva a consultar Bluetooth."""
    _cache_bt["t"] = -1e9


def _bluetooth_con_cache():
    if time.monotonic() - _cache_bt["t"] >= BT_CADA_S:
        _cache_bt["datos"] = _bluetooth()
        _cache_bt["t"] = time.monotonic()
    return [dict(d) for d in _cache_bt["datos"]]


def obtener_dispositivos():
    bluetooth = _bluetooth_con_cache()
    mandos = _mandos()
    # Si el mando ya sale conectado por Bluetooth con porcentaje, se ignora
    # XInput para no duplicarlo.
    if any(d["conectado"] and "xbox" in d["nombre"].lower() for d in bluetooth):
        mandos = []
    # Si el mando se ve por cable, no se lista además como desconectado.
    if mandos:
        bluetooth = [d for d in bluetooth
                     if d["conectado"] or "xbox" not in d["nombre"].lower()]
    lista = _headsets() + mandos + bluetooth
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