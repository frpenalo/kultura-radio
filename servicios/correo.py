# -*- coding: utf-8 -*-
# Avisos por correo a Francisco cuando llega algo de un anunciante. Sale del buzon
# de la radio por el SMTP de Hostinger y en un hilo aparte: si falla, la solicitud ya
# quedo guardada y el cliente no se entera. Los logs no llevan datos del cliente.
# En secretos/correo.env: CORREO_USUARIO, CORREO_CLAVE, CORREO_AVISOS (las pone poner-correo.sh).
import re, smtplib, ssl, sys, threading, time
from email.message import EmailMessage

CONF = "/opt/subwave/secretos/correo.env"
SERVIDOR, PUERTO = "smtp.hostinger.com", 465
MAX_DIA = 60                 # freno por si alguien llena el formulario en masa
ESPERAS = (0, 30, 300)       # segundos antes de cada intento
_lock = threading.Lock()
_hoy = {"fecha": "", "n": 0}


def _conf():
    try:
        with open(CONF, encoding="utf-8") as f:
            return {k: v for k, _, v in (l.rstrip("\n").partition("=") for l in f)}
    except FileNotFoundError:
        return {}


def _enviar(c, asunto, cuerpo):
    m = EmailMessage()
    m["From"] = "Kultura Radio <%s>" % c["CORREO_USUARIO"]
    m["To"] = c["CORREO_AVISOS"]
    m["Subject"] = re.sub(r"[\x00-\x1f\x7f]+", " ", asunto)[:150]
    m.set_content(cuerpo)
    with smtplib.SMTP_SSL(SERVIDOR, PUERTO, timeout=20, context=ssl.create_default_context()) as s:
        s.login(c["CORREO_USUARIO"], c["CORREO_CLAVE"])
        s.send_message(m)


def _hilo(log, asunto, cuerpo):
    for espera in ESPERAS:
        time.sleep(espera)
        try:
            c = _conf()
            if not all(c.get(k) for k in ("CORREO_USUARIO", "CORREO_CLAVE", "CORREO_AVISOS")):
                log("correo: sin configurar, aviso no enviado")
                return
            _enviar(c, asunto, cuerpo)
            log("correo: aviso enviado")
            return
        except Exception as e:
            log("correo error: %s" % type(e).__name__)


def avisar(log, asunto, campos):
    """campos: lista de (nombre, valor); los vacios no salen."""
    with _lock:
        hoy = time.strftime("%Y-%m-%d")
        if _hoy["fecha"] != hoy:
            _hoy.update(fecha=hoy, n=0)
        _hoy["n"] += 1
        if _hoy["n"] > MAX_DIA:
            log("correo: tope diario, aviso no enviado")
            return
    cuerpo = "\n".join("%s: %s" % (k, v) for k, v in campos if v)
    cuerpo += "\n\nTodo queda guardado en https://kulturaradio.com/curador, pestaña Anunciantes.\n"
    threading.Thread(target=_hilo, args=(log, asunto, cuerpo), daemon=True).start()


if __name__ == "__main__" and sys.argv[1:] == ["prueba"]:
    _enviar(_conf(), "Prueba · avisos de anunciantes de Kultura",
            "Si lees esto, los avisos de anunciantes ya llegan a este correo.\n")
    print("Correo de prueba enviado.")
