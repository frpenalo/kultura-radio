#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# Cuarta pasada: los huerfanos que ni el catalogo ni el titulo resolvieron se
# identifican por HUELLA DE AUDIO (fpcalc + AcoustID/MusicBrainz). Esta corrida
# solo consulta: escribe propuestas en state/retag/acoustid.jsonl y no toca
# ninguna etiqueta. Uso: kultura_acoustid.py [limite]
import json, subprocess, sys, time, urllib.parse, urllib.request
from mutagen.easyid3 import EasyID3

E = dict(l.strip().split("=", 1) for l in open("/opt/subwave/.env") if "=" in l and not l.startswith("#"))
DIR = "/opt/subwave/state/retag"
SALIDA = DIR + "/acoustid.jsonl"
SCORE_MIN = 0.80

def pendientes():
    for l in open(DIR + "/reconfirmados.jsonl", encoding="utf-8"):
        x = json.loads(l)
        if not x["estado"].startswith("resuelto"):
            yield x

def etiquetas(path):
    try:
        t = EasyID3(path)
        return {k: (t.get(k) or [""])[0] for k in ("title", "artist", "album")}
    except Exception:
        return {}

def huella(path):
    r = subprocess.run(["fpcalc", "-json", "-length", "120", path], capture_output=True, text=True, timeout=60)
    d = json.loads(r.stdout)
    return int(d["duration"]), d["fingerprint"]

def consulta(dur, fp):
    body = urllib.parse.urlencode({"client": E["ACOUSTID_KEY"], "meta": "recordings releasegroups",
                                   "duration": dur, "fingerprint": fp}).encode()
    req = urllib.request.Request("https://api.acoustid.org/v2/lookup", data=body,
                                 headers={"User-Agent": "KulturaRadio/1.0"})
    return json.load(urllib.request.urlopen(req, timeout=30))

def mejor(d):
    """(score, titulo, artista, album) del mejor resultado con grabacion, o None."""
    for r in sorted(d.get("results", []), key=lambda r: -r.get("score", 0)):
        if r.get("score", 0) < SCORE_MIN:
            break
        for rec in r.get("recordings") or []:
            if rec.get("title") and rec.get("artists"):
                artista = "".join(a["name"] + (a.get("joinphrase") or "") for a in rec["artists"])
                album = ((rec.get("releasegroups") or [{}])[0]).get("title", "")
                return round(r["score"], 3), rec["title"], artista, album
    return None

def main():
    limite = int(sys.argv[1]) if len(sys.argv) > 1 else 10 ** 6
    hechos = set()
    try:
        hechos = {json.loads(l)["path"] for l in open(SALIDA, encoding="utf-8")}
    except FileNotFoundError:
        pass
    out = open(SALIDA, "a", encoding="utf-8")
    n = encontradas = 0
    for x in pendientes():
        if x["path"] in hechos:
            continue
        if n >= limite:
            break
        n += 1
        fila = {"path": x["path"], "antes": etiquetas(x["path"])}
        try:
            dur, fp = huella(x["path"])
            m = mejor(consulta(dur, fp))
            if m:
                encontradas += 1
                fila.update(estado="propuesta", score=m[0], titulo=m[1], artista=m[2], album=m[3])
            else:
                fila["estado"] = "sin-coincidencia"
        except Exception as e:
            fila.update(estado="error", error=repr(e)[:200])
        out.write(json.dumps(fila, ensure_ascii=False) + "\n")
        out.flush()
        time.sleep(0.4)
    print("consultadas %d, con coincidencia %d" % (n, encontradas))

if __name__ == "__main__":
    main()
