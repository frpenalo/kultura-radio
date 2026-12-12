#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# INGESTA de la biblioteca nueva de Kultura Radio ("para subir").
#
# Francisco pone las canciones en carpetas por genero; el GENERO lo decide la
# carpeta; una subcarpeta (Merengue/De calle) es el ESTILO. Cada cancion se identifica por su HUELLA DE AUDIO (AcoustID /
# MusicBrainz: titulo, artista, ano original) y por el catalogo de iTunes;
# Claude escoge el titulo y el artista correctos SOLO entre esos candidatos
# (cero inventos). Lo que no cuadra NO sale al aire: va a ingesta/revisar.
#
# Cada cancion aprobada queda marcada TRES veces (para que el borrado de la
# biblioteca vieja nunca la toque): carpeta music/Verificadas/<Genero>/,
# etiqueta TXXX:KULTURA_VERIFICADA dentro del archivo y una linea en
# state/ingesta/registro.jsonl con el sha256 del archivo final.
#
# Uso:  kultura_ingesta.py             procesa ingesta/entrada/<Genero>/*
#       kultura_ingesta.py --prueba    igual, pero escribe en /tmp/ingesta-prueba (no toca la radio)
#       kultura_ingesta.py verificar   comprueba que las tres marcas cuadren
import hashlib, json, os, re, shutil, subprocess, sys, time, urllib.parse, urllib.request

sys.path.insert(0, "/opt/subwave")
from kultura_retag import E, buscar_itunes, sim  # noqa: E402

GENEROS = ["Salsa", "Merengue", "Bachata", "Reggaeton", "Dembow", "Bolero", "Balada", "Navidad"]
# Navidad/<ritmo>: la navideña queda con el género "Navidad <ritmo>" (17-nov).
# La gaita (Venezuela) solo existe como navideña: no es un género de la rotación normal (30-nov).
RITMOS_NAVIDAD = [g for g in GENEROS if g != "Navidad"] + ["Gaita"]
BASE = "/opt/subwave/ingesta"
ENTRADA = BASE + "/entrada"
REVISAR = BASE + "/revisar"
VERIFICADAS = "/opt/subwave/music/Verificadas"
REGISTRO = "/opt/subwave/state/ingesta/registro.jsonl"
REVISAR_LOG = "/opt/subwave/state/ingesta/revisar.jsonl"
AUDIO = (".mp3", ".m4a", ".flac", ".wav", ".ogg", ".aac", ".wma")
SCORE_MIN = 0.85
LOTE = 20
HOY = time.strftime("%Y-%m-%d")
REMASTER = re.compile(r"\s*(?:\(|\[|-)\s*(?:\d{4}\s+)?(?:digital(?:ly)?\s+)?remaster\w*(?:\s+\d{4})?"
                      r"(?:\s+(?:version|versión))?\s*(?:\)|\])?\s*$", re.I)


def log(m):
    print(time.strftime("%H:%M:%S ") + m, flush=True)


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def registro():
    try:
        return [json.loads(l) for l in open(REGISTRO, encoding="utf-8") if l.strip()]
    except FileNotFoundError:
        return []


def sin_remaster(s):
    return REMASTER.sub("", s or "").strip()


WEB = re.compile(r"(?:https?://|www\.)\S+|[\w-]+\.(?:com|net|org|info|biz|mx|do|co|me|tv)\S*", re.I)


def sin_web(s):
    """Quita paginas web metidas en titulos/artistas: '(WWW.AK47FULL.NET)', '| www.x.com'."""
    s = re.sub(r"[\(\[][^\)\]]*(?:www\.|https?:|\.com|\.net|\.org)[^\)\]]*[\)\]]", " ", s or "", flags=re.I)
    s = WEB.sub(" ", s)
    s = re.sub(r"\s*[|/-]\s*$", "", re.sub(r"\s+", " ", s)).strip()
    return s


def tenia_web(path):
    try:
        from mutagen.id3 import ID3
        t = ID3(path)
    except Exception:
        return False
    for k, v in t.items():
        if k.startswith(("WXXX", "WCOM", "WOAR", "WOAS", "WORS", "WPUB")):
            return True
        if not k.startswith("APIC") and WEB.search(str(v)):
            return True
    return False


def duracion(path):
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", path],
                       capture_output=True, text=True, timeout=60)
    try:
        return float(r.stdout.strip())
    except ValueError:
        return 0.0


def etiquetas_previas(path):
    """Titulo y artista que traia el archivo (etiquetas o nombre 'Artista - Titulo')."""
    t = a = ""
    try:
        import mutagen
        m = mutagen.File(path, easy=True)
        if m:
            t = (m.get("title") or [""])[0]
            a = (m.get("artist") or [""])[0]
    except Exception:
        pass
    base = re.sub(r"^\d+[\s._-]+", "", os.path.splitext(os.path.basename(path))[0])
    if not t and " - " in base:
        a2, t2 = base.split(" - ", 1)
        t, a = t2, a or a2
    t, a = sin_web(t), sin_web(a)
    if t and not a and " - " in t:  # titulo "Artista - Titulo" con el artista vacio
        a, t = [x.strip() for x in t.split(" - ", 1)]
    if a.lower() in ("desconocido", "unknown", "unknown artist", "various artists"):
        a = ""
    return sin_remaster(t or base), a.strip()


_ultimo_catalogo = [0.0]


def catalogo(artista, titulo):
    """iTunes deja de responder si se le pregunta seguido: una consulta cada 3 s y un reintento."""
    for intento in range(2):
        espera = 3.1 - (time.time() - _ultimo_catalogo[0])
        if espera > 0:
            time.sleep(espera)
        _ultimo_catalogo[0] = time.time()
        try:
            return buscar_itunes(artista, titulo)
        except Exception:
            time.sleep(15)
    return None


def generico(t):
    return not t or len(t) < 3 or re.match(r"^(track|pista|audio|cancion)\s*\d*$", t.strip(), re.I)


def acoustid(path):
    r = subprocess.run(["fpcalc", "-json", "-length", "120", path], capture_output=True, text=True, timeout=90)
    fp = json.loads(r.stdout)
    body = urllib.parse.urlencode({"client": E["ACOUSTID_KEY"], "meta": "recordings releasegroups releases",
                                   "duration": int(fp["duration"]), "fingerprint": fp["fingerprint"]}).encode()
    req = urllib.request.Request("https://api.acoustid.org/v2/lookup", data=body,
                                 headers={"User-Agent": "KulturaRadio/1.0"})
    return json.load(urllib.request.urlopen(req, timeout=30))


def mejor_grabacion(d, titulo_previo):
    """(score, recording) con mejor coincidencia; entre grabaciones de la misma huella, la del titulo previo."""
    for res in sorted(d.get("results", []), key=lambda r: -r.get("score", 0)):
        if res.get("score", 0) < SCORE_MIN:
            break
        recs = [r for r in res.get("recordings") or [] if r.get("title") and r.get("artists")]
        if recs:
            recs.sort(key=lambda r: -sim(titulo_previo, r["title"]))
            return res["score"], recs[0]
    return None, None


def ano_original(rec):
    anos = []
    for rel in rec.get("releases") or []:
        y = (rel.get("date") or {}).get("year")
        if y:
            anos.append(int(y))
    for rg in rec.get("releasegroups") or []:
        for rel in rg.get("releases") or []:
            y = (rel.get("date") or {}).get("year")
            if y:
                anos.append(int(y))
    return min(anos) if anos else None


def album_de(rec):
    rgs = rec.get("releasegroups") or []
    for rg in rgs:
        if rg.get("type") == "Album" and rg.get("title"):
            return rg["title"]
    return rgs[0].get("title", "") if rgs else ""


def limpio_nombre(s):
    s = re.sub(r'[\\/:*?"<>|]+', " ", s)
    return re.sub(r"\s+", " ", s).strip()[:120] or "Sin titulo"


def a_mp3(origen, destino):
    if origen.lower().endswith(".mp3"):
        shutil.copy2(origen, destino)
        return
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", origen, "-map", "0:a:0", "-c:a", "libmp3lame",
                    "-q:a", "0", destino], check=True, timeout=600)


def escribir_etiquetas(path, info):
    from mutagen.id3 import ID3, ID3NoHeaderError, TIT1, TIT2, TPE1, TALB, TCON, TDRC, TDOR, TXXX
    try:
        tags = ID3(path)
    except ID3NoHeaderError:
        tags = ID3()
    # Si el archivo traia paginas web, la portada suele ser el logo del sitio: fuera.
    portada = [] if info.get("tenia_web") else tags.getall("APIC")
    tags.clear()  # fuera comentarios basura, sitios web y generos viejos
    for p in portada[:1]:
        tags.add(p)
    tags.add(TIT2(encoding=3, text=info["titulo"]))
    tags.add(TPE1(encoding=3, text=info["artista"]))
    if info.get("album"):
        tags.add(TALB(encoding=3, text=info["album"]))
    tags.add(TCON(encoding=3, text=info["genero"]))
    if info.get("estilo"):
        tags.add(TIT1(encoding=3, text=info["estilo"]))
        tags.add(TXXX(encoding=3, desc="KULTURA_ESTILO", text=info["estilo"]))
    if info.get("ano"):
        tags.add(TDRC(encoding=3, text=str(info["ano"])))
    if info.get("ano_original"):
        tags.add(TDOR(encoding=3, text=str(info["ano_original"])))
    tags.add(TXXX(encoding=3, desc="KULTURA_VERIFICADA", text=HOY))
    if info.get("recording_id"):
        tags.add(TXXX(encoding=3, desc="ACOUSTID_RECORDING", text=info["recording_id"]))
    tags.save(path, v2_version=4)


def a_revisar(c, motivo, prueba):
    path, genero = c["path"], c["genero"]
    destino_dir = os.path.join(("/tmp/ingesta-prueba/revisar" if prueba else REVISAR), genero, c.get("estilo") or "")
    os.makedirs(destino_dir, exist_ok=True)
    destino = os.path.join(destino_dir, os.path.basename(path))
    fila = {"ts": HOY, "genero": genero, "estilo": c.get("estilo") or "", "archivo": destino, "motivo": motivo, "previo": c.get("previo_txt"),
            "huella": c.get("huella_txt"), "catalogo": c.get("catalogo_txt")}
    if not prueba:
        shutil.move(path, destino)
        with open(REVISAR_LOG, "a", encoding="utf-8") as f:
            f.write(json.dumps(fila, ensure_ascii=False) + "\n")
    return dict(fila, estado="revisar", archivo=os.path.basename(path))


def identificar(path, genero, reg):
    """Junta candidatos (archivo, huella, catalogo). Devuelve (candidato, None) o (None, motivo/estado)."""
    previo_t, previo_a = etiquetas_previas(path)
    sub = os.path.relpath(os.path.dirname(path), os.path.join(ENTRADA, genero))
    estilo = "" if sub == "." else sub.split(os.sep)[0].strip()
    c = {"path": path, "genero": genero, "estilo": estilo, "tenia_web": tenia_web(path),
         "previo": {"titulo": previo_t, "artista": previo_a},
         "previo_txt": (previo_a + " - " + previo_t).strip(" -")}
    if genero == "Navidad":
        if estilo not in RITMOS_NAVIDAD:
            return c, "navideña sin ritmo: va en Navidad/<ritmo> (%s)" % ", ".join(RITMOS_NAVIDAD)
        genero = c["genero"] = "Navidad " + estilo
        c["estilo"] = ""
    dur = duracion(path)
    if dur < 60 or dur > 20 * 60:
        return c, "duración rara (%d s)" % dur
    c["sha_origen"] = sha256(path)
    if any(x.get("sha_origen") == c["sha_origen"] for x in reg):
        return c, "repetida"
    try:
        score, rec = mejor_grabacion(acoustid(path), previo_t)
    except Exception as e:
        score, rec = None, None
        c["acoustid_error"] = repr(e)[:120]
    if rec:
        artista = "".join(a["name"] + (a.get("joinphrase") or "") for a in rec["artists"])
        c["huella"] = {"titulo": sin_remaster(rec["title"]), "artista": artista, "album": sin_remaster(album_de(rec)),
                       "ano_original": ano_original(rec), "recording_id": rec["id"], "score": round(score, 2)}
        c["huella_txt"] = artista + " - " + rec["title"]
        if any(x.get("recording_id") == rec["id"] and x.get("genero") == genero for x in reg):
            return c, "repetida"
    base_t = c["huella"]["titulo"] if rec else previo_t
    base_a = c["huella"]["artista"] if rec else previo_a
    if not generico(base_t) and base_a:
        cat = catalogo(base_a, base_t)
        if cat and cat["st"] >= 0.6:
            c["catalogo"] = {"titulo": sin_remaster(cat["titulo"]), "artista": cat["artista"],
                             "album": sin_remaster(cat.get("album") or ""), "st": cat["st"], "sa": cat["sa"]}
            c["catalogo_txt"] = cat["artista"] + " - " + cat["titulo"]
    if not rec and not c.get("catalogo"):
        return c, "no la encontré en la huella ni en el catálogo"
    if not rec and (c["catalogo"]["st"] < 0.8 or c["catalogo"]["sa"] < 0.6):
        return c, "no la encontré en la huella y el catálogo no coincide bien"
    return c, None


JUEZ = """Eres el curador de una radio latina (salsa, merengue, bachata, boleros, urbano) en EE. UU.
Para cada cancion tienes candidatos de titulo y artista que vienen de: el ARCHIVO (lo que traia,
puede estar mal), la HUELLA de audio (MusicBrainz: identifica la grabacion real, pero a veces
acredita al artista de forma rara) y el CATALOGO de iTunes.

Para cada fila:
- Si la HUELLA y el ARCHIVO son claramente canciones DISTINTAS (otro titulo y otro artista), ok=false.
- Si no, escoge el titulo y el artista como los diria un locutor de radio latina, COPIANDO
  EXACTAMENTE uno de los textos candidatos (no inventes, no combines, no traduzcas). Prefiere el
  nombre con que el publico conoce al artista (ej. entre 'Pacheco canta: "El Conde"' y
  'Johnny Pacheco & Pete "El Conde" Rodríguez', el segundo).
- Si ningun candidato sirve o dudas de verdad, ok=false con un motivo corto.

%s

Devuelve SOLO un JSON array, sin texto extra, con TODAS las filas:
[{"i": 0, "ok": true, "titulo": "...", "artista": "..."}, {"i": 1, "ok": false, "motivo": "..."}]"""


def juez(lote):
    filas = []
    for i, c in enumerate(lote):
        partes = ['ARCHIVO: titulo="%s" artista="%s"' % (c["previo"]["titulo"], c["previo"]["artista"] or "?")]
        if c.get("huella"):
            partes.append('HUELLA: titulo="%s" artista="%s"' % (c["huella"]["titulo"], c["huella"]["artista"]))
        if c.get("catalogo"):
            partes.append('CATALOGO: titulo="%s" artista="%s"' % (c["catalogo"]["titulo"], c["catalogo"]["artista"]))
        filas.append("%d. [%s] %s" % (i, c["genero"], " | ".join(partes)))
    body = json.dumps({"model": "claude-sonnet-5-5", "max_tokens": 6000,
                       "messages": [{"role": "user", "content": JUEZ % "\n".join(filas)}]}).encode()
    req = urllib.request.Request("https://api.anthropic.com/v1/messages", data=body,
                                 headers={"x-api-key": E["ANTHROPIC_API_KEY"], "anthropic-version": "2023-06-01",
                                          "Content-Type": "application/json"})
    d = json.load(urllib.request.urlopen(req, timeout=180))
    texto = "".join(b.get("text", "") for b in d.get("content", []) if isinstance(b, dict))
    m = re.search(r"\[.*\]", texto, re.S)
    return {r.get("i"): r for r in (json.loads(m.group(0)) if m else [])}


def guardar(c, decision, reg, prueba):
    fuente = c.get("huella") or c.get("catalogo")
    titulos = {x["titulo"] for x in (c.get("huella"), c.get("catalogo"), c["previo"]) if x and x.get("titulo")}
    artistas = {x["artista"] for x in (c.get("huella"), c.get("catalogo"), c["previo"]) if x and x.get("artista")}
    if decision.get("titulo") not in titulos or decision.get("artista") not in artistas:
        return None  # el juez invento algo: no pasa
    h = c.get("huella") or {}
    info = {"genero": c["genero"], "estilo": c.get("estilo") or "", "tenia_web": c.get("tenia_web"),
            "titulo": decision["titulo"], "artista": decision["artista"],
            "album": (h or c.get("catalogo") or {}).get("album") or "", "ano_original": h.get("ano_original"),
            "ano": h.get("ano_original"), "recording_id": h.get("recording_id"),
            "fuente": "acoustid" if h else "itunes", "score": h.get("score")}
    raiz = "/tmp/ingesta-prueba/Verificadas" if prueba else VERIFICADAS
    carpeta = os.path.join(raiz, c["genero"])
    os.makedirs(carpeta, exist_ok=True)
    nombre = limpio_nombre(info["artista"] + " - " + info["titulo"])
    destino = os.path.join(carpeta, nombre + ".mp3")
    n = 2
    while os.path.exists(destino):
        destino = os.path.join(carpeta, "%s (%d).mp3" % (nombre, n))
        n += 1
    a_mp3(c["path"], destino)
    escribir_etiquetas(destino, info)
    fila = dict(info, ruta=destino, sha=sha256(destino), sha_origen=c["sha_origen"], fecha=HOY, previo=c["previo_txt"])
    if not prueba:
        with open(REGISTRO, "a", encoding="utf-8") as f:
            f.write(json.dumps(fila, ensure_ascii=False) + "\n")
        os.remove(c["path"])
    reg.append(fila)
    return fila


def verificar():
    """Las tres marcas deben cuadrar: carpeta, etiqueta y registro (sha256)."""
    from mutagen.id3 import ID3
    reg = {x["ruta"]: x for x in registro()}
    problemas, ok = [], 0
    for raiz, _, archivos in os.walk(VERIFICADAS):
        for a in archivos:
            p = os.path.join(raiz, a)
            fila = reg.get(p)
            try:
                marca = ID3(p).getall("TXXX:KULTURA_VERIFICADA")
            except Exception:
                marca = []
            if not fila:
                problemas.append((p, "no está en el registro"))
            elif not marca:
                problemas.append((p, "le falta la etiqueta KULTURA_VERIFICADA"))
            elif fila.get("sha") and sha256(p) != fila["sha"]:
                problemas.append((p, "el archivo cambió desde que se registró"))
            else:
                ok += 1
    for ruta in reg:
        if not os.path.exists(ruta):
            problemas.append((ruta, "está en el registro pero el archivo no existe"))
    print("verificadas OK: %d · problemas: %d" % (ok, len(problemas)))
    for p, m in problemas:
        print("  %s · %s" % (m, p))
    return not problemas


def al_aire():
    """Navidrome re-escanea, el filtro limpio revisa lo nuevo y la rotacion se rehace."""
    import random
    pw = E.get("NAVIDROME_PASS", "")
    salt = "%016x" % random.getrandbits(64)
    qs = urllib.parse.urlencode({"u": "kultura", "t": hashlib.md5((pw + salt).encode()).hexdigest(), "s": salt,
                                 "v": "1.16.1", "c": "ingesta", "f": "json"})
    urllib.request.urlopen("http://127.0.0.1:4533/rest/startScan?" + qs, timeout=15)
    log("re-escaneo lanzado; espero a Navidrome")
    time.sleep(45)
    for script in ("kultura_clean_filter.py", "kultura_rotation.py"):
        r = subprocess.run(["python3", "/opt/subwave/" + script], capture_output=True, text=True, timeout=1800)
        log("%s · %s" % (script, "ok" if r.returncode == 0 else "ERROR: " + (r.stderr or r.stdout)[-300:]))


def main():
    if len(sys.argv) > 1 and sys.argv[1] == "verificar":
        sys.exit(0 if verificar() else 1)
    prueba = "--prueba" in sys.argv
    os.makedirs(os.path.dirname(REGISTRO), exist_ok=True)
    reg = registro()
    resumen, pendientes = [], []
    for genero in GENEROS:
        carpeta = os.path.join(ENTRADA, genero)
        if not os.path.isdir(carpeta):
            continue
        for raiz, _, archivos in os.walk(carpeta):
            for a in sorted(archivos):
                if not a.lower().endswith(AUDIO):
                    continue
                c, motivo = identificar(os.path.join(raiz, a), genero, reg)
                if motivo == "repetida":
                    resumen.append({"estado": "repetida", "genero": genero, "archivo": a, "previo": c["previo_txt"]})
                    log("%s · repetida · %s" % (genero, a))
                elif motivo:
                    resumen.append(a_revisar(c, motivo, prueba))
                    log("%s · revisar · %s · %s" % (genero, a, motivo))
                else:
                    pendientes.append(c)
                time.sleep(0.4)
    for i in range(0, len(pendientes), LOTE):
        lote = pendientes[i:i + LOTE]
        try:
            decisiones = juez(lote)
        except Exception as e:
            log("juez no respondió (%r): el lote queda para revisar" % e)
            decisiones = {}
        for j, c in enumerate(lote):
            d = decisiones.get(j) or {"ok": False, "motivo": "el juez no respondió"}
            fila = guardar(c, d, reg, prueba) if d.get("ok") else None
            if fila:
                resumen.append({"estado": "aprobada", "genero": c["genero"], "archivo": os.path.basename(c["path"]),
                                "previo": c["previo_txt"], "resultado": fila["artista"] + " - " + fila["titulo"],
                                "ano_original": fila.get("ano_original"), "fuente": fila["fuente"]})
                log("%s · aprobada · %s - %s" % (c["genero"], fila["artista"], fila["titulo"]))
            else:
                motivo = d.get("motivo") or "el juez escogió algo que no estaba entre los candidatos"
                resumen.append(a_revisar(c, motivo, prueba))
                log("%s · revisar · %s · %s" % (c["genero"], os.path.basename(c["path"]), motivo))
    otras = [d for d in os.listdir(ENTRADA) if d not in GENEROS] if os.path.isdir(ENTRADA) else []
    if otras:
        log("carpetas con nombre que no es un género de la parrilla (no se tocaron): %s" % ", ".join(otras))
    cuenta = {}
    for r in resumen:
        cuenta[r["estado"]] = cuenta.get(r["estado"], 0) + 1
    log("RESUMEN: %s" % json.dumps(cuenta, ensure_ascii=False))
    out = "/tmp/ingesta-prueba/resumen.json" if prueba else BASE + "/ultimo-resumen.json"
    os.makedirs(os.path.dirname(out), exist_ok=True)
    json.dump(resumen, open(out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    if not prueba and cuenta.get("aprobada"):
        al_aire()


if __name__ == "__main__":
    main()
