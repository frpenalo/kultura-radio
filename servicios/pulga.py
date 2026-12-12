# -*- coding: utf-8 -*-
"""LA PULGA DE KULTURA: vecinos venden cosas suyas o hechas en casa, gratis.

Se publica por WhatsApp (boton Anunciate -> La Pulga): foto + que vende, precio
y zona. Un juez (Claude Haiku, ve la foto) decide si es apto, si parece negocio
(-> Anunciate, que es pagado) o si es algo prohibido. Reglas: UN anuncio activo
por numero, dura 7 dias, "borrar" lo quita. La pagina publica es
kulturaradio.com/pulga (lee pwa/pulga.json); 3 reportes de visitantes distintos
lo ocultan hasta revision.

Uso suelto: python3 pulga.py --vencer   (cron: vence los de mas de 7 dias)
"""
import base64, hashlib, io, json, os, re, secrets, threading, time, urllib.parse, urllib.request

ESTADO = "/opt/subwave/state/pulga"
ANUNCIOS = ESTADO + "/anuncios.json"        # todos, con telefono (privado)
BORRADORES = ESTADO + "/borradores.json"    # foto/texto a medio mandar
PUBLICO = "/opt/subwave/pwa/pulga.json"     # lo que ve la pagina (sin telefono crudo)
IMGS = "/opt/subwave/pwa/pulga/img"
DIAS = 7
REPORTES_OCULTAR = 3
EVALUACIONES_DIA = 6                         # tope de revisiones por numero al dia
MAX_MES = 3                                  # anuncios por numero cada 30 dias: La Pulga es ocasional
FOTO_PARECIDA = 6                            # bits de diferencia para tomar dos fotos como la misma
CATEGORIAS = ("comida", "hogar", "ropa", "ninos", "electronica", "vehiculos", "otros")

_lock = threading.Lock()
_h = {"log": print, "E": {}}


def init(log, E):
    _h.update(log=log, E=E)
    os.makedirs(ESTADO, exist_ok=True)
    os.makedirs(IMGS, exist_ok=True)


def _leer(p, defecto):
    try:
        return json.load(open(p, encoding="utf-8"))
    except Exception:
        return defecto


def _escribir(p, datos, publico=False):
    tmp = p + ".tmp"
    json.dump(datos, open(tmp, "w", encoding="utf-8"), ensure_ascii=False)
    if publico:
        os.chmod(tmp, 0o644)
    os.replace(tmp, p)


def _hash(s):
    return hashlib.sha256(s.encode()).hexdigest()[:16]


# ---------------------------------------------------------------------------
# Anuncios
# ---------------------------------------------------------------------------
def _activo(anuncios, tel, ahora=None):
    ahora = ahora or time.time()
    for a in anuncios.values():
        if a["tel"] == tel and a["estado"] in ("activo", "oculto") and a["expira"] > ahora:
            return a
    return None


def publicar_lista():
    """Reescribe pwa/pulga.json con los activos y vigentes, el mas nuevo primero."""
    ahora = time.time()
    anuncios = _leer(ANUNCIOS, {})
    lista = []
    for a in sorted(anuncios.values(), key=lambda x: -x["creado"]):
        if a["estado"] != "activo" or a["expira"] <= ahora:
            continue
        digitos = re.sub(r"\D", "", a["tel"])
        texto = "Hola, vi tu anuncio en La Pulga de Kultura: %s" % a["titulo"]
        lista.append({"id": a["id"], "titulo": a["titulo"], "descripcion": a["descripcion"],
                      "precio": a["precio"], "zona": a["zona"], "categoria": a["categoria"],
                      "foto": ("/pulga/img/%s.jpg" % a["id"]) if a.get("foto") else None,
                      "fecha": time.strftime("%Y-%m-%d", time.localtime(a["creado"])),
                      "wa": "https://wa.me/%s?text=%s" % (digitos, urllib.parse.quote(texto))})
    _escribir(PUBLICO, lista, publico=True)
    return len(lista)


def borrar(tel):
    with _lock:
        anuncios = _leer(ANUNCIOS, {})
        a = _activo(anuncios, tel)
        if not a:
            return "No tienes ningún anuncio activo en La Pulga \U0001F6CD️"
        a["estado"] = "borrado"
        a["borrado_ts"] = time.time()
        _escribir(ANUNCIOS, anuncios)
        publicar_lista()
    return "Listo, quitamos \"%s\" de La Pulga. Ya puedes publicar otro cuando quieras \U0001F44D" % a["titulo"]


def vencer():
    with _lock:
        anuncios = _leer(ANUNCIOS, {})
        ahora, n = time.time(), 0
        for a in anuncios.values():
            if a["estado"] in ("activo", "oculto") and a["expira"] <= ahora:
                a["estado"] = "vencido"
                n += 1
        # La política de privacidad promete borrar foto y número 30 días después de vencer o de quitarlo.
        viejos = [k for k, a in anuncios.items()
                  if a["estado"] != "activo" and (a.get("borrado_ts") or a["expira"]) < ahora - 30 * 86400]
        for k in viejos:
            try:
                os.remove(os.path.join(IMGS, "%s.jpg" % anuncios[k]["id"]))
            except OSError:
                pass
            del anuncios[k]
        if n or viejos:
            _escribir(ANUNCIOS, anuncios)
        publicar_lista()
    return n


def reportar(aid, visitante):
    """Un reporte por visitante; con REPORTES_OCULTAR distintos, el anuncio se oculta."""
    with _lock:
        anuncios = _leer(ANUNCIOS, {})
        a = anuncios.get(str(aid))
        if not a or a["estado"] != "activo":
            return False
        quien = _hash(visitante)
        if quien not in a.setdefault("reportes", []):
            a["reportes"].append(quien)
        if len(a["reportes"]) >= REPORTES_OCULTAR:
            a["estado"] = "oculto"
            _h["log"]("pulga: anuncio %s oculto por reportes" % aid)
        _escribir(ANUNCIOS, anuncios)
        publicar_lista()
    return True


# ---------------------------------------------------------------------------
# Juez
# ---------------------------------------------------------------------------
JUEZ = """Eres el moderador de LA PULGA DE KULTURA, la seccion gratis de Kultura Radio (emisora \
familiar latina del Triangle, Carolina del Norte) donde los VECINOS venden COSAS SUYAS o HECHAS EN \
CASA: un mueble que ya no usan, ropa de los ninos, pasteles en hoja o tamales caseros, una bicicleta.

Lo que el vecino escribio:
\"\"\"%s\"\"\"
%s
Anuncios anteriores de este mismo numero (ultimas semanas):
%s

Decide y responde SOLO un JSON:
{"publicable": true/false, "es_negocio": true/false, "prohibido": true/false,
 "falta": "" o lo que falte en pocas palabras (ej: "el precio", "la zona"),
 "motivo": "explicacion breve y amable en espanol de TU, si no se publica",
 "titulo": "max 60 caracteres, claro", "descripcion": "max 280 caracteres, con los datos reales",
 "precio": "como lo dijo (ej: $25, $10 la docena, a convenir)", "zona": "ciudad o zona",
 "categoria": una de %s}

Reglas:
- es_negocio=true si suena a NEGOCIO y no a vecino: nombre comercial o marca propia, pagina web o redes \
de tienda, horario de atencion, "catalogo", "hacemos envios", "pedidos al por mayor", muchos productos \
distintos, reventa en cantidad, o SERVICIOS (cortes, trenzas, limpieza, mudanzas, prestamos, \
reparaciones, clases). Esos van a la publicidad pagada, no a La Pulga.
- Mira tambien el HISTORIAL del numero: si publica seguido productos nuevos o del mismo tipo (reventa) o \
comida casi todas las semanas, ya es un negocio aunque este anuncio solo parezca de un vecino: \
es_negocio=true. Un vecino que vende cosas distintas de su casa de vez en cuando NO es negocio.
- prohibido=true: alcohol (incluye ponche o coquito CON ron o licor; sin alcohol si se puede), tabaco o \
vape, armas, medicinas o suplementos, animales vivos, drogas, contenido adulto, cosas ilegales o robadas.
- publicable=true solo si NO es negocio, NO es prohibido, la foto (si hay) es apropiada y corresponde, \
y estan QUE vende, el PRECIO y la ZONA. Si falta algo de eso, publicable=false y dilo en "falta".
- La FOTO es OPCIONAL: nunca la pidas ni la pongas en "falta"; sin foto se publica igual.
- Nada de inventar datos: titulo y descripcion salen de lo que escribio."""


def _juez(texto, foto_jpg, historial="(ninguno)"):
    E = _h["E"]
    nota = ("\nTambien manda esta FOTO de lo que vende (revisala).\n" if foto_jpg else
            "\nNo mando foto.\n")
    contenido = []
    if foto_jpg:
        contenido.append({"type": "image", "source": {"type": "base64", "media_type": "image/jpeg",
                                                       "data": base64.b64encode(foto_jpg).decode()}})
    contenido.append({"type": "text", "text": JUEZ % (texto[:1500], nota, historial, list(CATEGORIAS))})
    body = json.dumps({"model": "claude-haiku-4-5", "max_tokens": 600,
                       "messages": [{"role": "user", "content": contenido}]}).encode()
    req = urllib.request.Request("https://api.anthropic.com/v1/messages", data=body, headers={
        "x-api-key": E.get("ANTHROPIC_API_KEY", ""), "anthropic-version": "2023-06-01",
        "content-type": "application/json"})
    r = json.load(urllib.request.urlopen(req, timeout=60))
    t = r["content"][0]["text"]
    return json.loads(t[t.find("{"):t.rfind("}") + 1])


def _huella(jpg):
    """Huella de la imagen (dHash de 64 bits): igual aunque la recorten un poco o la recompriman."""
    from PIL import Image
    im = Image.open(io.BytesIO(jpg)).convert("L").resize((9, 8))
    px = list(im.getdata())
    bits = 0
    for fila in range(8):
        for col in range(8):
            bits = (bits << 1) | (px[fila * 9 + col] > px[fila * 9 + col + 1])
    return "%016x" % bits


def _parecidas(a, b):
    return bin(int(a, 16) ^ int(b, 16)).count("1") <= FOTO_PARECIDA


def _foto_limpia(crudo):
    """JPG de max 1000 px, sin metadatos (la foto del celular trae la ubicacion GPS)."""
    from PIL import Image, ImageOps
    im = ImageOps.exif_transpose(Image.open(io.BytesIO(crudo))).convert("RGB")
    im.thumbnail((1000, 1000))
    out = io.BytesIO()
    im.save(out, "JPEG", quality=80)
    return out.getvalue()


# ---------------------------------------------------------------------------
# Conversacion por WhatsApp
# ---------------------------------------------------------------------------
INSTRUCCIONES = ("\U0001F6CD️ ¡Bienvenido a La Pulga de Kultura! Aquí los vecinos venden cosas suyas o "
                 "hechas en casa, GRATIS.\n\nMándame una FOTO de lo que vendes y escríbeme qué es, el "
                 "PRECIO y tu ZONA (ej: Durham).\n\nReglas: un anuncio a la vez, dura 7 días. Nada de "
                 "negocios ni servicios (para eso está Anúnciate), ni alcohol, armas, medicinas o "
                 "animales. Tu número de WhatsApp queda visible en el anuncio para que te escriban.\n\n"
                 "Al mandar tu anuncio aceptas las reglas de La Pulga: kulturaradio.com/terminos#pulga")


def _borrador(tel, **cambios):
    b = _leer(BORRADORES, {})
    d = b.get(tel) or {}
    if time.time() - d.get("ts", 0) > 24 * 3600:
        d = {}
    if cambios.get("limpiar"):
        b.pop(tel, None)
        _escribir(BORRADORES, b)
        return {}
    d.update({k: v for k, v in cambios.items()})
    d["ts"] = time.time()
    b[tel] = d
    _escribir(BORRADORES, b)
    return d


def mensaje(tel, texto):
    """Texto en modo La Pulga."""
    t = (texto or "").strip()
    if t.lower() in ("borrar", "eliminar", "quitar", "ya lo vendi", "ya lo vendí"):
        return borrar(tel)
    with _lock:
        a = _activo(_leer(ANUNCIOS, {}), tel)
    if a:
        return ("Ya tienes un anuncio activo: \"%s\" (vence el %s). Escribe BORRAR si ya lo vendiste "
                "y quieres publicar otro." % (a["titulo"], time.strftime("%d/%m", time.localtime(a["expira"]))))
    if t.lower() in ("sin foto", "no tengo foto", "sinfoto"):
        d = _borrador(tel)
        if not d.get("texto"):
            return "Primero escríbeme qué vendes, el precio y tu zona \U0001F4DD"
        return _evaluar(tel, d["texto"], None)
    d = _borrador(tel, texto=t)
    if d.get("foto"):
        return _evaluar(tel, t, d["foto"])
    return "\U0001F4F8 ¡Perfecto! Ahora mándame una FOTO de lo que vendes (o escribe SIN FOTO)."


def foto(tel, crudo, caption=""):
    """Imagen en modo La Pulga (con o sin texto al pie)."""
    with _lock:
        a = _activo(_leer(ANUNCIOS, {}), tel)
    if a:
        return mensaje(tel, "")
    try:
        jpg = _foto_limpia(crudo)
    except Exception:
        return "No pude abrir esa foto \U0001F648 Mándala otra vez, por favor."
    nombre = os.path.join(ESTADO, "borrador-%s.jpg" % _hash(tel))
    open(nombre, "wb").write(jpg)
    caption = (caption or "").strip()
    d = _borrador(tel, foto=nombre, **({"texto": caption} if caption else {}))
    if d.get("texto"):
        return _evaluar(tel, d["texto"], nombre)
    return "\U0001F44C ¡Buena foto! Ahora escríbeme qué vendes, el PRECIO y tu ZONA (ej: Durham)."


def _evaluar(tel, texto, foto_path):
    hoy = time.strftime("%Y%m%d")
    d = _borrador(tel)
    usos = d.get("evaluaciones", {}).get(hoy, 0)
    if usos >= EVALUACIONES_DIA:
        return "Por hoy llegaste al límite de intentos en La Pulga. Inténtalo mañana \U0001F64F"
    ahora = time.time()
    with _lock:
        previos = sorted((a for a in _leer(ANUNCIOS, {}).values() if a["tel"] == tel),
                         key=lambda a: a["creado"])
        otros = [a.get("huella") for a in _leer(ANUNCIOS, {}).values() if a["tel"] != tel and a.get("huella")]
    del_mes = [a for a in previos if a["creado"] > ahora - 30 * 86400]
    if len(del_mes) >= MAX_MES:
        cuando = time.strftime("%d/%m", time.localtime(del_mes[0]["creado"] + 30 * 86400))
        return ("Ya publicaste %d anuncios este mes en La Pulga \U0001F6CD️ Es para ventas de vez en cuando; "
                "podrás publicar otro desde el %s.\n\nSi vendes seguido, eso ya es un negocio: tenemos "
                "publicidad en la radio desde $49 al mes en kulturaradio.com/anunciate \U0001F4FB" % (MAX_MES, cuando))
    jpg = open(foto_path, "rb").read() if foto_path and os.path.exists(foto_path) else None
    huella = _huella(jpg) if jpg else None
    if huella and any(_parecidas(huella, h) for h in otros):
        _borrador(tel, limpiar=True)
        return ("Esa foto ya se publicó en La Pulga desde otro número \U0001F914 Mándanos una foto tuya de lo "
                "que vendes.")
    _borrador(tel, evaluaciones={hoy: usos + 1})
    historial = "\n".join("- %s: %s (%s)" % (time.strftime("%d/%m", time.localtime(a["creado"])), a["titulo"],
                                               a["precio"]) for a in previos[-10:]) or "(ninguno)"
    try:
        v = _juez(texto, jpg, historial)
    except Exception as e:
        _h["log"]("pulga: juez error %r" % e)
        return "Se nos enredó el cable revisando tu anuncio \U0001F648 Inténtalo en un ratito."
    if v.get("prohibido"):
        _borrador(tel, limpiar=True)
        return "\U0001F6AB Eso no se puede publicar en La Pulga. %s" % (v.get("motivo") or "")
    if v.get("es_negocio"):
        _borrador(tel, limpiar=True)
        return ("\U0001F4BC Esto parece de un negocio, y La Pulga es solo para vecinos que venden algo suyo. "
                "Para tu negocio tenemos publicidad en la radio desde $49 al mes: "
                "kulturaradio.com/anunciate \U0001F4FB")
    if not v.get("publicable"):
        if v.get("falta"):
            return "Casi listo \U0001F44C Solo me falta %s. Escríbemelo todo junto otra vez: qué vendes, el precio y tu zona." % v["falta"]
        return "No pudimos publicarlo: %s" % (v.get("motivo") or "revisa la foto y el texto.")
    aid = secrets.token_hex(4)
    with _lock:
        anuncios = _leer(ANUNCIOS, {})
        if _activo(anuncios, tel):
            return mensaje(tel, "")
        if jpg:
            dest = os.path.join(IMGS, aid + ".jpg")
            open(dest, "wb").write(jpg)
            os.chmod(dest, 0o644)
        ahora = time.time()
        cat = v.get("categoria") if v.get("categoria") in CATEGORIAS else "otros"
        anuncios[aid] = {"id": aid, "tel": tel, "titulo": str(v.get("titulo", ""))[:60],
                         "descripcion": str(v.get("descripcion", ""))[:280], "precio": str(v.get("precio", ""))[:40],
                         "zona": str(v.get("zona", ""))[:40], "categoria": cat, "foto": bool(jpg),
                         "creado": ahora, "expira": ahora + DIAS * 86400, "estado": "activo",
                         "reportes": [], "original": texto[:1500], "huella": huella}
        _escribir(ANUNCIOS, anuncios)
        publicar_lista()
    if foto_path and os.path.exists(foto_path):
        os.remove(foto_path)
    _borrador(tel, limpiar=True)
    _h["log"]("pulga: publicado %s (%s)" % (aid, cat))
    return ("\U0001F389 ¡Listo! Tu anuncio \"%s\" ya está en La Pulga: kulturaradio.com/pulga\n\n"
            "Dura 7 días. Cuando lo vendas, escribe BORRAR." % anuncios[aid]["titulo"])


if __name__ == "__main__":
    import sys
    if "--vencer" in sys.argv:
        init(print, {})
        print("vencidos:", vencer())
