# -*- coding: utf-8 -*-
# ANUNCIANTES: el paso antes de pagar (rubro permitido + datos de contacto), el
# pago que avisa Stripe y los datos de la cuna que el cliente llena despues de
# pagar. La cuna se produce a mano: todo queda en archivos y Francisco lo ve en
# la pestana Anunciantes del Curador, y cada paso le avisa por correo (correo.py).
# Los logs no llevan nombres ni telefonos.
import json, os, re, secrets, threading, time

DIR = "/opt/subwave/state/anunciantes"
INICIOS = DIR + "/inicios.jsonl"
PAGOS = DIR + "/pagos.jsonl"
CUNAS = DIR + "/cunas"
CONTACTOS = "/opt/subwave/state/anunciantes.log"   # formulario "Que me llamen"
MAX_CUNAS = 2000
_h = {}  # inyectados: log, E, avisar
_lock = threading.Lock()

PLANES = {"radio": "Radio $49", "paquete": "Kultura 360 $99"}

# Las claves son las del <select> de /anunciate; el servidor decide, no la pagina.
RUBROS_OK = {
    "abogados": "Abogados",
    "belleza": "Barberías, salón de belleza o uñas",
    "bienes_raices": "Bienes raíces",
    "servicios": "Construcción, limpieza u otros servicios",
    "envios": "Envíos de dinero o paquetería",
    "eventos": "Eventos, fiestas o música",
    "restaurante": "Restaurante, taquería o panadería",
    "salud": "Salud, dental o bienestar",
    "oficina": "Seguros o impuestos",
    "auto": "Taller, carros o transporte",
    "tienda": "Tienda o mercado",
    "otro": "Otro",
}
RUBROS_NO = {
    "alcohol": "Bar, cantina o licorería",
    "tabaco": "Tabaco, vape o smoke shop",
    "cannabis": "Cannabis o CBD",
    "armas": "Armas",
    "apuestas": "Apuestas, casino o lotería",
    "adultos": "Entretenimiento para adultos",
    "politica": "Campaña política",
}
OTRO_NO_RE = re.compile(r"\b(licor\w*|bar|bares|cantina\w*|discoteca\w*|vape\w*|vapor\w*|tabac\w*|cigarr\w*|"
                        r"smoke|hookah|cbd|cannabis|marihuana|dispensar\w*|armas?|pistola\w*|"
                        r"municion\w*|casino\w*|apuesta\w*|loteria\w*|bingo|adult\w*|sex\w*|"
                        r"strip\w*|politic\w*|campana\w*|candidat\w*)\b")
NO_CALIFICA = ("Lo sentimos: Kultura es una radio familiar y no podemos anunciar "
               "este tipo de negocio. No se te cobró nada.")
TONOS = ("alegre", "familiar", "elegante")
VOCES = ("hombre", "mujer")
SESION_RE = re.compile(r"^cs_(test|live)_[A-Za-z0-9]{10,200}$")


def init(log, E, avisar=None):
    _h.update(log=log, E=E, avisar=avisar)
    os.makedirs(CUNAS, exist_ok=True)


def _limpio(v, n):
    v = re.sub(r"[\x00-\x1f\x7f]", " ", str(v or ""))
    return re.sub(r"\s+", " ", v).strip()[:n]


def _avisa(asunto, campos):
    if _h.get("avisar"):
        try:
            _h["avisar"](_h["log"], asunto, campos)
        except Exception as e:
            _h["log"]("anuncios aviso error: %s" % type(e).__name__)


def _agrega(ruta, obj):
    with _lock:
        with open(ruta, "a", encoding="utf-8") as f:
            f.write(json.dumps(obj, ensure_ascii=False) + "\n")


def _lee(ruta, ultimos=500):
    try:
        with open(ruta, encoding="utf-8") as f:
            filas = f.readlines()[-ultimos:]
    except FileNotFoundError:
        return []
    salida = []
    for l in filas:
        try:
            salida.append(json.loads(l))
        except ValueError:
            pass
    return salida


def inicio(d):
    """Paso antes de pagar. Devuelve (codigo_http, respuesta)."""
    plan = d.get("plan")
    rubro = d.get("rubro")
    negocio = _limpio(d.get("negocio"), 120)
    contacto = _limpio(d.get("contacto"), 60)
    otro = _limpio(d.get("rubro_otro"), 80)
    sin_tilde = otro.lower().translate(str.maketrans("áéíóúüñ", "aeiouun"))
    if rubro in RUBROS_NO or (rubro == "otro" and OTRO_NO_RE.search(sin_tilde)):
        return 403, {"status": "no_califica", "message": NO_CALIFICA}
    if plan not in PLANES or rubro not in RUBROS_OK:
        return 400, {"status": "error", "message": "Escoge el plan y el tipo de negocio."}
    if len(negocio) < 2 or len(re.sub(r"\D", "", contacto)) < 7:
        return 400, {"status": "error", "message": "Falta el nombre del negocio o un WhatsApp válido."}
    if rubro == "otro" and len(otro) < 2:
        return 400, {"status": "error", "message": "Cuéntanos qué tipo de negocio es."}
    if d.get("acepta") is not True:
        return 400, {"status": "error", "message": "Confirma que tu negocio no es de los rubros que no aceptamos."}
    ref = "k" + secrets.token_hex(8)
    _agrega(INICIOS, {"ts": time.strftime("%Y-%m-%d %H:%M:%S"), "ref": ref, "plan": plan,
                      "negocio": negocio, "contacto": contacto, "rubro": rubro, "rubro_otro": otro})
    _h["log"]("anuncios: inicio %s plan %s" % (ref, plan))
    _avisa("Anunciante empezó un plan · " + negocio, [
        ("Negocio", negocio), ("WhatsApp", contacto), ("Plan", PLANES[plan]),
        ("Rubro", otro if rubro == "otro" else RUBROS_OK[rubro]),
        ("Estado", "Todavía no ha pagado. Si paga, te llega otro correo.")])
    return 200, {"status": "ok", "ref": ref}


def pago(sesion):
    """Webhook de Stripe para un pago que no es la donacion. Devuelve que hizo."""
    ref = str(sesion.get("client_reference_id") or "")[:40]
    lead = next((x for x in _lee(INICIOS, 5000) if x.get("ref") == ref), None) if ref else None
    if lead:
        plan = lead.get("plan")
    elif (sesion.get("metadata") or {}).get("plan") == "raleigh360":
        plan = "paquete"
    elif _h["E"].get("STRIPE_RADIO_LINK") and sesion.get("payment_link") == _h["E"]["STRIPE_RADIO_LINK"]:
        plan = "radio"
    else:
        return "ignorado: no es de Kultura"
    cliente = sesion.get("customer_details") or {}
    _agrega(PAGOS, {"ts": time.strftime("%Y-%m-%d %H:%M:%S"), "sesion": sesion.get("id"),
                    "ref": ref or None, "plan": plan, "monto": (sesion.get("amount_total") or 0) / 100.0,
                    "nombre": _limpio(cliente.get("name"), 120), "email": _limpio(cliente.get("email"), 120),
                    "telefono": _limpio(cliente.get("phone"), 40),
                    "negocio": (lead or {}).get("negocio")})
    negocio = (lead or {}).get("negocio") or _limpio(cliente.get("name"), 120) or "sin nombre"
    _avisa("Pago de anunciante · " + negocio, [
        ("Negocio", (lead or {}).get("negocio")), ("WhatsApp", (lead or {}).get("contacto")),
        ("Plan", PLANES.get(plan, plan)), ("Monto", "$%.2f" % ((sesion.get("amount_total") or 0) / 100.0)),
        ("Nombre", _limpio(cliente.get("name"), 120)), ("Correo", _limpio(cliente.get("email"), 120)),
        ("Teléfono", _limpio(cliente.get("phone"), 40))])
    return "pago de anunciante registrado (%s, ref %s)" % (plan, ref or "-")


def datos_cuna(d):
    """Formulario despues de pagar. Devuelve (codigo_http, respuesta)."""
    sesion = str(d.get("s") or "")
    if not SESION_RE.match(sesion):
        return 400, {"status": "error", "message": "Este formulario se abre desde el link que te dio el pago."}
    datos = {
        "pronunciacion": _limpio(d.get("pronunciacion"), 120),
        "mensaje": _limpio(d.get("mensaje"), 200),
        "donde": _limpio(d.get("donde"), 120),
        "como_buscan": _limpio(d.get("como_buscan"), 120),
        "tono": d.get("tono"), "voz": d.get("voz"),
        "eslogan": _limpio(d.get("eslogan"), 100),
        "horario": _limpio(d.get("horario"), 100),
        "vigencia": _limpio(d.get("vigencia"), 80),
    }
    if len(datos["pronunciacion"]) < 2 or len(datos["mensaje"]) < 5 or len(datos["donde"]) < 2 \
            or len(datos["como_buscan"]) < 3:
        return 400, {"status": "error", "message": "Faltan datos: nombre, mensaje, dónde están y cómo te buscan."}
    if datos["tono"] not in TONOS or datos["voz"] not in VOCES:
        return 400, {"status": "error", "message": "Escoge el tono y la voz."}
    ruta = os.path.join(CUNAS, sesion + ".json")
    with _lock:
        if not os.path.exists(ruta) and len(os.listdir(CUNAS)) >= MAX_CUNAS:
            return 503, {"status": "error", "message": "No pudimos guardar tus datos. Escríbenos a hola@kulturaradio.com."}
        datos.update(ts=time.strftime("%Y-%m-%d %H:%M:%S"), sesion=sesion)
        tmp = ruta + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(datos, f, ensure_ascii=False)
        os.replace(tmp, ruta)
    _h["log"]("anuncios: datos de cuna recibidos")
    _avisa("Datos para una cuña · " + datos["pronunciacion"], [
        ("Nombre del negocio, como se pronuncia", datos["pronunciacion"]), ("Mensaje", datos["mensaje"]),
        ("Dónde están", datos["donde"]), ("Cómo los buscan", datos["como_buscan"]),
        ("Tono", datos["tono"]), ("Voz", datos["voz"]), ("Eslogan", datos["eslogan"]),
        ("Horario", datos["horario"]), ("Vigencia", datos["vigencia"])])
    return 200, {"status": "ok"}


def resumen():
    """Para la pestana Anunciantes del Curador."""
    inicios = _lee(INICIOS)
    pagos = _lee(PAGOS)
    cunas = {}
    for nombre in os.listdir(CUNAS):
        if nombre.endswith(".json"):
            try:
                with open(os.path.join(CUNAS, nombre), encoding="utf-8") as f:
                    c = json.load(f)
                cunas[c.get("sesion")] = c
            except (OSError, ValueError):
                pass
    por_ref = {x.get("ref"): x for x in inicios}
    pagados_ref = {p.get("ref") for p in pagos}
    pagados_ses = {p.get("sesion") for p in pagos}
    clientes = []
    for p in reversed(pagos):
        lead = por_ref.get(p.get("ref")) or {}
        rubro = lead.get("rubro")
        clientes.append(dict(p, plan_txt=PLANES.get(p.get("plan"), p.get("plan")),
                             contacto=lead.get("contacto"),
                             rubro_txt=(lead.get("rubro_otro") if rubro == "otro" else RUBROS_OK.get(rubro)),
                             cuna=cunas.get(p.get("sesion"))))
    sin_pagar = [dict(x, plan_txt=PLANES.get(x.get("plan")), rubro_txt=(
                     x.get("rubro_otro") if x.get("rubro") == "otro" else RUBROS_OK.get(x.get("rubro"))))
                 for x in reversed(inicios) if x.get("ref") not in pagados_ref][:100]
    cunas_sueltas = [c for s, c in cunas.items() if s not in pagados_ses]
    contactos = list(reversed(_lee(CONTACTOS, 100)))
    return {"clientes": clientes, "sin_pagar": sin_pagar, "cunas_sin_pago": cunas_sueltas,
            "contactos": contactos}
