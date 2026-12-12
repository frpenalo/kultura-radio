# -*- coding: utf-8 -*-
# Plantilla del aviso de anunciantes a Francisco. La radio escribe primero, fuera de la
# ventana de 24 h, asi que Meta tiene que aprobarla, y como UTILITY: si la pasa a MARKETING
# no llega a numeros de EE.UU. (error 63049). Por eso el texto es solo un aviso de cuenta.
# Uso: wa_crear_aviso.py           -> la crea, la manda a aprobar y guarda el SID en .env
#      wa_crear_aviso.py --estado  -> dice si ya la aprobaron
import base64, json, sys, urllib.error, urllib.request

ENV = "/opt/subwave/.env"
NOMBRE = "kultura_registro_panel"
CUERPO = ("Se guardó un registro nuevo en tu panel de administrador de Kultura Radio.\n\n"
          "Evento: {{1}}\nNombre: {{2}}\nContacto: {{3}}\nNota: {{4}}\n\n"
          "Recibes este aviso porque administras esta cuenta.")
EJEMPLO = {"1": "solicitud de llamada recibida", "2": "Juan Pérez", "3": "919 555 0123", "4": "Llamar por la tarde"}

E = dict(l.strip().split("=", 1) for l in open(ENV) if l.strip() and not l.startswith("#") and "=" in l)
auth = "Basic " + base64.b64encode(("%s:%s" % (E["TWILIO_SID"], E["TWILIO_TOKEN"])).encode()).decode()


def api(ruta, cuerpo=None):
    req = urllib.request.Request("https://content.twilio.com/v1/Content" + ruta,
                                 data=json.dumps(cuerpo).encode() if cuerpo else None,
                                 headers={"Authorization": auth, "Content-Type": "application/json"})
    try:
        return json.load(urllib.request.urlopen(req, timeout=20))
    except urllib.error.HTTPError as e:
        raise SystemExit("ERROR %s: %s" % (e.code, e.read().decode()[:300]))


if "--estado" in sys.argv:
    w = api("/%s/ApprovalRequests" % E["KR_WA_AVISO_SID"]).get("whatsapp") or {}
    print("estado:", w.get("status"), "| categoria:", w.get("category"), "| motivo:", w.get("rejection_reason") or "-")
    sys.exit(0)
sid = api("", {"friendly_name": NOMBRE, "language": "es", "variables": EJEMPLO,
               "types": {"twilio/text": {"body": CUERPO}}})["sid"]
lineas = [l for l in open(ENV).read().splitlines() if not l.startswith("KR_WA_AVISO_SID=")]
open(ENV, "w").write("\n".join(lineas + ["KR_WA_AVISO_SID=%s" % sid]) + "\n")
r = api("/%s/ApprovalRequests/whatsapp" % sid, {"name": NOMBRE, "category": "UTILITY"})
print("creada y enviada a aprobar:", r.get("status"))
