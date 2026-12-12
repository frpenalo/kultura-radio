# -*- coding: utf-8 -*-
# Crea la plantilla de botones que abre "Anunciate": negocio (pagado) o La Pulga
# (gratis). Quick-reply dentro de la ventana de 24 h: no requiere aprobacion.
# Guarda el SID en .env como KR_WA_ANUNCIO_SID.
# Uso: python3 wa_crear_anuncio.py [--probar]
import base64, json, sys, urllib.request

ENV = "/opt/subwave/.env"
CUERPO = ("\U0001F4FB ¿Qué quieres anunciar?\n\n"
          "\U0001F4BC *Tu negocio* en la radio, desde $49 al mes.\n"
          "\U0001F6CD️ *La Pulga*: vende GRATIS algo tuyo o hecho en casa (para vecinos, no negocios).")
ACCIONES = [{"title": "\U0001F4BC Para mi negocio", "id": "cat_negocio"},
            {"title": "\U0001F6CD️ La Pulga gratis", "id": "cat_pulga"}]
for a in ACCIONES:
    assert len(a["title"]) <= 20, (a["title"], len(a["title"]))
if "--probar" in sys.argv:
    print("textos OK"); sys.exit(0)

E = dict(l.strip().split("=", 1) for l in open(ENV) if l.strip() and not l.startswith("#") and "=" in l)
auth = "Basic " + base64.b64encode(("%s:%s" % (E["TWILIO_SID"], E["TWILIO_TOKEN"])).encode()).decode()
body = json.dumps({"friendly_name": "kultura_anuncio_opciones", "language": "es",
                   "types": {"twilio/quick-reply": {"body": CUERPO, "actions": ACCIONES},
                             "twilio/text": {"body": CUERPO}}}).encode()
req = urllib.request.Request("https://content.twilio.com/v1/Content", data=body,
                             headers={"Authorization": auth, "Content-Type": "application/json"})
sid = json.load(urllib.request.urlopen(req, timeout=20))["sid"]
lineas = [l for l in open(ENV).read().splitlines() if not l.startswith("KR_WA_ANUNCIO_SID=")]
lineas.append("KR_WA_ANUNCIO_SID=%s" % sid)
open(ENV, "w").write("\n".join(lineas) + "\n")
print("plantilla creada y guardada en .env")
