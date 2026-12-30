import ctypes
import subprocess
import sys

etiqueta = sys.argv[1] if len(sys.argv) > 1 else "prueba"
lineas = []


def p(texto=""):
    print(texto)
    lineas.append(str(texto))


class BATERIA(ctypes.Structure):
    _fields_ = [("tipo", ctypes.c_ubyte), ("nivel", ctypes.c_ubyte)]


class GAMEPAD(ctypes.Structure):
    _fields_ = [("botones", ctypes.c_ushort), ("lt", ctypes.c_ubyte),
                ("rt", ctypes.c_ubyte), ("lx", ctypes.c_short),
                ("ly", ctypes.c_short), ("rx", ctypes.c_short),
                ("ry", ctypes.c_short)]


class ESTADO(ctypes.Structure):
    _fields_ = [("paquete", ctypes.c_uint), ("gamepad", GAMEPAD)]


p(f"== XInput ({etiqueta}) ==")
xinput = ctypes.WinDLL("xinput1_4")
for i in range(4):
    estado = ESTADO()
    r_estado = xinput.XInputGetState(i, ctypes.byref(estado))
    bat = BATERIA()
    r_bat = xinput.XInputGetBatteryInformation(i, 0, ctypes.byref(bat))
    p(f"slot {i}: GetState={r_estado} (0 = conectado, 1167 = no) | "
      f"Bateria={r_bat} tipo={bat.tipo} nivel={bat.nivel}")

PS_DISPOSITIVOS = r"""
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
Get-PnpDevice | Where-Object {
    $_.FriendlyName -like '*Xbox*' -or $_.InstanceId -like '*VID_045E*' } |
  ForEach-Object {
    "{0} | clase={1} | estado={2} | presente={3} | id={4}" -f $_.FriendlyName, $_.Class, $_.Status, $_.Present, $_.InstanceId
  }
"""

PS_PROPIEDADES = r"""
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$d = Get-PnpDevice | Where-Object {
    $_.InstanceId -like 'BTHLE\DEV_*' -and $_.FriendlyName -like '*Xbox*' } |
  Select-Object -First 1
if ($d) {
    Get-PnpDeviceProperty -InstanceId $d.InstanceId | ForEach-Object {
        "{0} = {1}" -f $_.KeyName, $_.Data }
} else { "No hay un dispositivo Bluetooth LE Xbox" }
"""


def powershell(codigo):
    r = subprocess.run(["powershell", "-NoProfile", "-Command", codigo],
                       capture_output=True, text=True, encoding="utf-8",
                       timeout=180)
    return (r.stdout or "") + (r.stderr or "")


p("\n== Dispositivos de Windows (Xbox / Microsoft) ==")
p(powershell(PS_DISPOSITIVOS))
p("== Propiedades del mando Bluetooth ==")
p(powershell(PS_PROPIEDADES))

with open(f"mando_{etiqueta}.txt", "w", encoding="utf-8") as f:
    f.write("\n".join(lineas))
print(f"\nGuardado en mando_{etiqueta}.txt")