#!/usr/bin/env python3
# Programador de los ADBREAK de Live365 (paquete With Ads, 28-nov-2026). Reglas de Live365: al menos
# 4 min de sus anuncios por hora, cortes de máximo 2 min y al menos 15 min entre cortes. Los archivos de
# 60 s entran entre canciones (de 0 a 6, dentro del mix de baladas); como eso no cae a la hora exacta, se
# lleva una cuenta: casi siempre un corte de 60 s y uno de 2 archivos (120 s) cuando va atrasado.
# Cron cada minuto. Liquidsoap lee adbreak/dia.txt o noche.txt y anota cada emisión real en
# adbreak/emisiones.log (epoch \t archivo), que es lo que se cuenta.
import datetime, glob, json, os, time
from zoneinfo import ZoneInfo

S = "/opt/subwave/state/adbreak"
LIQ = "/var/sub-wave/adbreak"
ESTADO = S + "/estado.json"
POR_HORA = 252.0          # 4 min por hora y un 5 % de margen (la franja de 23:45 a 0:00 no pide)
DURACION = 60             # cada archivo
ENTRE = 15 * 60           # mínimo entre el fin de un corte y el inicio del siguiente
TOPE_DEUDA = 120          # nunca más de un corte doble para ponerse al día
VENCE = 25 * 60           # un pedido que no sonó en 25 min se da por perdido


def log(msg):
    print(time.strftime("%Y-%m-%d %H:%M:%S"), msg, flush=True)


def main():
    ahora = time.time()
    archivos = sorted(glob.glob(S + "/archivos/*.mp3"))
    if not archivos:
        return log("sin archivos ADBREAK")
    try:
        st = json.load(open(ESTADO))
    except Exception:
        # Arranca con un corte debido, para que el primero salga pronto.
        st = {"desde": ahora - DURACION * 3600 / POR_HORA, "indice": 0, "pendiente": None}
    emisiones = []
    try:
        for l in open(S + "/emisiones.log"):
            p = l.split("\t")
            if p[0].strip().isdigit():
                emisiones.append(int(p[0]))
    except FileNotFoundError:
        pass
    emisiones = [t for t in emisiones if t >= st["desde"] - 3600]
    al_aire = DURACION * len([t for t in emisiones if t >= st["desde"]])
    deuda = POR_HORA / 3600 * (ahora - st["desde"]) - al_aire
    if deuda > TOPE_DEUDA:
        # Tras una caída larga no se recupera todo de golpe: se perdona lo que pase del tope.
        st["desde"] += (deuda - TOPE_DEUDA) * 3600 / POR_HORA
        deuda = TOPE_DEUDA

    def guardar():
        json.dump(st, open(ESTADO + ".tmp", "w"))
        os.replace(ESTADO + ".tmp", ESTADO)

    if st.get("pendiente"):
        if any(t >= st["pendiente"] - 5 for t in emisiones):
            st["pendiente"] = None
        elif ahora - st["pendiente"] > VENCE:
            log("el pedido de las %s no sonó; se vuelve a pedir" % time.strftime("%H:%M", time.localtime(st["pendiente"])))
            st["pendiente"] = None
        else:
            return guardar()
    if os.path.exists(S + "/dia.txt") or os.path.exists(S + "/noche.txt"):
        return guardar()
    ultimo_fin = max(emisiones) + DURACION if emisiones else 0
    if ahora - ultimo_fin < ENTRE or deuda < 0:
        return guardar()
    et = datetime.datetime.now(ZoneInfo("America/New_York"))
    if et.hour == 23 and et.minute >= 45:
        # Lo que entra entre canciones esperaría hasta las 6 si lo agarra la madrugada.
        return guardar()
    n = 2 if deuda >= 2 * DURACION else 1
    rutas = []
    for _ in range(n):
        st["indice"] = (st.get("indice", 0) % len(archivos)) + 1
        rutas.append(LIQ + "/archivos/" + os.path.basename(archivos[st["indice"] - 1]))
    cola = "noche" if et.hour < 6 else "dia"
    with open(S + "/%s.txt.tmp" % cola, "w") as f:
        f.write("\n".join(rutas) + "\n")
    os.replace(S + "/%s.txt.tmp" % cola, S + "/%s.txt" % cola)
    st["pendiente"] = ahora
    log("pedido %s: %d archivo(s), deuda %.0f s · %s" % (cola, n, deuda, ", ".join(os.path.basename(r) for r in rutas)))
    guardar()


if __name__ == "__main__":
    main()
