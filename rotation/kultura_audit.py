#!/usr/bin/env python3
# AUDITORIA de la biblioteca de Kultura Radio: duplicados y metadata incompleta.
# Solo LEE (no toca nada). Cero LLM: puro Python.
#   - dup exacto: mismo hash de contenido (archivos identicos byte a byte)
#   - dup logico: mismo (titulo, artista) normalizados en archivos distintos
#   - metadata incompleta: TIT2/TPE1/TCON/TALB vacios, genero fuera de la
#     lista oficial, o album fuera de la convencion "Kultura Radio - X"
import hashlib, json, os, re, sys
from collections import defaultdict
from mutagen.id3 import ID3
from mutagen.mp3 import MP3

ROOT = "/opt/subwave/music"
GENEROS = {"Merengue", "Bachata", "Salsa", "Reggaeton", "Dembow", "Bolero", "Balada", "Tipico"}

def norm(s):
    s = str(s or "").lower()
    s = re.sub(r"[^a-z0-9ñáéíóúü ]", " ", s)
    return re.sub(r"\s+", " ", s).strip()

def md5(fp):
    h = hashlib.md5()
    with open(fp, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()

por_hash = defaultdict(list)
por_cancion = defaultdict(list)
incompletas = []
total = 0

for dirpath, _, files in os.walk(ROOT):
    for fn in sorted(files):
        if not fn.lower().endswith(".mp3"):
            continue
        fp = os.path.join(dirpath, fn)
        rel = os.path.relpath(fp, ROOT)
        # Los bloques pregrabados de 25 min no son canciones: fuera del censo.
        if rel.startswith("Bloque"):
            continue
        total += 1
        try:
            t = ID3(fp)
            g = lambda k: str(t.get(k) or "").strip()
            tit, art, gen, alb = g("TIT2"), g("TPE1"), g("TCON"), g("TALB")
        except Exception:
            tit = art = gen = alb = ""
        try:
            br = int(MP3(fp).info.bitrate / 1000)
        except Exception:
            br = 0
        size = os.path.getsize(fp)

        por_hash[md5(fp)].append(rel)
        if tit and art:
            por_cancion[(norm(tit), norm(art))].append((rel, br, size))

        problemas = []
        if not tit: problemas.append("sin titulo")
        if not art: problemas.append("sin artista")
        if not gen: problemas.append("sin genero")
        elif gen not in GENEROS: problemas.append("genero raro: %r" % gen)
        if not alb: problemas.append("sin album")
        elif not alb.startswith("Kultura Radio - "): problemas.append("album fuera de convencion: %r" % alb[:40])
        if problemas:
            incompletas.append((rel, "; ".join(problemas)))

dup_exactos = {h: v for h, v in por_hash.items() if len(v) > 1}
dup_logicos = {k: v for k, v in por_cancion.items() if len(v) > 1}
# los logicos que ya son exactos no se cuentan dos veces
exact_set = set()
for v in dup_exactos.values():
    exact_set.update(v)
dup_solo_logicos = {k: v for k, v in dup_logicos.items()
                    if len(set(x[0] for x in v) - exact_set) > 1 or
                       not set(x[0] for x in v) & exact_set}

print("CANCIONES AUDITADAS: %d" % total)
print("\n=== DUPLICADOS EXACTOS (identicos byte a byte): %d grupos ===" % len(dup_exactos))
for h, v in sorted(dup_exactos.items(), key=lambda x: -len(x[1]))[:25]:
    print("  " + "  ||  ".join(v))
print("\n=== MISMA CANCION, ARCHIVO DISTINTO: %d grupos ===" % len(dup_solo_logicos))
for k, v in sorted(dup_solo_logicos.items())[:35]:
    partes = ["%s (%dkbps, %.1fMB)" % (r, br, sz / 1048576) for r, br, sz in v]
    print("  %s - %s:\n      %s" % (k[1][:30], k[0][:35], "\n      ".join(partes)))
print("\n=== METADATA INCOMPLETA: %d archivos ===" % len(incompletas))
for rel, prob in incompletas[:40]:
    print("  %s :: %s" % (rel[:70], prob))
if len(incompletas) > 40:
    print("  ... y %d mas" % (len(incompletas) - 40))

json.dump({
    "total": total,
    "dup_exactos": list(dup_exactos.values()),
    "dup_logicos": {"%s|%s" % k: [x[0] for x in v] for k, v in dup_solo_logicos.items()},
    "incompletas": incompletas,
}, open("/opt/subwave/state/auditoria_biblioteca.json", "w"))
print("\n(detalle completo en /opt/subwave/state/auditoria_biblioteca.json)")
