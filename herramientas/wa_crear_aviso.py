# -*- coding: utf-8 -*-
# Plantilla del aviso de anunciantes a Francisco. La radio escribe primero, fuera de la
# ventana de 24 h, asi que Meta tiene que aprobarla (categoria UTILITY).
# Uso: wa_crear_aviso.py           -> la crea, la manda a aprobar y guarda el SID en .env
#      wa_crear_aviso.py --estado  -> dice si ya la aprobaron
import base64, json, sys, urllib.error, urllib.request

ENV = "/opt/subwave/.env"
CUERPO = ("\U0001F4FB Aviso de Kultura Radio: {{1}}.\n\nNegocio: {{2}}\nContacto: {{3}}\nDetalle: {{4}}\n\n"
          "Todo queda guardado en el Curador, pestaña Anunciantes.")
EJEMPLO = {"1": "un anunciante quiere que lo llames", "2": "Panadería La Esquina", "3": "919 555 0123", "4": "Plan Radio"}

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
if E.get("KR_WA_AVISO_SID"):
    raise SystemExit("ya existe; usa --estado")
sid = api("", {"friendly_name": "kultura_aviso_anunciante", "language": "es", "variables": EJEMPLO,
               "types": {"twilio/text": {"body": CUERPO}}})["sid"]
with open(ENV, "a") as f:
    f.write("KR_WA_AVISO_SID=%s\n" % sid)
r = api("/%s/ApprovalRequests/whatsapp" % sid, {"name": "kultura_aviso_anunciante", "category": "UTILITY"})
print("creada y enviada a aprobar:", r.get("status"))
