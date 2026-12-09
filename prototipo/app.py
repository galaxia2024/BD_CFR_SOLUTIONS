"""Prototipo web de verificación (Flask). Replica las medidas principales del informe de Power BI
(proyección de tickets, semáforo del SLA y registro de ejecuciones) con los archivos del experimento.
Uso: python prototipo/app.py   y abrir http://127.0.0.1:5000
"""
import os
import numpy as np
import pandas as pd
from flask import Flask, jsonify, request, send_from_directory

VERSION = "1.0.0"
RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TIPOS = {1: "Contrato", 2: "Bolsa de horas", 3: "Cotización"}
PRIORIDADES = ["Alta", "Media", "Baja"]
MSG_INSUFICIENTE = "Error: Data histórica insuficiente"


def cargar(raiz):
    p = lambda *r: os.path.join(raiz, *r)
    ds = pd.read_csv(p("datos", "procesados", "dataset_modulo_mes.csv"))
    ej = pd.read_csv(p("resultados", "registro_ejecuciones.csv")).iloc[-1]
    tk = pd.read_csv(p("datos", "procesados", "tickets_limpios.csv"), parse_dates=["Fecha_Creacion", "Fecha_Cierre"])
    cli = pd.read_csv(p("datos", "originales", "clientes.csv"))
    sla = pd.read_csv(p("datos", "originales", "dim_sla.csv"))
    limp = pd.read_csv(p("resultados", "resumen_limpieza.csv"))
    tk = tk.merge(cli[["ID_Cliente", "Tipo"]], on="ID_Cliente", how="left")
    tk["TipoNombre"] = tk["Tipo"].map(TIPOS)
    plazos = {(r.Tipo_Contrato, r.Prioridad): int(r.Horas_Limite) for r in sla.itertuples()}
    tk["Plazo"] = [plazos[(a, b)] for a, b in zip(tk["TipoNombre"], tk["Prioridad"])]
    tk["Semaforo"] = [_semaforo(e, h, pz) for e, h, pz in zip(tk["Estado"], tk["Horas_Resolucion"], tk["Plazo"])]
    betas = [float(ej[f"beta{i}"]) for i in range(4)]
    ds["estimado"] = betas[0] + betas[1] * ds["x1"] + betas[2] * ds["x2"] + betas[3] * ds["x3"]
    return dict(ds=ds, ej=ej, tk=tk, sla=sla, limp=limp, betas=betas)


def _semaforo(estado, horas, plazo):
    if estado == "Cerrado por abandono":
        return "Rojo"
    if pd.isna(horas):
        return "Sin cierre"
    p = horas / plazo
    return "Verde" if p < 0.7 else ("Ámbar" if p <= 1 else "Rojo")


def crear_app(raiz=RAIZ):
    D = cargar(raiz)
    app = Flask(__name__, static_folder=os.path.join(os.path.dirname(os.path.abspath(__file__)), "static"))
    periodos = sorted(D["ds"]["periodo"].unique())
    error = lambda msg, code: (jsonify(error=msg), code)

    @app.route("/")
    def index():
        return send_from_directory(app.static_folder, "index.html")

    @app.route("/api/modulos")
    def modulos():
        m = D["ds"].drop_duplicates("id_modulo")[["id_modulo", "modulo", "x3"]].sort_values("id_modulo")
        return jsonify(modulos=[dict(id=int(r.id_modulo), nombre=r.modulo, peso=int(r.x3)) for r in m.itertuples()],
                       periodos=periodos, version=VERSION)

    @app.route("/api/proyeccion")
    def proyeccion():
        mod, desde, hasta = (request.args.get(k) for k in ("modulo", "desde", "hasta"))
        if not (mod and desde and hasta):
            return error("Error: Parámetros incompletos", 400)
        if not mod.isdigit() or int(mod) not in set(D["ds"]["id_modulo"]):
            return error("Error: Módulo inexistente", 404)
        if desde not in periodos or hasta not in periodos:
            return error("Error: Periodo fuera del historial", 400)
        if desde > hasta:
            return error("Error: Rango invertido", 400)
        d = D["ds"]
        d = d[(d["id_modulo"] == int(mod)) & (d["periodo"] >= desde) & (d["periodo"] <= hasta)].sort_values("t")
        if len(d) < 3:
            return error(MSG_INSUFICIENTE, 422)
        e = d["y"] - d["estimado"]
        b = D["betas"]
        return jsonify(
            modulo=d["modulo"].iloc[0],
            filas=[dict(periodo=r.periodo, real=int(r.y), estimado=round(float(r.estimado), 2)) for r in d.itertuples()],
            real_total=int(d["y"].sum()), estimado_total=round(float(d["estimado"].sum()), 2),
            rmse=round(float(np.sqrt((e ** 2).mean())), 4), mae=round(float(e.abs().mean()), 4),
            ecuacion=f"Ŷ = {b[0]:.4f} {'+' if b[1] >= 0 else '−'} {abs(b[1]):.4f}·X₁ {'+' if b[2] >= 0 else '−'} {abs(b[2]):.4f}·X₂ "
                     f"{'+' if b[3] >= 0 else '−'} {abs(b[3]):.4f}·X₃ (ejecución vigente)")

    @app.route("/api/sla")
    def sla():
        tipo = request.args.get("tipo", "Contrato")
        prio = request.args.get("prioridad", "Todas")
        if tipo not in TIPOS.values() or prio not in PRIORIDADES + ["Todas"]:
            return error("Error: Tipo de contrato o prioridad inexistente", 400)
        t = D["tk"][D["tk"]["TipoNombre"] == tipo]
        if prio != "Todas":
            t = t[t["Prioridad"] == prio]
        c = t[t["Semaforo"] != "Sin cierre"]
        n = c["Semaforo"].value_counts()
        verde, ambar, rojo = (int(n.get(k, 0)) for k in ("Verde", "Ámbar", "Rojo"))
        total = verde + ambar + rojo
        ult = c.sort_values("Fecha_Creacion", ascending=False).head(15)
        plazo = int(D["sla"].loc[D["sla"]["Tipo_Contrato"] == tipo, "Horas_Limite"].iloc[0])
        return jsonify(tipo=tipo, prioridad=prio, plazo_horas=plazo, clasificados=total, verde=verde, ambar=ambar, rojo=rojo,
                       sin_cierre=int((t["Semaforo"] == "Sin cierre").sum()),
                       cumplimiento=round(100 * (verde + ambar) / total, 2) if total else 0.0,
                       ultimos=[dict(ticket=int(r.ID_Ticket), creacion=f"{r.Fecha_Creacion:%Y-%m-%d %H:%M}", prioridad=r.Prioridad,
                                     horas=round(float(r.Horas_Resolucion), 1), semaforo=r.Semaforo) for r in ult.itertuples()])

    @app.route("/api/ejecuciones")
    def ejecuciones():
        e, b = D["ej"], D["betas"]
        return jsonify(
            ejecuciones=[dict(id=e["id_ejecucion"], marca_tiempo=str(e["marca_tiempo"]), algoritmo=str(e["version_algoritmo"]),
                              datos=str(e["datos"]), semilla=int(e["semilla"]), particion=str(e["particion"]), sha=str(e["sha256_dataset"]))],
            coeficientes=dict(b0=b[0], b1=b[1], b2=b[2], b3=b[3]),
            carga=[dict(regla=r.Regla, registros=int(r.Registros)) for r in D["limp"].itertuples()])

    return app


if __name__ == "__main__":
    crear_app().run(host="127.0.0.1", port=5000)
