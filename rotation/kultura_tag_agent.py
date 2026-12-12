#!/usr/bin/env python3
# AGENTE ETIQUETADOR de Kultura Radio: coloca la metadata de las canciones
# nuevas (titulo, artista, genero, album) usando el LLM, con honestidad sobre
# su confianza. Parte del pipeline de subida, ANTES del limpiador.
#
#   uso: python3 kultura_tag_agent.py <carpeta>              (dry-run: muestra)
#        python3 kultura_tag_agent.py --apply <carpeta>      (escribe)
#        python3 kultura_tag_agent.py --genre Salsa <carpeta> (fuerza genero esperado)
#
# Reglas:
# - Genero SOLO de la lista oficial (la rotacion depende de esos nombres).
# - Confianza "alta" = se escribe. Confianza "baja" = NO se toca y sale en la
#   lista REVISAR para que Francisco decida (igual que las correcciones a mano
#   de siempre, pero solo para las dudosas).
# - Album = "Kultura Radio - <Genero>" (convencion de la biblioteca).
# - Despues de escribir, pasa el limpiador de pools (kultura_tag_clean) y
#   dispara un scan rapido de Navidrome.
import json, os, re, sys, time, urllib.request

sys.path.insert(0, "/opt/subwave")
from kultura_tag_clean import clean_file, clean_text

GENEROS = ["Merengue", "Bachata", "Salsa", "Reggaeton", "Dembow", "Bolero", "Balada", "Tipico"]
MODEL = "claude-sonnet-5-5"
BATCH = 10

def env():
    d = {}
    for line in open("/opt/subwave/.env"):
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            d[k.strip()] = v.strip()
    return d

KEY = env().get("ANTHROPIC_API_KEY", "")

def sane(x):
    # Tags viejos traen mojibake/surrogates que el API rechaza (HTTP 400):
    # se descartan los bytes invalidos antes de armar cualquier prompt.
    return str(x or "").encode("utf-8", "ignore").decode("utf-8", "ignore").strip()

def leer_tags(fp):
    from mutagen.id3 import ID3
    try:
        t = ID3(fp)
        g = lambda k: sane(t.get(k))
        return {"title": g("TIT2"), "artist": g("TPE1"), "album": g("TALB"), "genre": g("TCON")}
    except Exception:
        return {"title": "", "artist": "", "album": "", "genre": ""}

PROMPT = """Eres el bibliotecario musical de Kultura Radio, una emisora tropical latina \
(dominicana/caribena). Te paso una lista de archivos MP3 con su nombre de archivo y \
los tags que traen (a veces basura de pools piratas, a veces vacios).

Para CADA archivo devuelve: titulo y artista limpios y bien escritos (mayusculas \
correctas, sin sitios web ni numeros de pista), el genero, y tu confianza.

Generos permitidos (exactamente estos nombres, ni uno mas): %s
%s
REGLAS DE HONESTIDAD (lo mas importante):
- "confianza": "alta" si RECONOCES al artista y pertenece esencialmente a UN \
solo genero (p.ej. Frank Reyes, Zacarias Ferreira, Joe Veras, Ramon Torres = \
bachata; Tatico Henriquez = tipico): para el GENERO no necesitas conocer la \
cancion especifica. Tambien "alta" si reconoces la cancion, o si el tag de \
genero existente coincide con el genero tipico del artista.
- "baja" SOLO cuando: no reconoces al artista; o el artista CRUZA generos \
(Alex Bueno, Juan Luis Guerra, Yoskar Sarante cantan 2+ generos) y ni el tag \
ni la cancion lo resuelven; o los datos son contradictorios o ilegibles.
- NUNCA inventes artista o titulo: si no se puede deducir del nombre de archivo ni \
de los tags, deja lo que haya y marca confianza "baja".
- "nota": en las bajas, UNA frase corta del porque (p.ej. "artista canta merengue y \
bachata, no conozco esta cancion").

Responde SOLO un array JSON, un objeto por archivo, en el MISMO orden:
[{"file": "...", "title": "...", "artist": "...", "genre": "...", "confianza": "alta|baja", "nota": "..."}]

Archivos:
%s"""

def llm_batch(items, genero_esperado):
    hint = ""
    if genero_esperado:
        hint = ("\nContexto: estos archivos vienen de una carpeta de %s, asi que ese es el "
                "genero ESPERADO; confirmalo por cancion, y si alguna claramente NO es %s, "
                "di el genero real y marca confianza baja.\n") % (genero_esperado, genero_esperado)
    listado = "\n".join(
        "- file: %s | tags: title=%r artist=%r album=%r genre=%r" %
        (sane(it["file"]), it["tags"]["title"], it["tags"]["artist"], it["tags"]["album"], it["tags"]["genre"])
        for it in items)
    body = json.dumps({
        "model": MODEL,
        "max_tokens": 4000,
        "messages": [{"role": "user", "content": PROMPT % (", ".join(GENEROS), hint, listado)}],
    }).encode()
    req = urllib.request.Request("https://api.anthropic.com/v1/messages",
        data=body, headers={"x-api-key": KEY, "anthropic-version": "2023-06-01",
                            "Content-Type": "application/json"})
    resp = json.load(urllib.request.urlopen(req, timeout=120))
    raw = "".join(b.get("text", "") for b in resp.get("content", []) if isinstance(b, dict))
    m = re.search(r"\[.*\]", raw, re.S)
    return json.loads(m.group(0))

def escribir(fp, title, artist, genre):
    from mutagen.id3 import ID3, TIT2, TPE1, TALB, TCON
    from mutagen.id3._util import ID3NoHeaderError
    try:
        t = ID3(fp)
    except ID3NoHeaderError:
        t = ID3()
    t.setall("TIT2", [TIT2(encoding=3, text=[title])])
    t.setall("TPE1", [TPE1(encoding=3, text=[artist])])
    t.setall("TALB", [TALB(encoding=3, text=["Kultura Radio - " + genre])])
    t.setall("TCON", [TCON(encoding=3, text=[genre])])
    t.save(fp)

def main():
    apply_ = "--apply" in sys.argv
    # --confiar: escribe TAMBIEN las de confianza baja con la propuesta del
    # agente (para segundas pasadas ya autorizadas por Francisco). Solo quedan
    # fuera las que no tienen titulo/artista deducible.
    confiar = "--confiar" in sys.argv
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    genero_esperado = None
    if "--genre" in sys.argv:
        genero_esperado = sys.argv[sys.argv.index("--genre") + 1]
        args = [a for a in args if a != genero_esperado]
    if not args:
        print("uso: kultura_tag_agent.py [--apply] [--genre G] <carpeta>"); return
    root = args[0]
    base = os.path.basename(os.path.normpath(root))
    if not genero_esperado and base in GENEROS:
        genero_esperado = base
    if genero_esperado and genero_esperado not in GENEROS:
        print("genero %r no esta en la lista oficial %s" % (genero_esperado, GENEROS)); return

    files = sorted(f for f in os.listdir(root) if f.lower().endswith(".mp3"))
    if not files:
        print("sin mp3 en", root); return
    items = [{"file": f, "tags": leer_tags(os.path.join(root, f))} for f in files]
    print("carpeta: %s | archivos: %d | genero esperado: %s | modo: %s" %
          (root, len(items), genero_esperado or "(ninguno)", "APLICAR" if apply_ else "dry-run"))

    escritos, revisar, errores = 0, [], 0
    for i in range(0, len(items), BATCH):
        lote = items[i:i + BATCH]
        try:
            res = llm_batch(lote, genero_esperado)
        except Exception as e:
            print("  LLM error en lote %d: %r" % (i // BATCH + 1, e)); errores += len(lote); continue
        por_file = {r.get("file"): r for r in res if isinstance(r, dict)}
        for it in lote:
            r = por_file.get(it["file"])
            if not r or r.get("genre") not in GENEROS:
                revisar.append((it["file"], "respuesta invalida del LLM")); continue
            title = clean_text(str(r.get("title") or ""))[:120]
            artist = clean_text(str(r.get("artist") or ""))[:120]
            ok = (confiar or r.get("confianza") == "alta") and title and artist
            marca = "ALTA" if ok else "baja"
            print("  [%s] %s -> %s | %s | %s" % (marca, it["file"][:45], title[:35], artist[:25], r["genre"]))
            if not ok:
                revisar.append((it["file"], str(r.get("nota") or "confianza baja"))); continue
            if apply_:
                fp = os.path.join(root, it["file"])
                try:
                    escribir(fp, title, artist, r["genre"])
                    clean_file(fp, True)
                    escritos += 1
                except Exception as e:
                    print("    error escribiendo: %r" % e); errores += 1
            else:
                escritos += 1
        time.sleep(1)

    print("\n%s: %d | a revisar: %d | errores: %d" %
          ("escritos" if apply_ else "se escribirian", escritos, len(revisar), errores))
    if revisar:
        print("\nREVISAR (contesta con el genero de cada una y se aplican):")
        for f, nota in revisar:
            print("  - %s :: %s" % (f, nota))
    if apply_ and escritos:
        os.system("docker exec sub-wave-navidrome /app/navidrome scan >/dev/null 2>&1 && echo 'scan de Navidrome disparado'")

if __name__ == "__main__":
    main()
