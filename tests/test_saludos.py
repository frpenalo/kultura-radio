# python3 tests/test_saludos.py servicios. No manda mensajes ni toca el aire.
import importlib.util, json, os, sys, tempfile
from datetime import datetime
from zoneinfo import ZoneInfo
s = importlib.util.spec_from_file_location("vw", sys.argv[1] + "/voz_whatsapp.py"); vw = importlib.util.module_from_spec(s); s.loader.exec_module(vw)
T = tempfile.mkdtemp(); vw.COLA_AIRE, vw.SAY = T + "/cola.json", T + "/say.txt"
logs, avisos = [], []
vw._h.update(log=logs.append, E={}); vw._avisar_turno = avisos.append
t = lambda dia, h, m=0: datetime(2026, 12, dia, h, m, tzinfo=ZoneInfo("America/New_York")).timestamp()
def cola(*ps, ultimo=0):
    avisos.clear()
    if os.path.exists(vw.SAY): os.remove(vw.SAY)
    for n, (tel, ts) in enumerate(ps): open(T + "/%d.mp3" % n, "w").close()
    json.dump({"pendientes": [{"archivo": T + "/%d.mp3" % n, "tel": tel, "ts": ts} for n, (tel, ts) in enumerate(ps)], "ultimo": ultimo}, open(vw.COLA_AIRE, "w"))
def corre(ini, fin):
    """Vueltas cada 30 s como el hilo real; el mezclador consume say.txt al instante."""
    r = []
    while ini < fin:
        x = vw.turno_aire(ini)
        if x in ("aviso", "al aire"): r.append((x, datetime.fromtimestamp(ini, ZoneInfo("America/New_York")).strftime("%d %H:%M")))
        if os.path.exists(vw.SAY): os.remove(vw.SAY)
        ini += 30
    return r
W, X = "whatsapp:+19195550101", "whatsapp:+19195550102"
cola((W, t(14, 10))); assert corre(t(14, 10), t(14, 11)) == [("aviso", "14 10:00"), ("al aire", "14 10:03")] and avisos == [W]
cola((W, t(14, 10)), (X, t(14, 10))); assert corre(t(14, 10), t(14, 12)) == [("aviso", "14 10:00"), ("al aire", "14 10:03"), ("aviso", "14 10:15"), ("al aire", "14 10:18")] and avisos == [W, X]
for d, h, m in ((14, 22, 58), (14, 23, 30), (15, 0, 30), (15, 3, 0)):
    cola((W, t(d, h, m))); assert corre(t(d, h, m), t(15, 12)) == [("aviso", "15 07:00"), ("al aire", "15 07:03")], (d, h, m)
cola((W, t(14, 22, 56))); assert corre(t(14, 22, 56), t(15, 9)) == [("aviso", "14 22:56"), ("al aire", "14 22:59")]
cola(("stripe", t(14, 10))); assert corre(t(14, 10), t(14, 11)) == [("al aire", "14 10:00")] and not avisos
cola((W, t(14, 8))); assert vw.turno_aire(t(14, 14, 1)) == "fila vacia"
cola((W, t(14, 8))); assert vw.turno_aire(t(14, 13, 59)) == "aviso"; assert vw.turno_aire(t(14, 14, 2)) == "al aire"
cola((W, t(14, 10))); open(vw.SAY, "w").close(); assert vw.turno_aire(t(14, 10)) == "voz ocupada" and not avisos
cola((W, t(14, 10))); vw.turno_aire(t(14, 10)); open(vw.SAY, "w").close(); assert vw.turno_aire(t(14, 10, 4)) == "voz ocupada"; os.remove(vw.SAY); assert vw.turno_aire(t(14, 10, 5)) == "al aire" and avisos == [W]
assert not any("919" in l for l in logs)
print("saludos: todo bien")
