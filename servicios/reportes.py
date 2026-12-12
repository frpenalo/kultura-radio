#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# Reporte privado de cada anunciante: kulturaradio.com/reporte/<token>, siempre al día.
# Junta lo que de verdad pasó: cada vez que sonó su cuña (lo anota Liquidsoap), las
# menciones del DJ con su texto, las vistas y toques de su cintillo, y cuántas personas
# escucharon por la web y la app. No muestra teléfonos ni datos personales.
#
#   python3 reportes.py crear "919 Party" --cunas 919-party --menciones 919-party \
#           --cintillo 919-party --desde 2026-12-01
#   python3 reportes.py listar
import json, os, re, secrets, sys, time
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

ST = "/opt/subwave/state"
CLIENTES = ST + "/reportes/clientes.json"
CAMPANAS = ST + "/cunas/campanas.json"
CUNAS_LOG = ST + "/cunas/emisiones.log"
MENCIONES = ST + "/menciones/menciones.json"
MENCIONES_LOG = ST + "/menciones/emisiones.log"
CINTILLO = ST + "/patrocinio-stats.json"
OYENTES = ST + "/oyentes"
ET = ZoneInfo("America/New_York")
TOKEN_RE = re.compile(r"^[a-f0-9]{32}$")
URL = "https://kulturaradio.com/reporte/"
# Escondido (Francisco, 15-nov) hasta que la app cuente oyentes (1.0.4) y los números
# sean representativos; la página no muestra la sección si personas es 0.
MOSTRAR_OYENTES = False


def _leer(p, defecto):
    try:
        return json.load(open(p, encoding="utf-8"))
    except Exception:
        return defecto


def _cuando(t):
    d = datetime.fromtimestamp(t, ET)
    return d.strftime("%Y-%m-%d"), d.strftime("%I:%M %p").lstrip("0").lower()


def crear(cliente, cunas=(), menciones=(), cintillo=(), desde=None, hasta=None):
    clientes = _leer(CLIENTES, {})
    token = secrets.token_hex(16)
    clientes[token] = {"cliente": cliente, "cunas": list(cunas), "menciones": list(menciones),
                       "cintillo": list(cintillo), "desde": desde or datetime.now(ET).strftime("%Y-%m-%d"),
                       "hasta": hasta, "creado": time.strftime("%Y-%m-%d")}
    os.makedirs(os.path.dirname(CLIENTES), exist_ok=True)
    tmp = CLIENTES + ".tmp"
    json.dump(clientes, open(tmp, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    os.replace(tmp, CLIENTES)
    return token


def datos(token):
    """Lo que ve el cliente en su reporte, o None si el token no existe."""
    if not TOKEN_RE.match(token or ""):
        return None
    c = _leer(CLIENTES, {}).get(token)
    if not c:
        return None
    desde = datetime.strptime(c["desde"], "%Y-%m-%d").replace(tzinfo=ET)
    t0, hoy = desde.timestamp(), datetime.now(ET)

    rutas = {"/var/sub-wave/cunas/" + os.path.basename(x["archivo"])
             for x in _leer(CAMPANAS, []) if x.get("id") in c["cunas"]}
    cunas = []
    if rutas and os.path.exists(CUNAS_LOG):
        for l in open(CUNAS_LOG):
            p = l.rstrip("\n").split("\t")
            if len(p) == 2 and p[0].isdigit() and int(p[0]) >= t0 and p[1] in rutas:
                f, h = _cuando(int(p[0]))
                cunas.append({"fecha": f, "hora": h})

    menciones = []
    if c["menciones"] and os.path.exists(MENCIONES_LOG):
        for l in open(MENCIONES_LOG, encoding="utf-8"):
            p = l.rstrip("\n").split("\t")
            if len(p) == 3 and p[0].isdigit() and int(p[0]) >= t0 and p[1] in c["menciones"]:
                f, h = _cuando(int(p[0]))
                menciones.append({"fecha": f, "hora": h, "texto": p[2]})

    cintillo, vistas, toques = [], 0, 0
    stats = _leer(CINTILLO, {})
    for dia in sorted(stats):
        if dia < c["desde"]:
            continue
        v = t = 0
        for cid in c["cintillo"]:
            s = stats[dia].get(cid) or {}
            v += s.get("vista_app", 0) + s.get("vista_web", 0)
            t += s.get("toque_app", 0) + s.get("toque_web", 0)
        if v or t:
            cintillo.append({"fecha": dia, "vistas": v, "toques": t})
            vistas, toques = vistas + v, toques + t

    personas, minutos, d = set(), 0.0, desde
    while MOSTRAR_OYENTES and d.date() <= hoy.date():
        o = _leer(os.path.join(OYENTES, d.strftime("%Y-%m-%d") + ".json"), None)
        if o:
            personas |= set(o.get("personas", {}))
            minutos += sum(o.get("minutos_hora", []))
        d += timedelta(days=1)

    # El periodo nunca va al revés: antes de empezar se dice cuándo arranca; al terminar se
    # cierra en su último día ("hasta" del cliente) en vez de seguir corriendo hasta hoy.
    hoy_txt = hoy.strftime("%Y-%m-%d")
    hasta = min(hoy_txt, c["hasta"]) if c.get("hasta") else hoy_txt
    return {"cliente": c["cliente"], "desde": c["desde"], "hasta": hasta, "empieza": hoy_txt < c["desde"],
            "tiene": {"cunas": bool(c["cunas"]), "menciones": bool(c["menciones"]), "cintillo": bool(c["cintillo"])},
            "cunas": cunas, "menciones": menciones,
            "cintillo": {"vistas": vistas, "toques": toques, "por_dia": cintillo},
            "oyentes": {"personas": len(personas), "minutos": round(minutos)}}


if __name__ == "__main__":
    a = sys.argv[1:]
    if a[:1] == ["crear"] and len(a) >= 2:
        opc = {k: [] for k in ("--cunas", "--menciones", "--cintillo")}
        desde, hasta, i = None, None, 2
        while i < len(a):
            if a[i] in opc:
                opc[a[i]] = [x for x in a[i + 1].split(",") if x]
            elif a[i] == "--desde":
                desde = a[i + 1]
            elif a[i] == "--hasta":
                hasta = a[i + 1]
            i += 2
        tok = crear(a[1], opc["--cunas"], opc["--menciones"], opc["--cintillo"], desde, hasta)
        print(URL + tok)
    elif a[:1] == ["listar"]:
        for tok, c in _leer(CLIENTES, {}).items():
            print("%s  desde %s  %s%s" % (c["cliente"], c["desde"], URL, tok))
    else:
        print('uso: reportes.py crear "<cliente>" [--cunas a,b] [--menciones a] [--cintillo a] '
              '[--desde AAAA-MM-DD] [--hasta AAAA-MM-DD] | listar')
