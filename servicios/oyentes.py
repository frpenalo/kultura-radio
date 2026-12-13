#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# Conteo de PERSONAS que escuchan Kultura por la web y la app. Cada navegador o
# teléfono manda un id anónimo al azar: "inicio" al sonar, "sigue" cada 5 min y
# "fin" al parar. No se guarda IP ni nada personal; solo el resumen de cada día
# (hora de Raleigh) en state/oyentes/AAAA-MM-DD.json.
#   python3 oyentes.py reporte [AAAA-MM-DD | AAAA-MM]
import json, os, re, sys, threading, time
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

ESTADO = os.environ.get("KR_OYENTES", "/opt/subwave/state/oyentes")
ET = ZoneInfo("America/New_York")
VENTANA = 7 * 60          # sin aviso en este tiempo, ya no está escuchando
ID_RE = re.compile(r"^[a-z0-9]{16,40}$")
PLATAFORMAS = ("web", "android", "ios")
NUEVOS_POR_IP_HORA = 20   # freno a quien invente ids para inflar el número
NUEVOS_POR_IP_DIA = 60
ACTIVOS_POR_IP = 10       # una casa o un trabajo; más que eso a la vez es un script
# Campañas: el código viene del enlace (?c=fb-ads-1) y se guarda el primero con el que llegó cada id.
CODIGO_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,39}$")
EVENTOS_VISITA = ("visita", "ios", "android")
VISITAS_POR_IP_DIA = 50

_lock = threading.Lock()
_activos = {}             # id -> {"ultimo": ts, "p": plataforma, "eq": bool}
_dia = None
_guardado = 0.0
_nuevos_ip = {}           # ip -> [ts de ids nuevos]
_origenes = None          # id -> [campaña, ts] (y un 1 al final si es la misma conexión con un id nuevo)
_vistos = {}              # (fecha, ip, campaña, evento) -> 1, para contar una visita por persona y día


def _fecha(ts=None):
    return datetime.fromtimestamp(ts or time.time(), ET).strftime("%Y-%m-%d")


def _vacio(fecha):
    return {"fecha": fecha, "personas": {}, "equipo": [], "pico": 0, "pico_hora": None,
            "minutos_hora": [0.0] * 24, "plataformas": {p: 0 for p in PLATAFORMAS}}


def _archivo(fecha):
    return os.path.join(ESTADO, fecha + ".json")


def _cargar(fecha):
    try:
        return json.load(open(_archivo(fecha), encoding="utf-8"))
    except (OSError, ValueError):
        return _vacio(fecha)


def _guardar(forzar=False):
    global _guardado
    if not _dia or (not forzar and time.time() - _guardado < 60):
        return
    os.makedirs(ESTADO, exist_ok=True)
    tmp = _archivo(_dia["fecha"]) + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(_dia, f, ensure_ascii=False)
    os.replace(tmp, _archivo(_dia["fecha"]))
    _guardado = time.time()


def _hoy(ahora):
    global _dia
    f = _fecha(ahora)
    if _dia is None or _dia["fecha"] != f:
        _guardar(forzar=True)
        _dia = _cargar(f)
    return _dia


def _escuchando(ahora):
    for k in [k for k, v in _activos.items() if ahora - v["ultimo"] > VENTANA]:
        del _activos[k]
    return sum(1 for v in _activos.values() if not v["eq"])


def codigo(c):
    c = str(c or "").strip().lower()[:40]
    return c if CODIGO_RE.match(c) else ""


def _archivo_origenes():
    return os.path.join(ESTADO, "origenes.json")


def _cargar_origenes():
    global _origenes
    if _origenes is None:
        try:
            _origenes = json.load(open(_archivo_origenes(), encoding="utf-8"))
        except (OSError, ValueError):
            _origenes = {}
    return _origenes


def _escribir(ruta, datos):
    os.makedirs(os.path.dirname(ruta), exist_ok=True)
    with open(ruta + ".tmp", "w", encoding="utf-8") as f:
        json.dump(datos, f, ensure_ascii=False)
    os.replace(ruta + ".tmp", ruta)


def _ya_visto(ip, c, ev):
    """Marca lo que hizo esta conexión hoy con la campaña. True si ya lo había hecho. La IP no sale de memoria."""
    f = _fecha()
    if len(_vistos) > 50000 or any(k[0] != f for k in list(_vistos)[:1]):
        _vistos.clear()
    visto = (f, ip, c, ev) in _vistos
    _vistos[(f, ip, c, ev)] = 1
    return visto


def aviso(d, ip):
    """Un aviso del reproductor. Devuelve False si se descartó."""
    oid, ev = str(d.get("id", "")), d.get("ev")
    p = d.get("p") if d.get("p") in PLATAFORMAS else "web"
    eq = bool(d.get("eq"))
    if not ID_RE.match(oid) or ev not in ("inicio", "sigue", "fin"):
        return False
    ahora = time.time()
    with _lock:
        dia = _hoy(ahora)
        previo = _activos.get(oid)
        if previo is None and ev != "fin":
            _escuchando(ahora)
            if sum(1 for v in _activos.values() if v.get("ip") == ip) >= ACTIVOS_POR_IP:
                return False
        if previo is None and oid not in dia["personas"] and oid not in dia["equipo"]:
            lst = [t for t in _nuevos_ip.get(ip, []) if ahora - t < 86400]
            if len(lst) >= NUEVOS_POR_IP_DIA or len([t for t in lst if ahora - t < 3600]) >= NUEVOS_POR_IP_HORA:
                _nuevos_ip[ip] = lst
                return False
            _nuevos_ip[ip] = lst + [ahora]
            if len(_nuevos_ip) > 20000:
                _nuevos_ip.clear()
        o = codigo(d.get("o"))
        if o and not eq:
            origenes = _cargar_origenes()
            if oid not in origenes:
                # Facebook no conserva el id entre una ventana y otra: cada vez que se abre el anuncio
                # llega uno nuevo. Para la campaña cuenta uno por conexión y día.
                origenes[oid] = [o, int(ahora)] + ([1] if _ya_visto(ip, o, "oyente") else [])
                # Igual que los resúmenes diarios: nada de más de 13 meses (política de privacidad).
                for k in [k for k, v in origenes.items() if ahora - v[1] > 400 * 86400]:
                    del origenes[k]
                _escribir(_archivo_origenes(), origenes)
        if eq:
            if oid not in dia["equipo"]:
                dia["equipo"].append(oid)
        elif oid not in dia["personas"]:
            dia["personas"][oid] = p
            dia["plataformas"][p] = dia["plataformas"].get(p, 0) + 1
        if previo and not eq and ev != "inicio":
            minutos = min(ahora - previo["ultimo"], VENTANA) / 60.0
            hora = datetime.fromtimestamp(ahora, ET).hour
            dia["minutos_hora"][hora] = round(dia["minutos_hora"][hora] + minutos, 2)
        if ev == "fin":
            _activos.pop(oid, None)
        else:
            _activos[oid] = {"ultimo": ahora, "p": p, "eq": eq, "ip": ip}
        n = _escuchando(ahora)
        if n > dia["pico"]:
            dia["pico"] = n
            dia["pico_hora"] = datetime.fromtimestamp(ahora, ET).strftime("%H:%M")
        _guardar(forzar=ev == "fin")
    return True


def visita(d, ip):
    """Una visita o un toque a una tienda desde un enlace con campaña. Cuenta una por persona y día."""
    c, ev = codigo(d.get("c")), d.get("ev")
    if not c or ev not in EVENTOS_VISITA:
        return False
    with _lock:
        f = _fecha()
        if (f, ip, c, ev) not in _vistos and sum(1 for k in _vistos if k[:2] == (f, ip)) >= VISITAS_POR_IP_DIA:
            return False
        if _ya_visto(ip, c, ev):
            return True
        ruta = os.path.join(ESTADO, "campanas", f + ".json")
        try:
            dia = json.load(open(ruta, encoding="utf-8"))
        except (OSError, ValueError):
            dia = {}
        fila = dia.setdefault(c, {})
        fila[ev] = fila.get(ev, 0) + 1
        _escribir(ruta, dia)
    return True


def campanas(dias=30):
    """Por campaña: visitas, toques a las tiendas, oyentes que llegaron por ella y cuántos volvieron
    (3 días o más de escucha en los últimos 7)."""
    with _lock:
        _guardar(forzar=True)
        origenes = dict(_cargar_origenes())
    fechas = [(datetime.now(ET) - timedelta(days=i)).strftime("%Y-%m-%d") for i in range(dias)]
    dias_por_id, en7 = {}, {}
    for i, f in enumerate(fechas):
        for oid in _cargar(f)["personas"]:
            dias_por_id[oid] = dias_por_id.get(oid, 0) + 1
            if i < 7:
                en7[oid] = en7.get(oid, 0) + 1
    filas = {}
    for f in fechas:
        try:
            dia = json.load(open(os.path.join(ESTADO, "campanas", f + ".json"), encoding="utf-8"))
        except (OSError, ValueError):
            continue
        for c, evs in dia.items():
            fila = filas.setdefault(c, {"codigo": c, "visita": 0, "ios": 0, "android": 0})
            for ev, n in evs.items():
                fila[ev] = fila.get(ev, 0) + n
    for oid, v in origenes.items():
        c, repetido = v[0], len(v) > 2
        fila = filas.setdefault(c, {"codigo": c, "visita": 0, "ios": 0, "android": 0})
        if oid in dias_por_id and not repetido:
            fila["oyentes"] = fila.get("oyentes", 0) + 1
            if en7.get(oid, 0) >= 3:
                fila["recurrentes"] = fila.get("recurrentes", 0) + 1
    out = []
    for fila in filas.values():
        fila.setdefault("oyentes", 0)
        fila.setdefault("recurrentes", 0)
        out.append(fila)
    out.sort(key=lambda x: (-x["oyentes"], -x["visita"], x["codigo"]))
    return {"dias": dias, "campanas": out}


def ahora():
    with _lock:
        return _escuchando(time.time())


def resumen(dias=30):
    """Para la pestaña Oyentes del Curador: ahora, hoy, 7 y 30 días."""
    with _lock:
        hoy = _hoy(time.time())
        _guardar(forzar=True)
        en_vivo = _escuchando(time.time())
        hoy = json.loads(json.dumps(hoy))
    fechas = [(datetime.now(ET) - timedelta(days=i)).strftime("%Y-%m-%d") for i in range(dias)]
    por_dia, unicos7, unicos30 = [], set(), set()
    for i, f in enumerate(fechas):
        d = hoy if i == 0 else _cargar(f)
        ids = set(d["personas"])
        unicos30 |= ids
        if i < 7:
            unicos7 |= ids
        por_dia.append({"fecha": f, "personas": len(ids), "pico": d["pico"], "pico_hora": d["pico_hora"],
                        "minutos": round(sum(d["minutos_hora"])), "plataformas": d["plataformas"]})
    return {"ahora": en_vivo, "hoy": por_dia[0], "minutos_hora_hoy": [round(m) for m in hoy["minutos_hora"]],
            "equipo_hoy": len(hoy["equipo"]), "semana": len(unicos7), "mes": len(unicos30), "dias": por_dia}


def _reporte(cual):
    fechas = sorted(f[:-5] for f in os.listdir(ESTADO) if f.endswith(".json") and f.startswith(cual))
    unicos, minutos, pico = set(), [0.0] * 24, (0, None, None)
    for f in fechas:
        d = _cargar(f)
        unicos |= set(d["personas"])
        minutos = [a + b for a, b in zip(minutos, d["minutos_hora"])]
        if d["pico"] > pico[0]:
            pico = (d["pico"], f, d["pico_hora"])
    print("Oyentes de Kultura · %s (hora de Raleigh)" % cual)
    print("  Personas distintas: %d" % len(unicos))
    print("  Máximo a la vez: %d%s" % (pico[0], " (%s a las %s)" % (pico[1], pico[2]) if pico[1] else ""))
    print("  Minutos escuchados: %d" % sum(minutos))
    for h, m in enumerate(minutos):
        if m >= 1:
            print("    %2d:00  %d min" % (h, m))


if __name__ == "__main__":
    if len(sys.argv) >= 2 and sys.argv[1] == "reporte":
        _reporte(sys.argv[2] if len(sys.argv) > 2 else _fecha())
    elif len(sys.argv) >= 2 and sys.argv[1] == "campanas":
        for x in campanas(int(sys.argv[2]) if len(sys.argv) > 2 else 30)["campanas"]:
            print("%-20s visitas %3d · App Store %3d · Google Play %3d · oyentes %3d · volvieron %3d"
                  % (x["codigo"], x["visita"], x["ios"], x["android"], x["oyentes"], x["recurrentes"]))
    else:
        print("uso: oyentes.py reporte [AAAA-MM-DD | AAAA-MM] | campanas [días]")
