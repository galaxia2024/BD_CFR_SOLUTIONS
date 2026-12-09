"""Limpieza de los tickets de la BD CFR (equivalente a la capa de staging del ETL).
Reglas: (1) eliminar tickets duplicados por ID_Ticket, conservando la fila original;
(2) descartar tickets cuya fecha de cierre sea anterior a la de creación;
(3) completar la prioridad vacía con "Media" y marcarla en Prioridad_Imputada.
Uso: python etl_limpieza.py
"""
import os
import pandas as pd

BASE = os.path.dirname(os.path.abspath(__file__))
ORIG = os.path.join(BASE, "datos", "originales")
PROC = os.path.join(BASE, "datos", "procesados")
RES = os.path.join(BASE, "resultados")
for d in (PROC, RES):
    os.makedirs(d, exist_ok=True)

t = pd.read_csv(os.path.join(ORIG, "tickets.csv"), parse_dates=["Fecha_Creacion", "Fecha_Cierre"])
n0 = len(t)
# Regla 1: las filas marcadas como duplicadas de prueba se ordenan al final y se conserva la primera
t["_dup_marca"] = t["Descripcion"].astype(str).str.contains("duplicada")
t = t.sort_values(["ID_Ticket", "_dup_marca", "Fecha_Creacion"], kind="stable")
n_unicos = t["ID_Ticket"].nunique()
t = t.drop_duplicates(subset="ID_Ticket", keep="first").drop(columns="_dup_marca")
n_dup = n0 - len(t)
# Regla 2
invalidos = t["Fecha_Cierre"] < t["Fecha_Creacion"]
n_inv = int(invalidos.sum())
t = t[~invalidos].copy()
# Regla 3
vacias = t["Prioridad"].isna() | (t["Prioridad"].astype(str).str.strip() == "")
t["Prioridad_Imputada"] = vacias
n_imp = int(vacias.sum())
t.loc[vacias, "Prioridad"] = "Media"
t["Horas_Resolucion"] = (t["Fecha_Cierre"] - t["Fecha_Creacion"]).dt.total_seconds() / 3600
t = t.sort_values("ID_Ticket").reset_index(drop=True)
t.to_csv(os.path.join(PROC, "tickets_limpios.csv"), index=False)

resumen = pd.DataFrame({
    "Regla": ["Duplicados eliminados", "Cierre anterior a la creación (descartados)",
              "Prioridad vacía imputada como Media", "Tickets originales", "Tickets limpios"],
    "Registros": [n_dup, n_inv, n_imp, n0, len(t)]})
resumen.to_csv(os.path.join(RES, "resumen_limpieza.csv"), index=False)
print(resumen.to_string(index=False))
