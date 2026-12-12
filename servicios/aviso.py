# -*- coding: utf-8 -*-
# Avisos por WhatsApp a Francisco cuando llega algo de un anunciante. Salen del numero de
# la radio con la plantilla que crea wa_crear_aviso.py y en un hilo aparte: si falla, la
# solicitud ya quedo guardada y el cliente no se entera. Los logs no llevan sus datos.
# En .env: KR_WA_AVISO_SID (plantilla) y KR_WA_AVISOS (telefono que recibe, con +1).
import base64, json, re, sys, threading, time, urllib.parse, urllib.request

ENV = "/opt/subwave/.env"
DESDE = "whatsapp:+19193430798"
MAX_DIA = 60                 # freno por si alguien llena el formulario en masa
ESPERAS = (0, 30, 300)       # segundos antes de cada intento
REVISAR_S = 20               # Twilio acepta el mensaje y despues dice si llego
_lock = threading.Lock()
_hoy = {"fecha": "", "n": 0}


def _env():
    with open(ENV, encoding="utf-8") as f:
        return dict(l.strip().split("=", 1) for l in f if "=" in l and not l.startswith("#"))


def _api(E, ruta, datos=None):
    auth = base64.b64encode(("%s:%s" % (E["TWILIO_SID"], E["TWILIO_TOKEN"])).encode()).decode()
    req = urllib.request.Request("https://api.twilio.com/2010-04-01/Accounts/%s/%s" % (E["TWILIO_ACCOUNT"], ruta),
                                 data=urllib.parse.urlencode(datos).encode() if datos else None,
                                 headers={"Authorization": "Basic " + auth})
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.load(r)


def _var(v):
    """WhatsApp rechaza variables vacias, con saltos de linea o con muchos espacios."""
    return re.sub(r"\s+", " ", re.sub(r"[\x00-\x1f\x7f]", " ", str(v or ""))).strip()[:200] or "-"


def _hilo(log, variables):
    for espera in ESPERAS:
        time.sleep(espera)
        try:
            E = _env()
            if not (E.get("KR_WA_AVISO_SID") and E.get("KR_WA_AVISOS")):
                log("aviso: sin configurar, no enviado")
                return
            m = _api(E, "Messages.json", {"From": DESDE, "To": "whatsapp:" + E["KR_WA_AVISOS"],
                                          "ContentSid": E["KR_WA_AVISO_SID"], "ContentVariables": json.dumps(variables)})
            time.sleep(REVISAR_S)
            m = _api(E, "Messages/%s.json" % m["sid"])
            log("aviso: %s%s" % (m.get("status"), " (error %s)" % m["error_code"] if m.get("error_code") else ""))
            if m.get("status") not in ("failed", "undelivered"):
                return
        except Exception as e:
            log("aviso error: %s" % type(e).__name__)


def avisar(log, que, negocio, contacto, detalle):
    with _lock:
        hoy = time.strftime("%Y-%m-%d")
        if _hoy["fecha"] != hoy:
            _hoy.update(fecha=hoy, n=0)
        _hoy["n"] += 1
        if _hoy["n"] > MAX_DIA:
            log("aviso: tope diario, no enviado")
            return
    v = {str(i): _var(x) for i, x in enumerate((que, negocio, contacto, detalle), 1)}
    threading.Thread(target=_hilo, args=(log, v), daemon=True).start()


if __name__ == "__main__" and sys.argv[1:] == ["prueba"]:
    ESPERAS = (0,)
    _hilo(print, {"1": "esto es una prueba", "2": "Negocio de prueba", "3": "919 555 0123", "4": "No hay que hacer nada"})
