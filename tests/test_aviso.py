# python3 tests/test_aviso.py servicios. No manda mensajes ni toca datos reales.
import importlib.util, json, sys, tempfile, time
D = sys.argv[1]; T = tempfile.mkdtemp()
def cargar(n):
    s = importlib.util.spec_from_file_location(n, D + "/" + n + ".py"); m = importlib.util.module_from_spec(s); s.loader.exec_module(m); return m
av, an, asi = cargar("aviso"), cargar("anuncios"), cargar("asistente")
enviados, logs, falla = [], [], [0]
def api(E, ruta, datos=None):
    if datos is None: return {"status": "delivered"}
    if falla[0]: falla[0] -= 1; raise OSError("x")
    enviados.append((datos["To"], json.loads(datos["ContentVariables"]))); return {"sid": "SM1"}
av._api = api; av.ESPERAS = (0, 0, 0); av.REVISAR_S = 0; av.ENV = T + "/env"
open(av.ENV, "w").write("# x\nOTRA=1\n")
an.DIR, an.INICIOS, an.PAGOS, an.CUNAS = T, T + "/i", T + "/p", T + "/cunas"
an.init(log=logs.append, E={}, avisar=av.avisar)
asi.CANCIONES = T + "/can"; asi.CONTACTOS = T + "/con"; asi.init(log=logs.append, E={}, indice=lambda f: None, avisar=av.avisar)
pedido = dict(plan="radio", rubro="restaurante", negocio="Taquería\nÑandú", contacto="919 555 0100", acepta=True)
espera = lambda: time.sleep(.3)
cod, r = an.inicio(pedido); espera(); assert cod == 200 and not enviados and "sin configurar" in logs[-1], logs
open(av.ENV, "w").write("KR_WA_AVISO_SID=HX1\nKR_WA_AVISOS=+19195550199\n")
falla[0] = 2; cod, r = an.inicio(pedido); espera(); assert len(enviados) == 1, logs
assert enviados[0] == ("whatsapp:+19195550199", {"1": "un anunciante empezó un plan y todavía no ha pagado", "2": "Taquería Ñandú", "3": "919 555 0100", "4": "Radio $49 · Restaurante, taquería o panadería"}), enviados
an.pago({"client_reference_id": r["ref"], "id": "cs_x", "amount_total": 4900, "customer_details": {"name": "Ana", "email": "a@a.co"}}); espera()
assert enviados[1][1]["2"] == "Taquería Ñandú" and "$49.00" in enviados[1][1]["4"]
cod, _ = an.datos_cuna(dict(s="cs_test_" + "a" * 20, pronunciacion="Taquería", mensaje="Ven a comer", donde="Raleigh", como_buscan="9195550100", tono="alegre", voz="mujer")); espera()
assert cod == 200 and enviados[2][1]["4"] == "Ven a comer"
asi._accion("whatsapp:+19195550111", "anuncio", "lead", {"negocio": "Salón Luz"}, "quiero\nanunciarme"); espera()
assert enviados[3][1]["2"] == "Salón Luz" and enviados[3][1]["3"] == "WhatsApp +19195550111" and enviados[3][1]["4"] == "quiero anunciarme"
asi._accion("whatsapp:+19195550111", "habla", "idea", {"idea": "x"}, "x"); espera(); assert len(enviados) == 4
av.avisar(logs.append, "a", "", None, "x" * 900); espera(); assert enviados[4][1]["2"] == "-" and len(enviados[4][1]["4"]) == 200
for _ in range(80): av.avisar(logs.append, "x", "x", "x", "x")
espera(); assert len(enviados) <= 60 and any("tope" in l for l in logs)
assert not any("919" in l or "Taquer" in l or "Luz" in l for l in logs)
print("avisos: todo bien,", len(enviados), "mensajes simulados")
