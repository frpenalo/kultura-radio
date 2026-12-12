#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# Menciones del DJ (incluidas en Kultura 360): el DJ nombra al patrocinador con sus
# palabras, a horas repartidas en el día, usando SOLO los datos que aprobó el cliente.
#
# Cada minuto (cron) revisa las campañas de state/menciones/menciones.json; si a una le
# toca, Haiku escribe la frase en la voz del DJ, se verifica que diga el nombre (y que lo
# presente como patrocinador, si no es de la casa) y sale por /dj/say. El filtro del aire
# (krVozApta en controller/tts.ts) deja pasar la mención solo para campañas activas.
# Cada emisión aceptada queda en state/menciones/emisiones.log (prueba para el cliente).
#
# Campaña: {"id", "negocio", "datos", "por_dia", "desde", "hasta", "inicio", "fin",
#           "activa", "casa" (true = de Kultura, sin decir "patrocinador")}
#
# Uso:  menciones.py                      (lo corre cron)
#       menciones.py reporte <id> [dias]
#       menciones.py simular              (dice qué haría ahora, sin hacer nada)
#       menciones.py probar <id>          (genera y la manda al aire ya; cuenta como emisión)
import re, base64, json, os, sys, time, unicodedata, urllib.request, zlib
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

ST = "/opt/subwave/state"
DIR = ST + "/menciones"
CAMPANAS = DIR + "/menciones.json"
EMISIONES = DIR + "/emisiones.log"
INTENTOS = DIR + "/intentos.json"
CUNAS_LOG = ST + "/cunas/emisiones.log"
SAY_TXT, CUNA_TXT = ST + "/say.txt", ST + "/cuna.txt"
ET = ZoneInfo("America/New_York")
SEPARACION_S = 8 * 60      # mínimo con cualquier cuña o mención
MAX_INTENTOS = 2           # por ventana
BASE = "https://kulturaradio.com/api"


def env(k):
    for l in open("/opt/subwave/.env"):
        if l.startswith(k + "="):
            return l.split("=", 1)[1].strip()
    return ""


def log(m):
    print(time.strftime("%Y-%m-%d %H:%M:%S ") + m, flush=True)


def leer(p, defecto):
    try:
        return json.load(open(p, encoding="utf-8"))
    except Exception:
        return defecto


def norm(s):
    s = unicodedata.normalize("NFD", s.lower())
    return "".join(c for c in s if unicodedata.category(c) != "Mn")


def emisiones():
    out = []
    try:
        for l in open(EMISIONES, encoding="utf-8"):
            p = l.rstrip("\n").split("\t")
            if len(p) >= 2 and p[0].isdigit():
                out.append((int(p[0]), p[1]))
    except FileNotFoundError:
        pass
    return out


def ultima_cuna():
    try:
        ts = [int(l.split("\t")[0]) for l in open(CUNAS_LOG) if l.split("\t")[0].isdigit()]
        return max(ts) if ts else 0
    except FileNotFoundError:
        return 0


def ventanas(c, dia):
    desde, hasta = int(c.get("desde", 9)), int(c.get("hasta", 21))
    n = max(1, int(c.get("por_dia", 2)))
    base = datetime(dia.year, dia.month, dia.day, tzinfo=ET)
    ini, fin = base + timedelta(hours=desde), base + timedelta(hours=hasta)
    paso = (fin - ini) / n
    return [(int((ini + paso * i).timestamp()), int((ini + paso * (i + 1)).timestamp())) for i in range(n)]


def vigente(c, hoy):
    return bool(c.get("activa")) and not (c.get("inicio") and hoy.isoformat() < c["inicio"]) \
        and not (c.get("fin") and hoy.isoformat() > c["fin"])


def que_toca(ahora=None):
    ahora = ahora or time.time()
    hoy = datetime.fromtimestamp(ahora, ET).date()
    em = emisiones()
    ultimo = max([t for t, _ in em] + [ultima_cuna()])
    if ahora - ultimo < SEPARACION_S:
        return None, "separacion minima"
    if os.path.exists(SAY_TXT) or os.path.exists(CUNA_TXT):
        return None, "canal ocupado"
    intentos = leer(INTENTOS, {})
    candidatas = []
    for c in leer(CAMPANAS, []):
        if not vigente(c, hoy):
            continue
        desfase = zlib.crc32(("m-" + c["id"]).encode()) % 1500   # hasta 25 min, fijo por campaña
        for ini, fin in ventanas(c, hoy):
            if not (ini + desfase <= ahora < fin):
                continue
            if any(ini <= t < fin and i == c["id"] for t, i in em):
                continue
            if sum(1 for x in intentos.get(c["id"], []) if ini <= x < fin) >= MAX_INTENTOS:
                continue
            candidatas.append((ini, c))
    if not candidatas:
        return None, "nada pendiente"
    candidatas.sort(key=lambda x: x[0])
    return candidatas[0][1], "le toca"


VOSEO_RE = re.compile(
    # Solo formas que en tú no existen: donde tú y vos difieren apenas en la tilde, se exige la tilde.
    r"\b(vos|sos|ten[eé]s|quer[eé]s|pod[eé]s|sabés|hacés|dec[ií]s|ven[ií]s|viv[ií]s|usás|buscás|necesitás|"
    r"tomás|llamás|escuchás|vendés|comprás|publicás|mirás|andás|pensás|"
    r"publicá|escuchá|mirá|llamá|comprá|vendé|poné|decí|vení|salí|aprovechá|escribí|entrá|buscá|sintonizá|"
    r"disfrutá|pasá|contá|andá|tomá|dejá|fijate|sumate|quedate|animate|contanos|escribinos|llamanos|seguinos)\b")


def tiene_voseo(texto):
    return bool(VOSEO_RE.search(texto.lower()))


def escribir(c):
    """La frase del DJ: 1 o 2 oraciones, con el nombre exacto y solo los datos aprobados."""
    como = ("Es un proyecto de la propia emisora, preséntalo como algo de Kultura." if c.get("casa") else
            "Preséntalo claramente como PATROCINADOR de Kultura (ej: 'nuestro patrocinador', "
            "'gracias a ... que apoya a Kultura'), para que se note que es publicidad.")
    prompt = (
        "Eres el DJ de Kultura Radio, emisora tropical latina del Triangle (Carolina del Norte). Locutor "
        "dominicano, cálido, de TÚ (tienes, quieres, publica, escucha); NUNCA voseo argentino (vos, tenés, "
        "querés, publicá). A tus oyentes les dices 'kultureros'. Escribe UNA mención corta para decir "
        "al aire entre canciones (máximo 230 caracteres, 1 o 2 oraciones), natural, como recomendación de "
        "amigo. %s\n\nNombre EXACTO (dilo tal cual, una vez): %s\nDatos aprobados (usa SOLO esto, no inventes "
        "ofertas, precios, horarios ni nada más): %s\n\nSin teléfonos ni números largos. Las páginas web "
        "dilas como se pronuncian (ej: 'kultura radio punto com barra pulga'). Responde SOLO con el texto a "
        "decir, sin comillas." % (como, c["negocio"], c["datos"]))
    body = json.dumps({"model": "claude-haiku-4-5", "max_tokens": 300,
                       "messages": [{"role": "user", "content": prompt}]}).encode()
    req = urllib.request.Request("https://api.anthropic.com/v1/messages", data=body, headers={
        "x-api-key": env("ANTHROPIC_API_KEY"), "anthropic-version": "2023-06-01",
        "content-type": "application/json"})
    t = json.load(urllib.request.urlopen(req, timeout=60))["content"][0]["text"].strip().strip('"')
    n = norm(t)
    if norm(c["negocio"]) not in n:
        raise ValueError("no dijo el nombre: %s" % t[:120])
    if not c.get("casa") and not any(p in n for p in ("patrocin", "apoya", "aliad")):
        raise ValueError("no lo presentó como patrocinador: %s" % t[:120])
    if len(t) > 300:
        raise ValueError("demasiado larga (%d)" % len(t))
    if tiene_voseo(t):
        raise ValueError("escrita con voseo: %s" % t[:120])
    return t


def al_aire(texto):
    auth = "Basic " + base64.b64encode(("admin:" + env("ADMIN_PASS")).encode()).decode()
    req = urllib.request.Request(BASE + "/dj/say", data=json.dumps(
        {"text": texto, "kind": "dj-speak", "mode": "raw"}).encode(),
        headers={"Content-Type": "application/json", "Authorization": auth})
    return bool(json.load(urllib.request.urlopen(req, timeout=120)).get("ok"))


def emitir(c):
    ahora = time.time()
    intentos = leer(INTENTOS, {})
    intentos[c["id"]] = [x for x in intentos.get(c["id"], []) if ahora - x < 86400] + [ahora]
    json.dump(intentos, open(INTENTOS, "w"))
    try:
        texto = escribir(c)
        if not al_aire(texto):
            raise ValueError("/dj/say no aceptó")
    except Exception as e:
        log("NO salió %s: %s" % (c["id"], e))
        return False
    with open(EMISIONES, "a", encoding="utf-8") as f:
        f.write("%d\t%s\t%s\n" % (time.time(), c["id"], texto.replace("\t", " ").replace("\n", " ")))
    log("al aire %s: %s" % (c["id"], texto))
    return True


def reporte(cid, dias=30):
    camp = {c["id"]: c for c in leer(CAMPANAS, [])}
    if cid not in camp:
        print("No existe la campaña %s" % cid)
        return
    desde = time.time() - dias * 86400
    filas = []
    for l in open(EMISIONES, encoding="utf-8") if os.path.exists(EMISIONES) else []:
        p = l.rstrip("\n").split("\t")
        if len(p) == 3 and p[1] == cid and int(p[0]) >= desde:
            filas.append((int(p[0]), p[2]))
    print("Menciones del DJ: %s (%s) · últimos %d días: %d" % (camp[cid]["negocio"], cid, dias, len(filas)))
    for t, texto in filas:
        print("  %s  %s" % (datetime.fromtimestamp(t, ET).strftime("%d/%m %I:%M %p"), texto))


if __name__ == "__main__":
    os.makedirs(DIR, exist_ok=True)
    a = sys.argv[1:]
    if a[:1] == ["reporte"]:
        reporte(a[1], int(a[2]) if len(a) > 2 else 30)
    elif a[:1] == ["simular"]:
        c, razon = que_toca()
        print((c["id"] + ": " if c else "") + razon)
    elif a[:1] == ["probar"]:
        c = next((x for x in leer(CAMPANAS, []) if x["id"] == a[1]), None)
        print(emitir(c) if c else "No existe la campaña %s" % a[1])
    else:
        c, _ = que_toca()
        if c:
            emitir(c)
