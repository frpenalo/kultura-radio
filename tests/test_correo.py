# python3 tests/test_correo.py servicios. No manda correos ni toca datos reales.
import importlib.util, json, os, sys, tempfile, time
D = sys.argv[1]; T = tempfile.mkdtemp()
def cargar(n):
    s = importlib.util.spec_from_file_location(n, D + "/" + n + ".py"); m = importlib.util.module_from_spec(s); s.loader.exec_module(m); return m
co, an = cargar("correo"), cargar("anuncios")
enviados, logs, falla = [], [], [0]
class SMTP:
    def __init__(s, *a, **k): pass
    def __enter__(s): return s
    def __exit__(s, *a): return False
    def login(s, u, c): assert c == "cla=ve $x#"
    def send_message(s, m):
        if falla[0]: falla[0] -= 1; raise OSError("x")
        enviados.append(m)
co.smtplib.SMTP_SSL = SMTP; co.ESPERAS = (0, 0, 0); co.CONF = T + "/c.env"
an.DIR, an.INICIOS, an.PAGOS, an.CUNAS = T, T + "/i", T + "/p", T + "/cunas"
an.init(log=logs.append, E={}, avisar=co.avisar)
pedido = dict(plan="radio", rubro="restaurante", negocio="Taquería\nÑandú", contacto="919 555 0100", acepta=True)
espera = lambda: time.sleep(.3)
cod, r = an.inicio(pedido); espera(); assert cod == 200 and not enviados and "sin configurar" in logs[-1], logs
open(co.CONF, "w").write("CORREO_USUARIO=a@b.co\nCORREO_CLAVE=cla=ve $x#\nCORREO_AVISOS=yo@b.co\n")
falla[0] = 2; cod, r = an.inicio(pedido); espera(); assert len(enviados) == 1, logs
assert enviados[0]["Subject"] == "Anunciante empezó un plan · Taquería Ñandú" and "919 555 0100" in enviados[0].get_content()
an.pago({"client_reference_id": r["ref"], "id": "cs_x", "amount_total": 4900, "customer_details": {"name": "Ana", "email": "a@a.co"}}); espera()
assert "$49.00" in enviados[1].get_content() and "Taquería" in enviados[1]["Subject"]
cod, _ = an.datos_cuna(dict(s="cs_test_" + "a" * 20, pronunciacion="Taquería", mensaje="Ven a comer", donde="Raleigh", como_buscan="9195550100", tono="alegre", voz="mujer")); espera()
assert cod == 200 and "Ven a comer" in enviados[2].get_content()
assert an.pago({"client_reference_id": "", "customer_details": None}).startswith("ignorado"); assert len(enviados) == 3
co.avisar(logs.append, "a\r\nBcc: x@x.co", []); espera(); assert enviados[3]["Bcc"] is None
for _ in range(80): co.avisar(logs.append, "x", [])
espera(); assert len(enviados) <= 60 and "tope" in logs[-1] or any("tope" in l for l in logs)
assert not any("919" in l or "Taquer" in l for l in logs)
print("correo: todo bien,", len(enviados), "correos simulados")
