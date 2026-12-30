import sys

from PIL import Image
from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication, QImage, QPainter

from iconos import dibujar_logo

app = QGuiApplication(sys.argv)

LADO = 256
imagen = QImage(LADO, LADO, QImage.Format_ARGB32)
imagen.fill(Qt.transparent)

p = QPainter(imagen)
p.scale(LADO / 100, LADO / 100)
dibujar_logo(p)
p.end()

print("icono.png:", imagen.save("icono.png"))

# El .ico se genera con Pillow, con varios tamaños para que se vea nítido.
png = Image.open("icono.png").convert("RGBA")
png.save("icono.ico", sizes=[(16, 16), (24, 24), (32, 32), (48, 48),
                             (64, 64), (128, 128), (256, 256)])
print("icono.ico creado")