#!/usr/bin/env python3
# LIMPIEZA aprobada por Francisco (27 oct): ejecuta sobre el reporte de
# kultura_audit.py.
#   1. dup exactos  -> borra la copia de nombre numerado (bytes identicos)
#   2. dup logicos  -> conserva mejor bitrate/tamano; perdedoras a CUARENTENA
#   3. albumes      -> TALB = "Kultura Radio - <genero>" (deterministico)
import json, os, re, shutil
from mutagen.id3 import ID3, TALB
from mutagen.mp3 import MP3

ROOT = "/opt/subwave/music"
CUARENTENA = "/opt/subwave/duplicados"
GENEROS = {"Merengue", "Bachata", "Salsa", "Reggaeton", "Dembow", "Bolero", "Balada", "Tipico"}
os.makedirs(CUARENTENA, exist_ok=True)

d = json.load(open("/opt/subwave/state/auditoria_biblioteca.json"))

def numerado(rel):
    return bool(re.match(r"^\d", os.path.basename(rel)))

# 1. duplicados exactos
borradas = 0
for grupo in d["dup_exactos"]:
    vivos = [r for r in grupo if os.path.exists(os.path.join(ROOT, r))]
    if len(vivos) < 2:
        continue
    limpios = [r for r in vivos if not numerado(r)]
    keeper = limpios[0] if limpios else vivos[0]
    for r in vivos:
        if r != keeper:
            os.remove(os.path.join(ROOT, r))
            borradas += 1
print("dup exactos: %d copias borradas" % borradas)

# 2. duplicados logicos -> cuarentena
def calidad(fp):
    try:
        return (int(MP3(fp).info.bitrate), os.path.getsize(fp))
    except Exception:
        return (0, os.path.getsize(fp))

cuarentenadas = 0
for clave, rels in d["dup_logicos"].items():
    vivos = [(r, os.path.join(ROOT, r)) for r in rels if os.path.exists(os.path.join(ROOT, r))]
    if len(vivos) < 2:
        continue
    vivos.sort(key=lambda x: calidad(x[1]), reverse=True)
    for r, fp in vivos[1:]:
        destino = os.path.join(CUARENTENA, os.path.basename(r))
        n = 1
        while os.path.exists(destino):
            base, ext = os.path.splitext(os.path.basename(r))
            destino = os.path.join(CUARENTENA, "%s (%d)%s" % (base, n, ext))
            n += 1
        shutil.move(fp, destino)
        cuarentenadas += 1
print("dup logicos: %d a cuarentena (%s)" % (cuarentenadas, CUARENTENA))

# 3. albumes a convencion
arregladas, saltadas = 0, 0
for rel, _prob in d["incompletas"]:
    fp = os.path.join(ROOT, rel)
    if not os.path.exists(fp):
        continue
    try:
        t = ID3(fp)
        gen = str(t.get("TCON") or "").strip()
        alb = str(t.get("TALB") or "").strip()
        if gen in GENEROS and not alb.startswith("Kultura Radio - "):
            t.setall("TALB", [TALB(encoding=3, text=["Kultura Radio - " + gen])])
            t.save(fp)
            arregladas += 1
        else:
            saltadas += 1
    except Exception:
        saltadas += 1
print("albumes normalizados: %d (saltadas: %d)" % (arregladas, saltadas))

total = sum(1 for dp, _, fs in os.walk(ROOT) for f in fs if f.lower().endswith(".mp3"))
print("mp3 en biblioteca ahora: %d" % total)
