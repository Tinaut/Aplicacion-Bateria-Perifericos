import sys

a, b = sys.argv[1], sys.argv[2]


def leer(nombre):
    with open(f"mando_{nombre}.txt", encoding="utf-8") as f:
        return [linea.rstrip() for linea in f if linea.strip()]


la, lb = leer(a), leer(b)
sa, sb = set(la), set(lb)

print(f"== Solo en '{a}' ==")
for linea in la:
    if linea not in sb:
        print(linea)

print(f"\n== Solo en '{b}' ==")
for linea in lb:
    if linea not in sa:
        print(linea)