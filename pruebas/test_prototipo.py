"""Pruebas automatizadas del prototipo (PU: unitarias, PR: regresión, PE: extremo a extremo).
Los identificadores corresponden a la matriz de pruebas (Tabla 42). Uso: python -m pytest pruebas
Las pruebas PE requieren Playwright y Chromium: pip install playwright && playwright install chromium
"""
import os
import sys
import statistics
import threading
import time

import numpy as np
import pandas as pd

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(RAIZ, "prototipo"))
from app import crear_app  # noqa: E402

APP = crear_app(RAIZ)
CLI = APP.test_client()
MSG_INSUF = "Error: Data histórica insuficiente"
MSG_CAIDO = "Error: Servidor de datos no accesible"
FE = "Localización - Facturación electrónica"


def aprox(a, b, tol):
    return abs(a - b) <= tol


def csv(*ruta):
    return pd.read_csv(os.path.join(RAIZ, *ruta))


def id_modulo(nombre):
    m = CLI.get("/api/modulos").get_json()["modulos"]
    return [x["id"] for x in m if x["nombre"] == nombre][0]


def proyectar(modulo, desde, hasta):
    return CLI.get(f"/api/proyeccion?modulo={modulo}&desde={desde}&hasta={hasta}")


# ------------------------------------------------------------------ Unitarias
def test_PU_01_modulos_y_periodos():
    r = CLI.get("/api/modulos").get_json()
    assert len(r["modulos"]) == 19 and len(r["periodos"]) == 36
    assert r["periodos"][0] == "2023-10" and r["periodos"][-1] == "2026-09"


def test_PU_02_estimaciones_facturacion():
    esp = csv("resultados", "predicciones_prueba.csv")
    esp = esp[esp["modulo"] == FE].sort_values("t")["pred_rlm"].tolist()
    filas = proyectar(id_modulo(FE), "2026-03", "2026-09").get_json()["filas"]
    assert len(filas) == 7
    assert all(aprox(f["estimado"], e, 0.02) for f, e in zip(filas, esp))


def test_PU_03_rmse_agregado_prueba():
    err = []
    for m in CLI.get("/api/modulos").get_json()["modulos"]:
        for f in proyectar(m["id"], "2026-03", "2026-09").get_json()["filas"]:
            err.append(f["real"] - f["estimado"])
    assert len(err) == 133
    assert aprox(float(np.sqrt(np.mean(np.square(err)))), 2.7431, 0.001)


def test_PU_04_data_historica_insuficiente():
    for desde, hasta in [("2026-09", "2026-09"), ("2026-08", "2026-09")]:
        r = proyectar(18, desde, hasta)
        assert r.status_code == 422 and r.get_json()["error"] == MSG_INSUF


def test_PU_05_parametros_invalidos():
    assert CLI.get("/api/proyeccion?modulo=18").status_code == 400
    assert CLI.get("/api/proyeccion?modulo=999&desde=2026-03&hasta=2026-09").status_code == 404
    assert CLI.get("/api/proyeccion?modulo=18&desde=2026-09&hasta=2026-03").status_code == 400
    assert CLI.get("/api/proyeccion?modulo=18&desde=2020-01&hasta=2026-03").status_code == 400


def test_PU_06_semaforo_suma_total():
    esperado = {"Contrato": 1420, "Bolsa de horas": 72, "Cotización": 1435}
    for tipo, total in esperado.items():
        s = CLI.get(f"/api/sla?tipo={tipo}&prioridad=Todas").get_json()
        assert s["verde"] + s["ambar"] + s["rojo"] == s["clasificados"] == total


def test_PU_07_clasificacion_por_plazo():
    s = CLI.get("/api/sla?tipo=Contrato&prioridad=Todas").get_json()
    assert (s["verde"], s["ambar"], s["rojo"], s["plazo_horas"]) == (92, 38, 1290, 24)
    total = sum(CLI.get(f"/api/sla?tipo={t}").get_json()["clasificados"] for t in ("Contrato", "Bolsa de horas", "Cotización"))
    assert total == 2927
    tk = csv("datos", "procesados", "tickets_limpios.csv")
    assert int((tk["Estado"] == "Cerrado por abandono").sum()) == 259   # los abandonos se cuentan en rojo
    for fila in s["ultimos"]:
        h = fila["horas"] / 24
        if fila["semaforo"] == "Verde":
            assert h < 0.7
        elif fila["semaforo"] == "Ámbar":
            assert 0.7 <= h <= 1


def test_PU_08_tipo_o_prioridad_inexistente():
    assert CLI.get("/api/sla?tipo=Inexistente").status_code == 400
    assert CLI.get("/api/sla?tipo=Contrato&prioridad=Urgente").status_code == 400


def test_PU_09_ejecuciones():
    r = CLI.get("/api/ejecuciones").get_json()
    assert aprox(r["coeficientes"]["b3"], 0.1759, 0.00005)
    dup = [x for x in r["carga"] if x["regla"] == "Duplicados eliminados"][0]["registros"]
    assert dup == 20


def test_PU_10_tiempo_de_servidor():
    urls = [f"/api/proyeccion?modulo=18&desde=2023-10&hasta=2026-09", "/api/sla?tipo=Contrato", "/api/ejecuciones"]
    for u in urls:
        t = []
        for _ in range(50):
            t0 = time.perf_counter()
            CLI.get(u)
            t.append((time.perf_counter() - t0) * 1000)
        assert statistics.median(t) < 20


# ------------------------------------------------------------------ Regresión
def _ajustar():
    d = csv("datos", "procesados", "dataset_modulo_mes.csv")
    tr = d[d["t"] <= 29]
    X = np.column_stack([np.ones(len(tr)), tr[["x1", "x2", "x3"]].values.astype(float)])
    b, *_ = np.linalg.lstsq(X, tr["y"].values.astype(float), rcond=None)
    return d, tr, b


def test_PR_01_limpieza():
    o = csv("datos", "originales", "tickets.csv")
    l = csv("datos", "procesados", "tickets_limpios.csv")
    assert len(o) == 3400 and o["ID_Ticket"].nunique() == 3380 and len(l) == 3380


def test_PR_02_conjunto_modulo_mes():
    d = csv("datos", "procesados", "dataset_modulo_mes.csv")
    assert len(d) == 684 and (d["t"] <= 29).sum() == 551 and (d["t"] >= 30).sum() == 133


def test_PR_03_reajuste_mco():
    _, _, b = _ajustar()
    assert all(aprox(x, e, 0.00005) for x, e in zip(b, (-3.2087, 0.5857, -0.0934, 0.1759)))


def test_PR_04_metricas():
    m = csv("resultados", "metricas.csv").set_index("modelo")
    rlm = m.loc["B. Regresión lineal múltiple"]
    base = m.loc["Línea base (promedio por módulo)"]
    assert aprox(rlm["rmse_prueba"], 2.7431, 0.00005) and aprox(rlm["mae_prueba"], 2.2312, 0.00005)
    assert aprox(base["rmse_prueba"], 3.7097, 0.00005)


def test_PR_05_contraste_HE2():
    c = csv("resultados", "contraste_hipotesis.csv")
    p = float(c[(c["Hipótesis"] == "H2") & (c["Indicador"] == "Valor p (unilateral)")]["Valor"].iloc[0])
    t = float(c[(c["Hipótesis"] == "H2") & (c["Indicador"] == "Estadístico t")]["Valor"].iloc[0])
    assert p < 0.001 and aprox(t, 5.115, 0.01)


def test_PR_06_vif():
    v = csv("resultados", "vif.csv")
    assert float(v["vif"].max()) < 5


# ------------------------------------------------------------------ Extremo a extremo (Playwright)
_E2E = {}


def _servidor():
    if "url" not in _E2E:
        from werkzeug.serving import make_server
        srv = make_server("127.0.0.1", 0, APP, threaded=True)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        _E2E["url"] = f"http://127.0.0.1:{srv.server_port}"
    return _E2E["url"]


def _pagina():
    from playwright.sync_api import sync_playwright
    if "pw" not in _E2E:
        _E2E["pw"] = sync_playwright().start()
        _E2E["br"] = _E2E["pw"].chromium.launch()
    return _E2E["br"].new_page()


def _abrir(pg):
    pg.goto(_servidor())
    pg.wait_for_selector("#p1-tabla tbody tr")


def _consultar_fe(pg, desde, hasta):
    pg.select_option("#p1-desde", desde)
    pg.select_option("#p1-hasta", hasta)
    pg.click("#p1-consultar")


def test_PE_01_proyeccion_facturacion():
    pg = _pagina(); _abrir(pg)
    _consultar_fe(pg, "2026-03", "2026-09")
    pg.wait_for_function("document.querySelectorAll('#p1-tabla tbody tr').length === 7")
    filas = pg.locator("#p1-tabla tbody tr")
    assert filas.count() == 7
    assert filas.nth(0).locator("td").nth(2).inner_text() == "7.53"
    assert pg.inner_text("#p1-real") == "50"
    pg.close()


def test_PE_02_interacciones_duplicadas():
    pg = _pagina(); _abrir(pg)
    llamadas = []
    liberar = threading.Event()
    def retener(route):
        llamadas.append(1)
        liberar.wait(5)
        route.continue_()
    pg.route("**/api/proyeccion*", retener)
    _consultar_fe(pg, "2026-03", "2026-09")
    assert pg.locator("#p1-consultar").is_disabled()
    pg.evaluate("document.getElementById('p1-consultar').click(); document.getElementById('p1-consultar').click()")
    time.sleep(0.3)
    assert len(llamadas) == 1
    liberar.set()
    pg.wait_for_function("!document.getElementById('p1-consultar').disabled")
    pg.close()


def test_PE_03_servidor_no_accesible():
    for modo in ("500", "abortar"):
        pg = _pagina(); _abrir(pg)
        antes = pg.locator("#p1-tabla tbody tr").count()
        assert antes == 36
        if modo == "500":
            pg.route("**/api/proyeccion*", lambda r: r.fulfill(status=500, body="error"))
        else:
            pg.route("**/api/proyeccion*", lambda r: r.abort())
        pg.click("#p1-consultar")
        pg.wait_for_selector("#mensaje-error:not(.oculto)")
        assert pg.inner_text("#mensaje-error") == MSG_CAIDO
        assert pg.locator("#p1-tabla tbody tr").count() == 36
        pg.close()


def test_PE_04_data_historica_insuficiente():
    pg = _pagina(); _abrir(pg)
    _consultar_fe(pg, "2026-08", "2026-09")
    pg.wait_for_selector("#mensaje-error:not(.oculto)")
    assert pg.inner_text("#mensaje-error") == MSG_INSUF
    pg.close()


def test_PE_05_sla_contrato_alta():
    pg = _pagina(); _abrir(pg)
    pg.click("#tab-p2")
    pg.select_option("#p2-tipo", "Contrato"); pg.select_option("#p2-prioridad", "Alta")
    pg.click("#p2-consultar")
    pg.wait_for_function("document.getElementById('p2-total').textContent === '307'")
    assert pg.locator("#p2-tabla tbody tr").count() == 15
    import re
    assert re.fullmatch(r"\d+\.\d{2} %", pg.inner_text("#p2-cumpl"))
    pg.close()


def test_PE_06_ejecuciones_y_cargas():
    pg = _pagina(); _abrir(pg)
    pg.click("#tab-p3")
    pg.wait_for_selector("#p3-carga tbody tr")
    texto = pg.inner_text("#p3-carga")
    assert "20" in texto and "3,400" in texto and "3,380" in texto
    assert "BD CFR" in pg.inner_text("#p3-ejecuciones")
    pg.close()
