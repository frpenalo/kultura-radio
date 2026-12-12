# -*- coding: utf-8 -*-
# Compras de la dedicatoria con cancion ($0.99, consumible de Google Play y App Store).
#
# La app manda {"plataforma": "android"|"ios", "token": purchase.purchaseToken}.
# En iOS el token es el JWS firmado por Apple (StoreKit 2): se verifica aqui con
# la cadena de certificados contra la raiz Apple Root CA - G3, sin llamar a Apple.
# En Android se consulta la Google Play Developer API con la cuenta de servicio
# de /opt/subwave/secretos/play-sa.json.
#
# Cada compra sirve para UNA dedicatoria que sale al aire. Si la moderacion la
# rechaza, la compra se libera y el oyente puede regrabar. La app solo cierra la
# transaccion (consume en Android, finish en iOS) cuando el servidor responde
# "compra": "usada"; una compra de Android sin consumir Google la reembolsa sola
# a los 3 dias (5 minutos con las cuentas de prueba). Si la compra ya no sirve
# (cancelada, usada, falsa) responde "compra": "invalida" y la app la suelta.
import base64, hashlib, json, os, threading, time, urllib.parse, urllib.request

import jwt
from cryptography import x509
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import encode_dss_signature

PAQUETE = "com.kulturaradio.app"
PRODUCTO = "com.kulturaradio.dedicatoria"
SECRETOS = "/opt/subwave/secretos"
RAIZ_APPLE = SECRETOS + "/AppleRootCA-G3.cer"
CUENTA_PLAY = SECRETOS + "/play-sa.json"
LIBRO = "/opt/subwave/state/dedis/compras.json"        # clave -> {estado, did, t}
REGISTRO = "/opt/subwave/state/dedis/compras.jsonl"    # contabilidad, una linea por venta
AJUSTES = "/opt/subwave/state/dedis/pago.json"         # {"obligatorio": bool}
HUELLA_RAIZ = "63343abfb89a6a03ebb57e9b3f5fa7be7c4f5c756f3017b3a8c488c3653e9179"
OID_HOJA = "1.2.840.113635.100.6.11.1"
OID_INTERMEDIO = "1.2.840.113635.100.6.2.1"

_lock = threading.Lock()
_reservas = {}          # clave -> instante, mientras se procesa el audio
_token_google = [None, 0]


class CompraInvalida(Exception):
    """olvidar=False: puede servir en un rato (Google no contesto, pago pendiente)."""
    def __init__(self, motivo, olvidar=True):
        Exception.__init__(self, motivo)
        self.olvidar = olvidar


def pago_obligatorio():
    """Mientras sea False, las apps viejas (sin compra) siguen dedicando gratis."""
    try:
        return bool(json.load(open(AJUSTES)).get("obligatorio"))
    except Exception:
        return False


# ---- iOS ------------------------------------------------------------------

def _b64url(s):
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def _verifica_ios(jws):
    try:
        cab_b64, carga_b64, firma_b64 = jws.split(".")
        cab = json.loads(_b64url(cab_b64))
        cadena = [x509.load_der_x509_certificate(base64.b64decode(c)) for c in cab["x5c"]]
    except Exception:
        raise CompraInvalida("jws ilegible")
    if cab.get("alg") != "ES256" or len(cadena) != 3:
        raise CompraInvalida("jws con formato inesperado")
    hoja, intermedio, raiz = cadena
    raiz_local = x509.load_der_x509_certificate(open(RAIZ_APPLE, "rb").read())
    if (raiz.fingerprint(hashes.SHA256()).hex() != HUELLA_RAIZ
            or raiz_local.fingerprint(hashes.SHA256()).hex() != HUELLA_RAIZ):
        raise CompraInvalida("raiz que no es de Apple")
    try:
        intermedio.verify_directly_issued_by(raiz)
        hoja.verify_directly_issued_by(intermedio)
    except Exception:
        raise CompraInvalida("cadena de certificados rota")
    oids = lambda c: {e.oid.dotted_string for e in c.extensions}
    if OID_HOJA not in oids(hoja) or OID_INTERMEDIO not in oids(intermedio):
        raise CompraInvalida("certificado que no es de App Store")
    firma = _b64url(firma_b64)
    if len(firma) != 64:
        raise CompraInvalida("firma con largo raro")
    der = encode_dss_signature(int.from_bytes(firma[:32], "big"), int.from_bytes(firma[32:], "big"))
    try:
        hoja.public_key().verify(der, (cab_b64 + "." + carga_b64).encode(), ec.ECDSA(hashes.SHA256()))
    except Exception:
        raise CompraInvalida("firma invalida")
    t = json.loads(_b64url(carga_b64))
    if t.get("bundleId") != PAQUETE or t.get("productId") != PRODUCTO:
        raise CompraInvalida("producto o app equivocados")
    if t.get("revocationDate"):
        raise CompraInvalida("compra reembolsada")
    return "a:%s" % t["transactionId"], {"entorno": t.get("environment"), "precio": t.get("price"),
                                         "moneda": t.get("currency")}


# ---- Android --------------------------------------------------------------

def _acceso_google():
    with _lock:
        if _token_google[0] and time.time() < _token_google[1] - 60:
            return _token_google[0]
    try:
        sa = json.load(open(CUENTA_PLAY))
    except FileNotFoundError:
        raise RuntimeError("falta la cuenta de servicio de Google Play")
    ahora = int(time.time())
    afirmacion = jwt.encode({"iss": sa["client_email"], "scope": "https://www.googleapis.com/auth/androidpublisher",
                             "aud": "https://oauth2.googleapis.com/token", "iat": ahora, "exp": ahora + 3600},
                            sa["private_key"], algorithm="RS256")
    cuerpo = urllib.parse.urlencode({"grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer",
                                     "assertion": afirmacion}).encode()
    r = json.load(urllib.request.urlopen("https://oauth2.googleapis.com/token", data=cuerpo, timeout=15))
    with _lock:
        _token_google[0], _token_google[1] = r["access_token"], ahora + int(r.get("expires_in", 3600))
    return r["access_token"]


def _verifica_android(token):
    url = ("https://androidpublisher.googleapis.com/androidpublisher/v3/applications/%s/purchases/products/%s/tokens/%s"
           % (PAQUETE, PRODUCTO, urllib.parse.quote(token, safe="")))
    req = urllib.request.Request(url, headers={"Authorization": "Bearer " + _acceso_google()})
    try:
        c = json.load(urllib.request.urlopen(req, timeout=15))
    except urllib.error.HTTPError as e:
        raise CompraInvalida("Google respondio %s" % e.code, olvidar=e.code == 400)
    if c.get("purchaseState") != 0:
        raise CompraInvalida("compra no completada (estado %s)" % c.get("purchaseState"),
                             olvidar=c.get("purchaseState") != 2)
    if c.get("consumptionState") == 1:
        raise CompraInvalida("compra ya consumida")
    return "g:%s" % (c.get("orderId") or hashlib.sha256(token.encode()).hexdigest()[:32]), \
        {"entorno": "Sandbox" if c.get("purchaseType") == 0 else "Production"}


# ---- Libro de compras -----------------------------------------------------

def _libro():
    try:
        return json.load(open(LIBRO))
    except Exception:
        return {}


def reservar(compra):
    """Verifica la compra y la aparta mientras se procesa el audio.
    Devuelve (clave, datos). Lanza CompraInvalida si no sirve."""
    if not isinstance(compra, dict) or not isinstance(compra.get("token"), str) or len(compra["token"]) > 20000:
        raise CompraInvalida("compra sin token")
    plataforma = compra.get("plataforma")
    if plataforma == "ios":
        clave, datos = _verifica_ios(compra["token"])
    elif plataforma == "android":
        clave, datos = _verifica_android(compra["token"])
    else:
        raise CompraInvalida("plataforma desconocida")
    with _lock:
        if clave in _libro():
            raise CompraInvalida("compra ya usada")
        # Sin vencimiento: la reserva se suelta en el finally de /dedi, tarde lo que tarde la cola.
        if clave in _reservas:
            raise CompraInvalida("compra en proceso", olvidar=False)
        _reservas[clave] = time.time()
    datos["plataforma"] = plataforma
    return clave, datos


def liberar(clave):
    with _lock:
        _reservas.pop(clave, None)


def confirmar(clave, datos, did, nombre, cancion):
    with _lock:
        libro = _libro()
        libro[clave] = {"estado": "usada", "did": did, "t": int(time.time())}
        tmp = LIBRO + ".tmp"
        json.dump(libro, open(tmp, "w"))
        os.replace(tmp, LIBRO)
        _reservas.pop(clave, None)
        with open(REGISTRO, "a", encoding="utf-8") as f:
            f.write(json.dumps(dict(datos, clave=clave, did=did, nombre=nombre, cancion=cancion,
                                    fecha=time.strftime("%Y-%m-%dT%H:%M:%S")), ensure_ascii=False) + "\n")
