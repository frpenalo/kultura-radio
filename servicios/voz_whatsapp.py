# -*- coding: utf-8 -*-
# TU VOZ EN KULTURA — canal de participacion comunitaria por WhatsApp (Twilio).
# Lo importa dedi_service.py, que le inyecta sus helpers (transcribe, log, env)
# via init(). El bot responde con TwiML (sin credenciales para contestar; las
# credenciales TWILIO_SID/TWILIO_TOKEN solo hacen falta para DESCARGAR audios).
#
# Flujo: bienvenida con menu 1-4 -> categoria pegajosa por telefono (24h) ->
# audio: descargar -> mp3 -> transcribir -> juez LLM por categoria -> aprobado/
# rechazado (saludos aprobados quedan listos para el aire; historias y "lo que
# nos une" alimentan el pool de capsulas). Textos de sugerencias/contacto van
# a la bandeja. NADA espera aprobacion manual: el Curador (pestana Voces) es
# historial y pesca de joyas, no aduana.
import json, os, re, subprocess, time, urllib.request
from datetime import datetime
from zoneinfo import ZoneInfo
from xml.sax.saxutils import escape

DIR = "/opt/subwave/state/voz"
ESTADOS = DIR + "/estados.json"
INDICE = DIR + "/indice.jsonl"
BANDEJA = DIR + "/bandeja.jsonl"
CATS = {"1": "lo-que-nos-une", "2": "saludos", "3": "sugerencias", "4": "contacto"}
DUR_MIN, DUR_MAX = 2.0, 90.0

_h = {}  # helpers inyectados: transcribe(fp), log(msg), E (env dict)
import threading
PROCESO_AUDIO = threading.BoundedSemaphore(2)   # audios procesandose a la vez (global)

def init(transcribe, log, E, despachar_aire=True):
    _h.update(transcribe=transcribe, log=log, E=E)
    for c in CATS.values():
        for sub in ("aprobados", "rechazados"):
            os.makedirs(os.path.join(DIR, c, sub), exist_ok=True)
    if despachar_aire and not _h.get("hilo_aire"):
        _h["hilo_aire"] = threading.Thread(target=_hilo_aire, daemon=True)
        _h["hilo_aire"].start()

BIENVENIDA = (
    "¡Hola! \U0001F44B Bienvenido a Kultura Radio, la que nos une.\n"
    "Queremos escucharte. ¿Cómo deseas participar?\n\n"
    "1. ❤️ Lo que nos une\n"
    "2. \U0001F399️ Saludos e historias\n"
    "3. \U0001F4A1 Sugerencias\n"
    "4. \U0001F4AC Contacto general\n\n"
    "Responde con el número de tu opción.\n\n"
    "Al enviarnos un audio autorizas a Kultura Radio a reproducirlo, editarlo y "
    "difundirlo al aire. Si eres menor de edad, participa con un adulto.")

# Botones de la bienvenida (plantilla quick-reply KR_WA_MENU_SID): el toque
# llega con ButtonPayload = id. "Ideas y contacto" junta sugerencias y
# contacto, que por dentro ya iban igual (bandeja, sin juez ni aire).
# Menu principal (7-nov): cat_voz / cat_anuncio / cat_habla. "Tu voz al aire"
# abre KR_WA_VOZ_SID con cat_saludo / cat_unir. cat_ideas queda por los
# mensajes viejos que la gente todavia tenga en el chat.
BOTONES = {"cat_unir": "lo-que-nos-une", "cat_saludo": "saludos", "cat_ideas": "habla",
           "cat_voz": "voz", "cat_anuncio": "anuncio", "cat_habla": "habla",
           "cat_negocio": "anuncio", "cat_pulga": "pulga"}
# Categoria guardada -> modo del asistente cuando la persona escribe texto.
MODO_ASISTENTE = {"voz": "voz", "saludos": "voz", "lo-que-nos-une": "voz", "anuncio": "anuncio",
                  "habla": "habla", "sugerencias": "habla", "contacto": "habla"}
PALABRAS_MENU = ("menu", "menú", "inicio", "opciones", "hola", "buenas", "buenos dias", "buenos días",
                 "buenas tardes", "buenas noches", "hi", "hello")

def _enviar_botones(desde, a, clave="KR_WA_MENU_SID"):
    """Manda una plantilla de botones por REST. False si no se pudo (el
    llamador cae al menu de texto)."""
    import base64, urllib.parse
    E = _h["E"]
    csid = E.get(clave, "")
    if not (csid and E.get("TWILIO_ACCOUNT") and desde and a):
        return False
    auth = base64.b64encode(("%s:%s" % (E["TWILIO_SID"], E["TWILIO_TOKEN"])).encode()).decode()
    data = urllib.parse.urlencode({"From": desde, "To": a, "ContentSid": csid}).encode()
    req = urllib.request.Request(
        "https://api.twilio.com/2010-04-01/Accounts/%s/Messages.json" % E["TWILIO_ACCOUNT"],
        data=data, headers={"Authorization": "Basic " + auth})
    try:
        urllib.request.urlopen(req, timeout=15).read()
        return True
    except Exception as e:
        _h["log"]("voz botones error: %r" % e)
        return False

RESPUESTA_CAT = {
    "lo-que-nos-une": ("❤️ ¡Eso! Mandanos un AUDIO de 10 a 15 segundos "
        "respondiendo la pregunta de la semana o contando esa tradición, frase o "
        "sabor que te conecta con tu tierra."),
    "saludos": ("\U0001F399️ ¡Dale! Mandanos tu AUDIO con tu saludo o tu "
        "historia (10 a 30 segundos). Dinos tu nombre y de qué país eres."),
    "sugerencias": ("\U0001F4A1 Te leemos: escribe tu idea, sugerencia o lo que "
        "necesites de Kultura Radio (o mándalo en audio) y te respondemos pronto."),
    "contacto": ("\U0001F4AC Cuéntanos en qué te podemos ayudar y te "
        "respondemos pronto."),
    "voz": ("\U0001F399️ ¿Qué quieres mandar? Escribe SALUDO para mandar un saludo al aire, "
            "o HISTORIA para contarnos algo de lo que nos une."),
    "anuncio": ("\U0001F4FB ¡Qué bueno que quieras anunciarte en Kultura! Pregúntame lo que "
                "quieras: precios, cómo funciona, cuándo sale al aire tu anuncio."),
    "pulga": "Escribe PULGA para publicar gratis en La Pulga de Kultura.",
    "habla": ("\U0001F4AC ¡Aquí estamos! Pregúntanos lo que quieras de la radio, cuéntanos tu idea, "
              "o si eres artista y quieres sonar en Kultura, dinos y te explicamos."),
}

JUEZ = """Eres el filtro de contenido de Kultura Radio, una emisora familiar latina. \
Un oyente mando por WhatsApp un audio de la categoria "%s" que podria sonar AL AIRE. \
Transcripcion:

\"%s\"

RECHAZA si contiene: groserias o vulgaridad (en cualquier idioma o disimulada), \
contenido sexual, violencia o amenazas, burlas o insultos a alguien, politica, odio \
o discriminacion, publicidad o promocion de negocios o redes, numeros de telefono o \
direcciones, o si no parece un aporte coherente (puede ser ruido mal transcrito).

APRUEBA si es un saludo, historia, anecdota, tradicion, frase tipica o respuesta \
cultural normal y de buena fe, aunque mencione nombres de pila o paises.

Responde SOLO este JSON, nada mas: {"ok": true o false, "motivo": "breve"}"""

def _estados():
    try:
        return json.load(open(ESTADOS))
    except Exception:
        return {}

def _guardar_estado(d):
    os.makedirs(DIR, exist_ok=True)
    json.dump(d, open(ESTADOS, "w"))

def _twiml_vacio():
    return b'<?xml version="1.0" encoding="UTF-8"?><Response></Response>'

def _twiml(texto):
    return ('<?xml version="1.0" encoding="UTF-8"?><Response><Message>'
            + escape(texto) + "</Message></Response>").encode("utf-8")

def _anon(tel):
    t = re.sub(r"\D", "", tel or "")
    return "..." + t[-4:] if len(t) >= 4 else "?"

def _indice(fila):
    with open(INDICE, "a", encoding="utf-8") as f:
        f.write(json.dumps(fila, ensure_ascii=False) + "\n")

def _juzgar(cat, texto):
    import urllib.request as _ur
    if len(re.findall(r"\w+", texto)) < 2:
        return False, "transcripcion vacia o inentendible"
    try:
        body = json.dumps({"model": "claude-haiku-5-5", "max_tokens": 1000,
            "messages": [{"role": "user", "content": JUEZ % (cat, texto[:3000])}]}).encode()
        req = _ur.Request("https://api.anthropic.com/v1/messages", data=body,
            headers={"x-api-key": _h["E"].get("ANTHROPIC_API_KEY", ""),
                     "anthropic-version": "2023-06-01", "Content-Type": "application/json"})
        resp = json.load(_ur.urlopen(req, timeout=30))
        raw = "".join(b.get("text", "") for b in resp.get("content", []) if isinstance(b, dict))
        m = re.search(r"\{.*\}", raw, re.S)
        if not m:
            return False, "sin veredicto"
        v = json.loads(m.group(0))
        return bool(v.get("ok")), str(v.get("motivo", ""))[:120]
    except Exception as e:
        _h["log"]("voz juez error: %r" % e)
        return False, "no se pudo verificar"

def _es_twilio(url):
    from urllib.parse import urlparse
    u = urlparse(url or "")
    h = (u.hostname or "").lower()
    return u.scheme == "https" and (h == "twilio.com" or h.endswith(".twilio.com"))

def _descargar_audio(url):
    # La URL llega en el POST del webhook, que cualquiera puede falsificar: solo
    # se descarga de Twilio, y la llave va como header "unredirected" para que
    # no viaje al servidor de almacenamiento al que Twilio redirige el audio.
    import base64
    if not _es_twilio(url):
        raise ValueError("media fuera de Twilio rechazada")
    sid = _h["E"].get("TWILIO_SID", "")
    tok = _h["E"].get("TWILIO_TOKEN", "")
    req = urllib.request.Request(url)
    if sid and tok:
        req.add_unredirected_header("Authorization",
                       "Basic " + base64.b64encode(("%s:%s" % (sid, tok)).encode()).decode())
    return urllib.request.urlopen(req, timeout=30).read()

# Audio de oyentes: solo contenedores de audio y solo el archivo local.
ENTRADA_AUDIO = ["-protocol_whitelist", "file",
                 "-format_whitelist", "mov,mp3,aac,wav,caf,ogg,matroska,webm,amr,flac"]

def _nota_a_texto(crudo_bytes):
    tmp = "/tmp/voz-nota-%d" % int(time.time() * 1000)
    open(tmp, "wb").write(crudo_bytes)
    try:
        r = subprocess.run(["ffmpeg", "-y"] + ENTRADA_AUDIO + ["-i", tmp, "-c:a", "libmp3lame",
                            "-b:a", "64k", "-t", "120", tmp + ".mp3"], capture_output=True, timeout=120)
        if r.returncode != 0:
            return ""
        if not PROCESO_AUDIO.acquire(timeout=60):
            return ""
        try:
            return _h["transcribe"](tmp + ".mp3") or ""
        finally:
            PROCESO_AUDIO.release()
    finally:
        for f in (tmp, tmp + ".mp3"):
            if os.path.exists(f):
                os.remove(f)

def procesar_audio(cat, tel, crudo_bytes, origen="whatsapp"):
    """Pipeline completo: bytes de audio -> mp3 -> transcripcion -> veredicto.
    Devuelve (ok, respuesta_al_oyente)."""
    ts = time.strftime("%Y%m%d-%H%M%S")
    base = "%s_%s" % (ts, _anon(tel).strip("."))
    tmp = "/tmp/voz-%s" % base
    open(tmp, "wb").write(crudo_bytes)
    mp3tmp = tmp + ".mp3"
    try:
        r = subprocess.run(["ffmpeg", "-y"] + ENTRADA_AUDIO + ["-i", tmp, "-af",
                            "loudnorm=I=-15:TP=-1.5:LRA=7", "-c:a", "libmp3lame",
                            "-b:a", "96k", "-t", str(DUR_MAX + 1), mp3tmp],
                           capture_output=True, timeout=120)
    except subprocess.TimeoutExpired:
        r = None
    os.remove(tmp)
    if r is None or r.returncode != 0:
        if os.path.exists(mp3tmp):
            os.remove(mp3tmp)
        return False, "No pude leer ese audio \U0001F648 ¿Lo intentas de nuevo?"
    dur = float(subprocess.run(["ffprobe", "-v", "quiet", "-show_entries",
                                "format=duration", "-of", "csv=p=0", mp3tmp],
                               capture_output=True, text=True, timeout=30).stdout.strip() or 0)
    if not (DUR_MIN <= dur <= DUR_MAX):
        os.remove(mp3tmp)
        return False, ("Tu audio dura %.0f segundos; buscamos entre %d y %d. "
                       "¿Lo regrabas? \U0001F399️" % (dur, DUR_MIN, DUR_MAX))
    if not PROCESO_AUDIO.acquire(timeout=60):
        os.remove(mp3tmp)
        return False, "Estamos recibiendo muchos audios \U0001F605 Intenta de nuevo en un ratito."
    try:
        texto = _h["transcribe"](mp3tmp)
        juicio = None if cat in ("sugerencias", "contacto") else _juzgar(cat, texto)
    finally:
        PROCESO_AUDIO.release()
    if cat in ("sugerencias", "contacto"):
        destino = os.path.join(DIR, cat, "aprobados", base + ".mp3")
        os.rename(mp3tmp, destino)
        _indice({"ts": ts, "tel": _anon(tel), "cat": cat, "archivo": destino,
                 "transcript": texto, "veredicto": "bandeja", "dur": round(dur, 1)})
        with open(BANDEJA, "a", encoding="utf-8") as f:
            f.write(json.dumps({"ts": ts, "tel": _anon(tel), "cat": cat,
                                "texto": texto, "audio": destino}, ensure_ascii=False) + "\n")
        return True, "¡Recibido! Gracias por escribirnos \U0001F64F"
    ok, motivo = juicio
    sub = "aprobados" if ok else "rechazados"
    destino = os.path.join(DIR, cat, sub, base + ".mp3")
    os.rename(mp3tmp, destino)
    _indice({"ts": ts, "tel": _anon(tel), "cat": cat, "archivo": destino,
             "transcript": texto, "veredicto": sub, "motivo": motivo,
             "dur": round(dur, 1)})
    _h["log"]("voz %s [%s] %.1fs" % (sub, cat, dur))
    if ok:
        if cat == "saludos":
            encolar_aire(destino, tel)
        return True, ("¡Buenísimo! ❤️ Tu voz ya es parte de Kultura. "
                      "Mantente pendiente del aire \U0001F4FB")
    return False, ("Gracias por participar \U0001F64F Ese audio no lo podemos usar al "
                   "aire, pero puedes intentar con otro (recuerda: radio familiar).")

# ---------------------------------------------------------------------------
# SALUDOS AL AIRE: los aprobados de "Tu saludo" (WhatsApp) y del buzon entran
# a una fila. Sale maximo uno cada 15 min, de 7 am a 11 pm hora del Este, por
# el canal de voz de las dedicatorias (say.txt), nunca encima de otra voz. Uno
# que espere mas de 6 h se descarta (perdio el momento); la noche no cuenta como
# espera, asi que los que llegan tarde salen desde las 7 am. Al oyente de WhatsApp
# se le avisa 3 min antes (dentro de la ventana de 24 h que permite WhatsApp).
# La fila se guarda en disco para sobrevivir reinicios.
# ---------------------------------------------------------------------------
COLA_AIRE = DIR + "/cola-aire.json"
AIRE_CADA_S = 15 * 60
AIRE_HORAS = (7, 23)
AIRE_MAX_ESPERA_S = 6 * 3600
AIRE_AVISO_S = 3 * 60
_ET = ZoneInfo("America/New_York")
SAY = "/opt/subwave/state/say.txt"
_cola_lock = threading.Lock()

def _cola_leer():
    try:
        return json.load(open(COLA_AIRE, encoding="utf-8"))
    except Exception:
        return {"pendientes": [], "ultimo": 0}

def _cola_guardar(c):
    tmp = COLA_AIRE + ".tmp"
    json.dump(c, open(tmp, "w", encoding="utf-8"))
    os.replace(tmp, COLA_AIRE)

def encolar_aire(archivo, tel):
    with _cola_lock:
        c = _cola_leer()
        c["pendientes"].append({"archivo": archivo, "tel": tel, "ts": time.time()})
        _cola_guardar(c)
    _h["log"]("saludo a la fila del aire (%d en fila)" % len(c["pendientes"]))

def _abierto(t):
    return AIRE_HORAS[0] <= datetime.fromtimestamp(t, _ET).hour < AIRE_HORAS[1]

def _espera(desde, hasta):
    """Segundos de espera sin contar las horas en que no salen saludos."""
    total, t = 0, desde
    while t < hasta:
        sig = min(hasta, (t // 3600 + 1) * 3600)
        if _abierto(t):
            total += sig - t
        t = sig
    return total

def _avisar_turno(tel):
    import base64, urllib.parse
    E = _h["E"]
    if not E.get("TWILIO_ACCOUNT"):
        return
    auth = base64.b64encode(("%s:%s" % (E["TWILIO_SID"], E["TWILIO_TOKEN"])).encode()).decode()
    data = urllib.parse.urlencode({
        "From": "whatsapp:+19193430798", "To": tel,
        "Body": "¡Tu saludo sale al aire en unos 3 minutos! \U0001F4FB Abre Kultura Radio y escúchate: https://kulturaradio.com",
    }).encode()
    try:
        urllib.request.urlopen(urllib.request.Request(
            "https://api.twilio.com/2010-04-01/Accounts/%s/Messages.json" % E["TWILIO_ACCOUNT"],
            data=data, headers={"Authorization": "Basic " + auth}), timeout=15).read()
    except Exception as e:
        _h["log"]("aviso de saludo fallo: %r" % e)

def turno_aire(ahora=None):
    """Una vuelta del despachador. Devuelve lo que hizo (para pruebas)."""
    ahora = ahora or time.time()
    with _cola_lock:
        c = _cola_leer()
        vigentes = [p for p in c["pendientes"]
                    if os.path.exists(p["archivo"])
                    and _espera(p["ts"], p.get("avisado") or ahora) < AIRE_MAX_ESPERA_S
                    and ahora - p.get("avisado", ahora) < AIRE_CADA_S]
        if len(vigentes) != len(c["pendientes"]):
            c["pendientes"] = vigentes
            _cola_guardar(c)
        if not vigentes:
            return "fila vacia"
        p = vigentes[0]
        avisar = p["tel"].startswith("whatsapp:") and not p.get("avisado")
        if p.get("avisado"):
            if ahora - p["avisado"] < AIRE_AVISO_S:
                return "avisado"
        else:
            sale = ahora + (AIRE_AVISO_S if avisar else 0)
            if not (_abierto(ahora) and _abierto(sale)):
                return "fuera de horario"
            if sale - c.get("ultimo", 0) < AIRE_CADA_S:
                return "muy pronto"
        if os.path.exists(SAY):
            return "voz ocupada"
        if avisar:
            p["avisado"] = ahora
        else:
            open(SAY, "w").write(p["archivo"].replace("/opt/subwave/state", "/var/sub-wave"))
            vigentes.pop(0)
            c["ultimo"] = ahora
        c["pendientes"] = vigentes
        _cola_guardar(c)
    if avisar:
        _avisar_turno(p["tel"])
        _h["log"]("saludo avisado, sale en 3 min")
        return "aviso"
    _h["log"]("saludo al aire (%d quedan en fila)" % len(vigentes))
    return "al aire"

def _hilo_aire():
    while True:
        try:
            turno_aire()
        except Exception as e:
            _h["log"]("despachador de saludos: %r" % e)
        time.sleep(30)

_por_numero = {}   # telefono -> [timestamps]; tope anti-spam del webhook
SIDS_VISTOS = os.path.join(DIR, "sids-vistos.json")
_sids_lock = threading.Lock()

def _sid_visto(sid):
    # Twilio reintenta el webhook si tardamos o fallamos: el mismo mensaje o la
    # misma grabacion no se procesa (ni sale al aire) dos veces.
    if not sid:
        return False
    with _sids_lock:
        try:
            vistos = json.load(open(SIDS_VISTOS))
        except Exception:
            vistos = []
        if sid in vistos:
            return True
        vistos.append(sid)
        tmp = SIDS_VISTOS + ".tmp"
        json.dump(vistos[-2000:], open(tmp, "w"))
        os.replace(tmp, SIDS_VISTOS)
        return False

def entrante(form):
    """Maneja un POST del webhook de Twilio. Devuelve bytes TwiML."""
    tel = form.get("From", [""])[0]
    if _sid_visto(form.get("MessageSid", [""])[0]):
        return _twiml_vacio()
    ahora_rl = time.time()
    lst = [t for t in _por_numero.get(tel, []) if ahora_rl - t < 3600]
    if len(lst) >= 30:
        _por_numero[tel] = lst
        return _twiml_vacio()
    lst.append(ahora_rl)
    _por_numero[tel] = lst
    if len(_por_numero) > 5000:
        _por_numero.clear()
    body = (form.get("Body", [""])[0] or "").strip().lower()
    nmedia = int(form.get("NumMedia", ["0"])[0] or 0)
    estados = _estados()
    ahora = time.time()
    est = estados.get(tel) or {}
    if est and ahora - est.get("ts", 0) > 24 * 3600:
        est = {}
    cat = est.get("cat")

    def bienvenida():
        if _enviar_botones(form.get("To", [""])[0], tel):
            return _twiml_vacio()
        return _twiml(BIENVENIDA)

    payload = (form.get("ButtonPayload", [""])[0] or "").strip()
    if payload in BOTONES:
        cat = BOTONES[payload]
        estados[tel] = {"cat": cat, "ts": ahora}
        _guardar_estado(estados)
        if cat == "voz" and _enviar_botones(form.get("To", [""])[0], tel, "KR_WA_VOZ_SID"):
            return _twiml_vacio()
        if payload == "cat_anuncio" and _enviar_botones(form.get("To", [""])[0], tel, "KR_WA_ANUNCIO_SID"):
            return _twiml_vacio()
        if cat == "pulga" and _h.get("pulga"):
            return _twiml(_h["pulga"].INSTRUCCIONES)
        return _twiml(RESPUESTA_CAT[cat])
    asis = _h.get("asistente")

    pulga = _h.get("pulga")
    if nmedia > 0 and cat == "pulga" and pulga:
        ctype = form.get("MediaContentType0", [""])[0]
        if not ctype.startswith("image"):
            return _twiml("Para La Pulga mándame una FOTO de lo que vendes y escríbeme qué es, el precio y tu zona \U0001F4F8")
        try:
            crudo = _descargar_audio(form.get("MediaUrl0", [""])[0])
        except Exception as e:
            _h["log"]("pulga descarga error: %r" % e)
            return _twiml("Se nos enredó el cable \U0001F648 Mándame la foto otra vez.")
        return _twiml(pulga.foto(tel, crudo, form.get("Body", [""])[0]))
    if nmedia > 0:
        ctype = form.get("MediaContentType0", [""])[0]
        if not ctype.startswith("audio"):
            return _twiml("Por ahora solo recibimos audios y mensajes de texto \U0001F399️")
        if not cat:
            return bienvenida()
        try:
            crudo = _descargar_audio(form.get("MediaUrl0", [""])[0])
        except Exception as e:
            _h["log"]("voz descarga error: %r" % e)
            return _twiml("Se nos enredó el cable \U0001F648 Intenta de nuevo en un rato.")
        if asis and cat in ("anuncio", "habla", "sugerencias", "contacto"):
            if cat in ("habla", "sugerencias", "contacto") and asis.conversacion(tel).get("artista"):
                return _twiml(asis.guardar_cancion(tel, crudo, ctype))
            texto = _nota_a_texto(crudo)
            if not texto.strip():
                return _twiml("No te entendí bien el audio \U0001F648 ¿Me lo escribes?")
            return _twiml(asis.responder(tel, MODO_ASISTENTE[cat], texto))
        _ok, resp = procesar_audio("saludos" if cat == "voz" else cat, tel, crudo)
        return _twiml(resp)

    if body in PALABRAS_MENU:
        return bienvenida()
    if pulga and body in ("pulga", "la pulga"):
        estados[tel] = {"cat": "pulga", "ts": ahora}
        _guardar_estado(estados)
        return _twiml(pulga.INSTRUCCIONES)
    if pulga and cat == "pulga" and body:
        estados[tel] = {"cat": "pulga", "ts": ahora}
        _guardar_estado(estados)
        return _twiml(pulga.mensaje(tel, form.get("Body", [""])[0]))
    if cat == "voz" and body in ("saludo", "1"):
        cat = "saludos"
    elif cat == "voz" and body in ("historia", "2"):
        cat = "lo-que-nos-une"
    if cat in ("saludos", "lo-que-nos-une") and est.get("cat") == "voz":
        estados[tel] = {"cat": cat, "ts": ahora}
        _guardar_estado(estados)
        return _twiml(RESPUESTA_CAT[cat])
    if asis and body and (cat in MODO_ASISTENTE or (not cat and body not in CATS)):
        return _twiml(asis.responder(tel, MODO_ASISTENTE.get(cat, "auto"), form.get("Body", [""])[0].strip()))

    if body in CATS:
        cat = CATS[body]
        estados[tel] = {"cat": cat, "ts": ahora}
        _guardar_estado(estados)
        return _twiml(RESPUESTA_CAT[cat])

    if cat in ("sugerencias", "contacto") and body and body not in ("menu", "menú", "hola"):
        with open(BANDEJA, "a", encoding="utf-8") as f:
            f.write(json.dumps({"ts": time.strftime("%Y%m%d-%H%M%S"), "tel": _anon(tel),
                                "cat": cat, "texto": form.get("Body", [""])[0]},
                               ensure_ascii=False) + "\n")
        return _twiml("¡Recibido! Gracias por escribirnos \U0001F64F")

    return bienvenida()

# ---------------------------------------------------------------------------
# LLAMADAS: mismo numero que WhatsApp. Mientras no exista el programa
# interactivo, la llamada cae en un buzon: saludo de ash -> tono -> graba hasta
# 60s -> la grabacion pasa por el MISMO pipeline (transcribe + juez) como
# categoria "saludos". El oyente no recibe respuesta (no hay SMS registrado);
# el veredicto queda en la pestana Voces.
# ---------------------------------------------------------------------------
SALUDO_LLAMADA = "https://kulturaradio.com/voz/saludo-llamada.mp3"
BASE_API = "https://kulturaradio.com/api"

def _twiml_voz(cuerpo):
    return ('<?xml version="1.0" encoding="UTF-8"?><Response>' + cuerpo
            + "</Response>").encode("utf-8")

_llamadas = {}   # CallSid -> From (el callback de grabacion no trae el From)
_llamadas_por_numero = {}   # telefono -> [timestamps]
LLAMADAS_POR_HORA = 6

def llamada_entrante(form):
    sid = form.get("CallSid", [""])[0]
    tel = form.get("From", [""])[0]
    ahora = time.time()
    lst = [t for t in _llamadas_por_numero.get(tel, []) if ahora - t < 3600]
    if len(lst) >= LLAMADAS_POR_HORA:
        return _twiml_voz('<Say language="es-MX" voice="Polly.Mia">Gracias por llamar a Kultura. '
                          'Ya recibimos tus mensajes, intenta otra vez mas tarde.</Say><Hangup/>')
    _llamadas_por_numero[tel] = lst + [ahora]
    if len(_llamadas_por_numero) > 5000:
        _llamadas_por_numero.clear()
    if sid:
        _llamadas[sid] = form.get("From", [""])[0]
        if len(_llamadas) > 500:
            _llamadas.clear()
    return _twiml_voz(
        "<Play>%s</Play>" % SALUDO_LLAMADA
        + '<Record maxLength="60" playBeep="true" timeout="5" trim="trim-silence"'
        + ' action="%s/voz-llamada-fin"' % BASE_API
        + ' recordingStatusCallback="%s/voz-llamada-grabacion"' % BASE_API
        + ' recordingStatusCallbackEvent="completed"/>')

def llamada_fin(form):
    return _twiml_voz(
        '<Say language="es-MX" voice="Polly.Mia">¡Gracias! Tu voz ya es parte de Kultura.</Say>'
        "<Hangup/>")

def llamada_grabacion(form):
    """Callback de Twilio con la grabacion lista: se procesa en el pipeline."""
    if (form.get("RecordingStatus", [""])[0] or "") != "completed":
        return
    url = form.get("RecordingUrl", [""])[0]
    if not url or _sid_visto(form.get("RecordingSid", [""])[0]):
        return
    if not url.endswith(".mp3"):
        url += ".mp3"
    sid = form.get("CallSid", [""])[0]
    tel = _llamadas.pop(sid, "") or sid or "llamada"
    try:
        crudo = _descargar_audio(url)
        ok, _resp = procesar_audio("saludos", "llamada:" + tel, crudo, origen="llamada")
        _h["log"]("voz llamada procesada: ok=%s" % ok)
    except Exception as e:
        _h["log"]("voz llamada error: %r" % e)
        # Se guarda para reintentar (p.ej. faltaban credenciales).
        with open(os.path.join(DIR, "pendientes.jsonl"), "a", encoding="utf-8") as f:
            f.write(json.dumps({"url": url, "tel": tel}) + chr(10))

def listar(cat=None, estado=None, limite=100):
    filas = []
    try:
        for l in open(INDICE, encoding="utf-8"):
            try:
                d = json.loads(l)
            except Exception:
                continue
            if cat and d.get("cat") != cat:
                continue
            if estado and d.get("veredicto") != estado:
                continue
            filas.append(d)
    except FileNotFoundError:
        pass
    return filas[-limite:][::-1]

def borrar(archivo):
    rp = os.path.realpath(archivo or "")
    if not rp.startswith(DIR + os.sep) or not os.path.isfile(rp):
        return False
    os.remove(rp)
    return True
