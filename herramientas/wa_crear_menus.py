# -*- coding: utf-8 -*-
# Crea las dos plantillas de botones del asistente (Content API, quick-reply;
# dentro de la ventana de 24 h no requieren aprobacion de Meta) y guarda sus
# SID en .env: KR_WA_MENU_SID (menu principal) y KR_WA_VOZ_SID (saludo/historia).
# Uso: python3 wa_crear_menus.py            (crea y guarda)
#      python3 wa_crear_menus.py --probar   (solo valida textos, no crea nada)
import base64, json, sys, urllib.request

ENV = "/opt/subwave/.env"
AVISO = ("Al enviarnos un audio autorizas a Kultura Radio a reproducirlo, editarlo y "
         "difundirlo al aire. Si eres menor de edad, participa con un adulto.")
PLANTILLAS = [
    ("KR_WA_MENU_SID", "kultura_menu_asistente",
     "¡Hola! \U0001F44B Bienvenido a Kultura Radio, la que nos une.\n¿En qué te ayudamos? Toca una opción \U0001F447\n\n" + AVISO,
     [{"title": "\U0001F399️ Tu voz al aire", "id": "cat_voz"},
      {"title": "\U0001F4FB Anúnciate", "id": "cat_anuncio"},
      {"title": "\U0001F4AC Habla con nosotros", "id": "cat_habla"}]),
    ("KR_WA_VOZ_SID", "kultura_voz_saludo_historia",
     "¿Qué quieres mandar al aire? \U0001F447\nUn saludo con tu nombre y de dónde eres, o una tradición, "
     "frase o sabor de tu tierra para \"Lo que nos une\". Siempre en nota de voz \U0001F399️",
     [{"title": "\U0001F399️ Mandar un saludo", "id": "cat_saludo"},
      {"title": "❤️ Contar historia", "id": "cat_unir"}]),
]
for _, _, _, acciones in PLANTILLAS:
    for a in acciones:
        assert len(a["title"]) <= 20, (a["title"], len(a["title"]))
if "--probar" in sys.argv:
    print("textos OK")
    sys.exit(0)

E = dict(l.strip().split("=", 1) for l in open(ENV) if l.strip() and not l.startswith("#") and "=" in l)
auth = "Basic " + base64.b64encode(("%s:%s" % (E["TWILIO_SID"], E["TWILIO_TOKEN"])).encode()).decode()
nuevos = {}
for clave, nombre, cuerpo, acciones in PLANTILLAS:
    body = json.dumps({"friendly_name": nombre, "language": "es",
                       "types": {"twilio/quick-reply": {"body": cuerpo, "actions": acciones},
                                 "twilio/text": {"body": cuerpo}}}).encode()
    req = urllib.request.Request("https://content.twilio.com/v1/Content", data=body,
                                 headers={"Authorization": auth, "Content-Type": "application/json"})
    try:
        nuevos[clave] = json.load(urllib.request.urlopen(req, timeout=20))["sid"]
    except urllib.error.HTTPError as e:
        raise SystemExit("ERROR %s: %s" % (e.code, e.read().decode()[:300]))
    print("plantilla", nombre, "creada")
lineas = [l for l in open(ENV).read().splitlines() if l.split("=", 1)[0] not in nuevos]
lineas += ["%s=%s" % kv for kv in nuevos.items()]
open(ENV, "w").write("\n".join(lineas) + "\n")
print("guardadas en .env:", ", ".join(nuevos))
