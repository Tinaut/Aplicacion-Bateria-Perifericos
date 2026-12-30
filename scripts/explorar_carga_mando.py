import subprocess
import sys

etiqueta = sys.argv[1] if len(sys.argv) > 1 else "prueba"

PS = r"""
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
try {
    [void][Windows.Gaming.Input.Gamepad, Windows.Gaming.Input, ContentType=WindowsRuntime]
    [void][Windows.Devices.Power.BatteryReport, Windows.Devices.Power, ContentType=WindowsRuntime]
    Start-Sleep -Seconds 2
    $lista = [Windows.Gaming.Input.Gamepad]::Gamepads
    "Mandos detectados: " + $lista.Count
    foreach ($g in $lista) {
        $r = $g.TryGetBatteryReport()
        if ($r -eq $null) { "Sin informe de bateria"; continue }
        "Estado: " + $r.Status
        "Carga restante (mWh): " + $r.RemainingCapacityInMilliwattHours
        "Capacidad llena (mWh): " + $r.FullChargeCapacityInMilliwattHours
        "Ritmo de carga (mW): " + $r.ChargeRateInMilliwatts
    }
} catch {
    "Error: " + $_.Exception.Message
}
"""

r = subprocess.run(["powershell", "-NoProfile", "-Command", PS],
                   capture_output=True, text=True, encoding="utf-8",
                   timeout=60)
texto = (r.stdout or "") + (r.stderr or "")
print(f"== Informe de batería del mando ({etiqueta}) ==")
print(texto)
with open(f"carga_{etiqueta}.txt", "w", encoding="utf-8") as f:
    f.write(texto)