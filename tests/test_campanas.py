# python3 tests/test_campanas.py servicios. Usa una carpeta temporal, no toca los conteos reales.
import os, sys, tempfile, json
os.environ["KR_OYENTES"] = tempfile.mkdtemp(); sys.path.insert(0, sys.argv[1]); import oyentes as o
oid = lambda n: "persona%017d" % n
def abre(n, ip, c="fb-une", eq=0, ev="inicio"): return o.aviso({"id": oid(n), "p": "web", "ev": ev, "eq": eq, "o": c}, ip)
fila = lambda c="fb-une": next((x for x in o.campanas()["campanas"] if x["codigo"] == c), None)
for n in (1, 2, 3): assert abre(n, "10.0.0.1")
assert fila()["oyentes"] == 1, fila()
abre(1, "10.0.0.1", ev="sigue"); abre(1, "10.0.0.1"); assert fila()["oyentes"] == 1
abre(4, "10.0.0.2"); assert fila()["oyentes"] == 2
abre(5, "10.0.0.1", c="fb-parranda"); assert fila("fb-parranda")["oyentes"] == 1 and fila()["oyentes"] == 2
abre(6, "10.0.0.3", eq=1); assert fila()["oyentes"] == 2
abre(7, "10.0.0.4", c=""); assert fila()["oyentes"] == 2
real = o._fecha; o._fecha = lambda ts=None: real() if ts else "2099-01-01"
abre(8, "10.0.0.1"); o._fecha = real; assert fila()["oyentes"] == 3, "otro dia cuenta otra vez"
assert o.visita({"c": "fb-une", "ev": "visita"}, "10.0.0.1") and o.visita({"c": "fb-une", "ev": "visita"}, "10.0.0.1"); assert fila()["visita"] == 1
for n in range(60): o.visita({"c": "c%d" % n, "ev": "visita"}, "10.0.0.9")
assert sum(x["visita"] for x in o.campanas()["campanas"]) == 51
o._origenes[oid(9)] = ["fb-une", 1797000000]; assert fila()["oyentes"] == 3   # formato viejo, sin escuchar en los ultimos 30 dias
assert len(o._dia["personas"]) == 7, "las personas del dia no cambian"
assert "10.0.0." not in "".join(open(os.path.join(r, f)).read() for r, _, fs in os.walk(os.environ["KR_OYENTES"]) for f in fs)
print("campanas: todo bien")
