"""Contraste preliminar de HE1 y HE2 con los resultados del experimento.
HE1: proporción de tickets inconsistentes que llega al almacén = 0 %.
HE2: mu_d > 0, donde d = (error de la línea base)^2 - (error de la RLM)^2 en los casos de prueba; t pareada unilateral, alfa = 0.05.
HE3 (tiempo del reporte gerencial) requiere medición en la empresa y no se contrasta aquí.
Uso: python contraste_hipotesis.py   (después de experimento.py)
"""
import os
import numpy as np
import pandas as pd
from scipy import stats

BASE = os.path.dirname(os.path.abspath(__file__))
ORIG, PROC, RES = (os.path.join(BASE, p) for p in ("datos/originales", "datos/procesados", "resultados"))
ALFA = 0.05

# ---- HE1 ----
orig = pd.read_csv(os.path.join(ORIG, "tickets.csv"), parse_dates=["Fecha_Creacion", "Fecha_Cierre"])
limp = pd.read_csv(os.path.join(PROC, "tickets_limpios.csv"), parse_dates=["Fecha_Creacion", "Fecha_Cierre"])
def inconsistentes(df, marca=None):
    dup = df.duplicated(subset="ID_Ticket", keep="first")
    fechas = df["Fecha_Cierre"] < df["Fecha_Creacion"]
    vacia = df["Prioridad"].isna()
    if marca is not None:
        vacia = vacia & ~df[marca].fillna(False).astype(bool)   # imputación sin marca
    return int((dup | fechas | vacia).sum())
pct_orig = 100 * inconsistentes(orig) / len(orig)
pct_limp = 100 * inconsistentes(limp, "Prioridad_Imputada") / len(limp)

# ---- HE2 ----
p = pd.read_csv(os.path.join(RES, "predicciones_prueba.csv"))
d = (p["y"] - p["pred_base"]) ** 2 - (p["y"] - p["pred_rlm"]) ** 2
t, p2 = stats.ttest_1samp(d, 0.0)
p_uni = p2 / 2 if t > 0 else 1 - p2 / 2
res = pd.DataFrame([
    ("H1", "Tickets inconsistentes en origen (%)", round(pct_orig, 2)),
    ("H1", "Tickets inconsistentes en el almacén (%)", round(pct_limp, 2)),
    ("H1", "Decisión", "Se rechaza H0" if pct_limp == 0 else "No se rechaza H0"),
    ("H2", "Casos de prueba", len(d)),
    ("H2", "Media de d (tickets^2)", round(float(d.mean()), 4)),
    ("H2", "Estadístico t", round(float(t), 4)),
    ("H2", "Valor p (unilateral)", f"{p_uni:.2e}"),
    ("H2", "Decisión", "Se rechaza H0" if (t > 0 and p_uni < ALFA) else "No se rechaza H0")],
    columns=["Hipótesis", "Indicador", "Valor"])
res.to_csv(os.path.join(RES, "contraste_hipotesis.csv"), index=False)
print(res.to_string(index=False))
