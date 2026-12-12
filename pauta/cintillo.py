#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# Publica el cintillo de patrocinio con fechas: cada anunciante de state/cintillo/anunciantes.json
# sale solo entre "desde" y "hasta" (hora de Raleigh). Escribe pwa/patrocinio.json (web, iPhone y
# Android); conserva su "vacio" y solo reemplaza la lista de patrocinadores. El aviso de actualizar
# ya no va en el cintillo: lo da la app con pwa/actualizar.json.
# Cron: cada hora.  Anunciante: {"id", "nombre", "texto", "logo", "link", "desde", "hasta", "activo"}
import json, os
from datetime import datetime
from zoneinfo import ZoneInfo

ANUNCIANTES = "/opt/subwave/state/cintillo/anunciantes.json"
SALIDAS = ["/opt/subwave/pwa/patrocinio.json"]
CAMPOS = ("id", "nombre", "texto", "logo", "link")


def vigentes(hoy):
    try:
        lista = json.load(open(ANUNCIANTES, encoding="utf-8"))
    except FileNotFoundError:
        return []
    return [{k: a[k] for k in CAMPOS if a.get(k)} for a in lista
            if a.get("activo") and a.get("desde", "") <= hoy <= a.get("hasta", "9999")
            and str(a.get("link", "")).startswith("https://")]


def publicar():
    hoy = datetime.now(ZoneInfo("America/New_York")).strftime("%Y-%m-%d")
    lista = vigentes(hoy)
    for p in SALIDAS:
        d = json.load(open(p, encoding="utf-8"))
        if d.get("patrocinadores") == lista:
            continue
        d["patrocinadores"] = lista
        tmp = p + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False, indent=1)
        os.chmod(tmp, 0o644)
        os.replace(tmp, p)
        print("%s: %d patrocinadores" % (os.path.basename(p), len(lista)))


if __name__ == "__main__":
    publicar()
