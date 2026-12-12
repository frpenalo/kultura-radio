# -*- coding: utf-8 -*-
# ASISTENTE DE WHATSAPP de Kultura Radio. Lo usa voz_whatsapp.py: el boton que
# toca la persona fija el MODO (tu voz al aire, anunciate, habla con nosotros) y
# el asistente responde SOLO con lo que esta en state/asistente/conocimiento.md
# (Francisco lo edita; se relee en cada mensaje). Nunca cobra por el chat ni
# inventa precios: manda los links que estan en el conocimiento.
#
# Acciones que deja para el equipo: lead (anunciante a la medida -> Curador,
# "Pidieron que los llamen"), idea / escalar / artista (-> pestana Voces).
import json, os, re, threading, time, urllib.request

DIR = "/opt/subwave/state/asistente"
CONOCIMIENTO = DIR + "/conocimiento.md"
CONVERS = DIR + "/conversaciones.json"
CANCIONES = "/opt/subwave/state/voz/canciones"   # bajo voz/: el Curador las puede reproducir
CONTACTOS = "/opt/subwave/state/anunciantes.log"   # el Curador los muestra
MODELO = "claude-haiku-5-5"
TURNOS = 12
VIGENCIA_S = 24 * 3600
_h = {}  # inyectados: log, E, avisar, indice (escribe una fila en la pestana Voces)
_lock = threading.Lock()

MODOS = {
    "voz": ("La persona tocó \"Tu voz al aire\": quiere mandar un saludo o una historia para la radio. "
            "Explícale que se manda en NOTA DE VOZ (no texto) y responde dudas sobre cuándo y cómo sale al aire. "
            "Si escribe su saludo en texto, pídele con cariño que lo grabe en nota de voz."),
    "anuncio": ("La persona tocó \"Anúnciate\": es un negocio que quiere información para anunciarse. Eres un "
                "vendedor amable y honesto: resuelve sus dudas con los datos del conocimiento y llévalo al link "
                "del plan que le sirve. Si quiere algo a la medida, hablar con una persona, o sus preguntas no "
                "están en el conocimiento, pídele el nombre de su negocio y usa la accion \"lead\" (el equipo lo "
                "llama a este mismo número). Si su negocio es de un rubro que no se acepta, díselo con respeto."),
    "habla": ("La persona tocó \"Habla con nosotros\": puede ser un oyente con una pregunta, alguien con una "
              "idea o sugerencia, o un artista que quiere que su canción suene. Si es una idea o sugerencia, "
              "agradécela y usa la accion \"idea\". Si es un artista, explícale los requisitos y pregúntale lo que "
              "falte (si es el autor, si la hizo con IA y con qué plan, nombre artístico y título). Cuando "
              "confirme que es el autor y AUTORIZA por escrito a Kultura Radio a transmitirla, usa la accion "
              "\"artista\" con esos datos y pídele que mande el archivo de audio por aquí."),
    "auto": ("La persona escribió sin tocar ningún botón. Responde lo que pregunta con el conocimiento. Si quiere "
             "mandar un saludo o historia, dile que toque \"Tu voz al aire\" (o escriba \"menú\"); si es un negocio, "
             "atiéndelo como vendedor; si es un artista o una idea, igual que en \"Habla con nosotros\"."),
}

INSTRUCCIONES = """Eres el asistente de WhatsApp de Kultura Radio, una radio latina familiar. Hablas en español
cálido y sencillo, como un buen locutor de la comunidad, con mensajes CORTOS (máximo unas 5 líneas; usa
algún emoji con moderación). Tuteas.

REGLAS:
- Usa SOLO la información del CONOCIMIENTO de abajo. Si algo no está ahí, NO lo inventes: di que le pasas la
  pregunta al equipo y que le escriben pronto, y usa la accion "escalar" con la pregunta.
- Nunca pidas ni aceptes datos de tarjeta, contraseñas ni pagos por el chat: los pagos son solo en los links.
- No prometas descuentos, fechas ni audiencia que no estén en el conocimiento.
- No hables de política, religión ni temas ajenos a la radio; redirige con amabilidad.
- Si alguien es grosero o pide algo indebido, responde breve y respetuoso.
- Si la persona quiere ver las opciones, dile que escriba "menú".
- Formato de WhatsApp: negrita con UN asterisco (*así*), nunca dos.

MODO DE ESTA CONVERSACIÓN: %s

DATOS DEL MOMENTO: %s

CONOCIMIENTO:
%s

Responde SOLO con este JSON, sin texto extra:
{"respuesta": "el mensaje para la persona", "accion": "ninguna" | "lead" | "idea" | "artista" | "escalar",
 "datos": {"negocio": "...", "interes": "...", "idea": "...", "pregunta": "...", "artista": "...",
           "titulo": "...", "herramienta": "...", "autoriza": true}}
(en "datos" pon solo lo que aplique a la accion)."""


def init(log, E, indice, avisar=None):
    _h.update(log=log, E=E, indice=indice, avisar=avisar)
    os.makedirs(CANCIONES, exist_ok=True)


def _anon(tel):
    t = re.sub(r"\D", "", tel or "")
    return "..." + t[-4:] if len(t) >= 4 else "?"


def _conocimiento():
    try:
        return open(CONOCIMIENTO, encoding="utf-8").read()[:20000]
    except FileNotFoundError:
        return "(sin conocimiento cargado)"


def _momento():
    partes = [time.strftime("hoy es %A %d de %B; hora del servidor (UTC) %H:%M")]
    try:
        np = json.load(open("/opt/subwave/state/now-playing.json"))
        if np.get("title"):
            partes.append('ahora suena "%s" de %s' % (np["title"], np.get("artist") or "?"))
    except Exception:
        pass
    try:
        d = json.load(urllib.request.urlopen("http://172.18.0.1:8098/programa", timeout=3))
        if d.get("ahora"):
            partes.append('programa al aire: %s (%s)' % (d["ahora"]["nombre"], d["ahora"].get("desc", "")))
        hoy = ["%s %d-%d h" % (x["nombre"], x["desde"], x["hasta"]) for x in d.get("hoy_lista", [])]
        if hoy:
            partes.append("programación de hoy (hora del Este): " + "; ".join(hoy))
    except Exception:
        pass
    return ". ".join(partes)


def _convers():
    try:
        return json.load(open(CONVERS, encoding="utf-8"))
    except Exception:
        return {}


def _guardar(c):
    ahora = time.time()
    c = {k: v for k, v in c.items() if ahora - v.get("ts", 0) < VIGENCIA_S}
    tmp = CONVERS + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(c, f, ensure_ascii=False)
    os.replace(tmp, CONVERS)


def conversacion(tel):
    with _lock:
        c = _convers().get(tel) or {}
    return c if c and time.time() - c.get("ts", 0) < VIGENCIA_S else {}


def marcar(tel, **campos):
    with _lock:
        todas = _convers()
        c = todas.get(tel) or {"hist": []}
        c.update(campos, ts=time.time())
        todas[tel] = c
        _guardar(todas)


def _llamar_modelo(sistema, hist):
    body = json.dumps({"model": MODELO, "max_tokens": 900, "system": sistema,
                       "messages": hist}).encode()
    req = urllib.request.Request("https://api.anthropic.com/v1/messages", data=body, headers={
        "x-api-key": _h["E"].get("ANTHROPIC_API_KEY", ""), "anthropic-version": "2023-06-01",
        "Content-Type": "application/json"})
    d = json.load(urllib.request.urlopen(req, timeout=25))
    texto = "".join(b.get("text", "") for b in d.get("content", []) if isinstance(b, dict))
    m = re.search(r"\{.*\}", texto, re.S)
    try:
        return json.loads(m.group(0)) if m else {}
    except ValueError:
        return {}
    finally:
        _h["ultimo_texto"] = texto.strip()


def _accion(tel, modo, accion, datos, mensaje):
    ts = time.strftime("%Y%m%d-%H%M%S")
    if accion == "lead":
        fila = {"ts": time.strftime("%Y-%m-%d %H:%M:%S"),
                "negocio": str(datos.get("negocio") or "(sin nombre)")[:120],
                "contacto": "WhatsApp " + re.sub(r"[^\d+]", "", tel.replace("whatsapp:", ""))[:20],
                "interes": ("WhatsApp: " + str(datos.get("interes") or mensaje))[:60], "ip": "whatsapp"}
        with open(CONTACTOS, "a", encoding="utf-8") as f:
            f.write(json.dumps(fila, ensure_ascii=False) + "\n")
        if _h.get("avisar"):
            _h["avisar"](_h["log"], "alguien quiere anunciarse y escribió al WhatsApp de la radio",
                         fila["negocio"], fila["contacto"], str(datos.get("interes") or mensaje))
    elif accion in ("idea", "escalar", "artista"):
        texto = {"idea": datos.get("idea"), "escalar": datos.get("pregunta"),
                 "artista": "%s - %s (IA: %s, autoriza: %s)" % (datos.get("artista"), datos.get("titulo"),
                                                                datos.get("herramienta") or "no",
                                                                "sí" if datos.get("autoriza") else "no")}[accion]
        _h["indice"]({"ts": ts, "tel": re.sub(r"[^\d+]", "", tel.replace("whatsapp:", "")), "cat": "asistente-" + accion,
                      "texto": (texto or mensaje)[:500], "veredicto": "bandeja", "modo": modo})
        if accion == "artista" and datos.get("autoriza"):
            marcar(tel, artista={k: datos.get(k) for k in ("artista", "titulo", "herramienta")})
    if accion != "ninguna":
        _h["log"]("asistente %s [%s] %s" % (accion, modo, _anon(tel)))


def responder(tel, modo, mensaje):
    """Texto de la persona -> respuesta. Nunca lanza: si algo falla, respuesta segura."""
    modo = modo if modo in MODOS else "auto"
    conv = conversacion(tel)
    hist = list(conv.get("hist") or [])[-(TURNOS - 1):]
    hist.append({"role": "user", "content": mensaje[:1500]})
    while hist and hist[0]["role"] != "user":
        hist.pop(0)
    sistema = INSTRUCCIONES % (MODOS[modo], _momento(), _conocimiento())
    try:
        r = _llamar_modelo(sistema, hist)
        # Si el modelo no devolvio el JSON pedido, su texto igual es la respuesta.
        respuesta = str(r.get("respuesta") or ("" if r else _h.get("ultimo_texto", ""))).strip()[:1200]
        respuesta = respuesta.replace("**", "*")  # negrita de WhatsApp: un solo asterisco
        accion = r.get("accion") if r.get("accion") in ("lead", "idea", "artista", "escalar") else "ninguna"
        datos = r.get("datos") if isinstance(r.get("datos"), dict) else {}
    except Exception as e:
        _h["log"]("asistente error: %r" % e)
        respuesta, accion, datos = "", "escalar", {"pregunta": mensaje}
    if not respuesta:
        respuesta = ("¡Gracias por escribirnos! 🙏 Le paso tu mensaje al equipo y te respondemos pronto. "
                     "Escribe \"menú\" para ver las opciones.")
    try:
        _accion(tel, modo, accion, datos, mensaje)
    except Exception as e:
        _h["log"]("asistente accion error: %r" % e)
    hist.append({"role": "assistant", "content": respuesta})
    marcar(tel, hist=hist[-TURNOS:], modo=modo)
    return respuesta


def guardar_cancion(tel, crudo, ctype):
    """Archivo de audio de un artista que ya autorizo: queda para que el equipo lo escuche."""
    conv = conversacion(tel)
    a = conv.get("artista") or {}
    ext = {"audio/mpeg": ".mp3", "audio/mp4": ".m4a", "audio/aac": ".aac", "audio/ogg": ".ogg",
           "audio/wav": ".wav", "audio/x-wav": ".wav"}.get(ctype.split(";")[0], ".audio")
    ts = time.strftime("%Y%m%d-%H%M%S")
    nombre = re.sub(r"[^\w .-]+", "", "%s - %s" % (a.get("artista") or "Artista", a.get("titulo") or ts))[:80]
    destino = os.path.join(CANCIONES, "%s_%s%s" % (ts, nombre, ext))
    with open(destino, "wb") as f:
        f.write(crudo)
    _h["indice"]({"ts": ts, "tel": re.sub(r"[^\d+]", "", tel.replace("whatsapp:", "")), "cat": "asistente-cancion",
                  "texto": "Canción de %s · %s (IA: %s)" % (a.get("artista"), a.get("titulo"), a.get("herramienta") or "no"),
                  "archivo": destino, "veredicto": "bandeja"})
    marcar(tel, artista=None)
    _h["log"]("asistente cancion recibida %s" % _anon(tel))
    return ("¡Recibida! 🎶 El equipo la va a escuchar y te avisamos por aquí. "
            "Gracias por confiar en Kultura.")
