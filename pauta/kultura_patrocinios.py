#!/usr/bin/env python3
# Patrocinio de segmentos (El Tránsito, por ahora). La config vive en
# state/patrocinios.json; cada emisión queda en state/patrocinios/emisiones.log
# como prueba para el reporte mensual del patrocinador.
#   python3 kultura_patrocinios.py reporte transito 2026-11
import json, os, sys, time
from datetime import datetime
from zoneinfo import ZoneInfo

ARCHIVO = os.environ.get("KR_PATROCINIOS", "/opt/subwave/state/patrocinios.json")
LOG = os.environ.get("KR_PATROCINIOS_LOG", "/opt/subwave/state/patrocinios/emisiones.log")
ET = ZoneInfo("America/New_York")
NOMBRES = {"transito": "El Tránsito"}

def activo(segmento):
    """El patrocinio del segmento si está activo y completo; si no, None."""
    try:
        p = json.load(open(ARCHIVO, encoding="utf-8")).get(segmento) or {}
    except Exception:
        return None
    if p.get("activo") and p.get("negocio") and p.get("inicio"):
        return p
    return None

def registrar(segmento, negocio, texto):
    os.makedirs(os.path.dirname(LOG), exist_ok=True)
    with open(LOG, "a", encoding="utf-8") as f:
        f.write("%d\t%s\t%s\t%s\n" % (time.time(), segmento, negocio, texto.replace("\t", " ").replace("\n", " ")))

def reporte(segmento, mes):
    filas = []
    try:
        for l in open(LOG, encoding="utf-8"):
            ts, seg, negocio, texto = l.rstrip("\n").split("\t", 3)
            d = datetime.fromtimestamp(int(ts), ET)
            if seg == segmento and d.strftime("%Y-%m") == mes:
                filas.append((d, negocio))
    except FileNotFoundError:
        pass
    negocios = sorted({n for _, n in filas})
    print("%s · %s · %s: %d veces al aire" % (NOMBRES.get(segmento, segmento), " / ".join(negocios) or "sin patrocinador", mes, len(filas)))
    for d, n in filas:
        print("  %s  %s" % (d.strftime("%d/%m %I:%M %p"), n))

if __name__ == "__main__":
    if len(sys.argv) == 4 and sys.argv[1] == "reporte":
        reporte(sys.argv[2], sys.argv[3])
    else:
        print("uso: kultura_patrocinios.py reporte <segmento> <AAAA-MM>")
