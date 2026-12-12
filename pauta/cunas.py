#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# Programador de cunas (anuncios pagados) de Kultura Radio.
#
# Cada minuto (cron) revisa las campanas activas de state/cunas/campanas.json y,
# si a alguna le toca, escribe la ruta de su audio en state/cuna.txt.
# Liquidsoap la pone ENTRE dos canciones y anota cada emision REAL en
# state/cunas/emisiones.log: esa es la prueba para el anunciante.
#
# Reparto: el horario de cada campana (desde-hasta) se divide en tantas
# ventanas iguales como emisiones por dia; en cada ventana sale una vez, con un
# desfase propio de la campana para que no salgan todas a la misma hora.
#
# Uso:  cunas.py                      (lo corre cron)
#       cunas.py reporte <id> [dias]  (emisiones de una campana; 30 dias)
#       cunas.py simular              (dice que haria ahora, sin escribir nada)
import json, os, sys, time, zlib
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

ST = "/opt/subwave/state"
DIR = ST + "/cunas"
CAMPANAS = DIR + "/campanas.json"
EMISIONES = DIR + "/emisiones.log"
PENDIENTES = DIR + "/pendientes.json"
CUNA_TXT = ST + "/cuna.txt"
SAY_TXT = ST + "/say.txt"
MENCIONES_LOG = ST + "/menciones/emisiones.log"   # menciones del DJ (menciones.py)
ET = ZoneInfo("America/New_York")
SEPARACION_S = 8 * 60      # minimo entre dos cunas cualesquiera
ESPERA_S = 20 * 60         # una cuna en cola que no sono en 20 min se reintenta
MAX_INTENTOS = 2           # por ventana: sin registro de emision, no se insiste mas

def log(msg):
    print(time.strftime("%Y-%m-%d %H:%M:%S ") + msg, flush=True)

def leer_json(p, defecto):
    try:
        return json.load(open(p))
    except Exception:
        return defecto

def emisiones():
    """[(epoch, ruta_en_contenedor)] de lo que REALMENTE sono."""
    out = []
    try:
        for linea in open(EMISIONES):
            partes = linea.rstrip("\n").split("\t")
            if len(partes) == 2 and partes[0].isdigit():
                out.append((int(partes[0]), partes[1]))
    except FileNotFoundError:
        pass
    return out

def ultima_mencion():
    try:
        ts = [int(l.split("\t")[0]) for l in open(MENCIONES_LOG) if l.split("\t")[0].isdigit()]
        return max(ts) if ts else 0
    except FileNotFoundError:
        return 0

def ruta_contenedor(c):
    return "/var/sub-wave/cunas/" + os.path.basename(c["archivo"])

def ventanas(c, dia):
    """Inicio y fin (epoch) de cada ventana del dia para la campana."""
    desde, hasta = int(c.get("desde", 7)), int(c.get("hasta", 22))
    n = max(1, int(c.get("por_dia", 3)))
    base = datetime(dia.year, dia.month, dia.day, tzinfo=ET)
    ini, fin = base + timedelta(hours=desde), base + timedelta(hours=hasta)
    paso = (fin - ini) / n
    return [(int((ini + paso * i).timestamp()), int((ini + paso * (i + 1)).timestamp())) for i in range(n)]

def vigente(c, hoy):
    if not c.get("activa"):
        return False
    if c.get("inicio") and hoy.isoformat() < c["inicio"]:
        return False
    if c.get("fin") and hoy.isoformat() > c["fin"]:
        return False
    return os.path.exists(c["archivo"])

def que_toca(ahora=None):
    """La campana que debe sonar ahora (o None) y la razon."""
    ahora = ahora or time.time()
    hoy = datetime.fromtimestamp(ahora, ET).date()
    em = emisiones()
    if em and ahora - em[-1][0] < SEPARACION_S:
        return None, "separacion minima"
    if ahora - ultima_mencion() < SEPARACION_S:
        return None, "separacion minima (mencion del DJ)"
    pend = leer_json(PENDIENTES, {})
    if any(ahora - p["t"] < ESPERA_S and not any(r == p["ruta"] and t >= p["t"] for t, r in em)
           for p in pend.values()):
        return None, "hay una cuna en cola"
    if os.path.exists(CUNA_TXT) or os.path.exists(SAY_TXT):
        return None, "canal ocupado"
    candidatas = []
    for c in leer_json(CAMPANAS, []):
        if not vigente(c, hoy):
            continue
        ruta = ruta_contenedor(c)
        desfase = zlib.crc32(c["id"].encode()) % 1200   # hasta 20 min, fijo por campana
        for ini, fin in ventanas(c, hoy):
            if not (ini + desfase <= ahora < fin):
                continue
            if any(ini <= t < fin and r == ruta for t, r in em):
                continue
            intentos = (pend.get(c["id"]) or {}).get("intentos", [])
            if sum(1 for x in intentos if ini <= x < fin) >= MAX_INTENTOS:
                continue
            candidatas.append((ini, c))
    if not candidatas:
        return None, "nada pendiente"
    candidatas.sort(key=lambda x: x[0])
    return candidatas[0][1], "le toca"

def turno():
    c, razon = que_toca()
    if not c:
        return
    open(CUNA_TXT, "w").write(ruta_contenedor(c))
    ahora = time.time()
    pend = {k: p for k, p in leer_json(PENDIENTES, {}).items() if ahora - p["t"] < 86400}
    previos = [x for x in (pend.get(c["id"]) or {}).get("intentos", []) if ahora - x < 86400]
    pend[c["id"]] = {"t": ahora, "ruta": ruta_contenedor(c), "intentos": previos + [ahora]}
    json.dump(pend, open(PENDIENTES, "w"))
    log("en cola: %s" % c["id"])

def reporte(cid, dias=30):
    camp = {c["id"]: c for c in leer_json(CAMPANAS, [])}
    if cid not in camp:
        print("No existe la campana %s" % cid)
        return
    ruta = ruta_contenedor(camp[cid])
    desde = time.time() - dias * 86400
    filas = [t for t, r in emisiones() if r == ruta and t >= desde]
    print("Campana: %s (%s)" % (camp[cid].get("cliente", cid), cid))
    print("Emisiones en los ultimos %d dias: %d" % (dias, len(filas)))
    por_dia = {}
    for t in filas:
        d = datetime.fromtimestamp(t, ET)
        por_dia.setdefault(d.strftime("%Y-%m-%d"), []).append(d.strftime("%I:%M %p"))
    for d in sorted(por_dia):
        print("  %s  %d  %s" % (d, len(por_dia[d]), ", ".join(por_dia[d])))

if __name__ == "__main__":
    os.makedirs(DIR, exist_ok=True)
    if len(sys.argv) > 1 and sys.argv[1] == "reporte":
        reporte(sys.argv[2], int(sys.argv[3]) if len(sys.argv) > 3 else 30)
    elif len(sys.argv) > 1 and sys.argv[1] == "simular":
        c, razon = que_toca()
        print((c["id"] + ": " if c else "") + razon)
    else:
        turno()
