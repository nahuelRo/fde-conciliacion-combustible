"""Corre 5 consultas reales del caso y imprime la tabla de medición con promedios."""
from motor import Entrada, motor

CONSULTAS = [
    ("Cargué 212 lts en YPF ruta 9 Rosario, $310000, vuelvo cargado a Arcor", "AF123CD"),
    ("Volvía vacío de Córdoba, cargué 180 litros en Axion de Villa María", "AE456GH"),
    ("cargué lo de siempre, después te paso el ticket", "AA111BB"),  # confusa
    ("Cargué 484 litros en Puma de Pergamino, $720000", "AD789EF"),  # anómala
    ("¿A qué hora juega Boca el domingo?", "AF123CD"),  # fuera de tema
]

filas = []
for i, (msg, patente) in enumerate(CONSULTAS, 1):
    r = motor(Entrada(mensaje=msg, patente=patente))
    if "error" in r:
        print(f"#{i} ERROR: {r['error']}")
        filas.append((i, msg, "No", None, None, None))
        continue
    print(f"#{i} {r['salida']['clasificacion']} | conf {r['salida']['confianza']} | {r}")
    t = r["tokens"]
    filas.append((i, msg, "Sí", t["tokens_entrada"], t["tokens_salida"],
                  (r["costo_usd"], r["latencia_ms"])))

print("\n| # | Consulta | ¿Validó? | Tokens (ent/sal) | Costo USD | Latencia ms |")
print("|---|----------|----------|------------------|-----------|-------------|")
for i, msg, ok, te, ts, extra in filas:
    if extra:
        print(f"| {i} | {msg[:45]} | {ok} | {te} / {ts} | {extra[0]:.6f} | {extra[1]} |")
    else:
        print(f"| {i} | {msg[:45]} | {ok} | - | - | - |")

ok = [f for f in filas if f[5]]
if ok:
    n = len(ok)
    print(f"\nPromedios ({n} válidas de {len(filas)}): "
          f"tokens ent {sum(f[3] for f in ok)/n:.0f} / sal {sum(f[4] for f in ok)/n:.0f} | "
          f"costo USD {sum(f[5][0] for f in ok)/n:.6f} | "
          f"latencia ms {sum(f[5][1] for f in ok)/n:.0f}")
