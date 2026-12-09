"""Convierte la BD CFR (Excel) en los CSV de datos/originales, sin datos personales.
Uso (solo la investigadora, con acceso a la BD): python preparar_datos.py BD_CFR_Business_Solutions_corregida.xlsx
No se publican nombres, RUC, direcciones, teléfonos, correos ni género: el paquete conserva solo lo que usa el experimento.
"""
import sys, os, pandas as pd
src = sys.argv[1]
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "datos", "originales")
os.makedirs(OUT, exist_ok=True)
rd = lambda hoja, h=3: pd.read_excel(src, hoja, header=h)

t = rd("Tickets"); t.to_csv(os.path.join(OUT, "tickets.csv"), index=False, encoding="utf-8")

c = rd("Clientes").iloc[:, :11]
c.columns = ["cid","cliente","ruc","Tipo","dir","distrito","ciudad","dpto","pais","Mes_Alta","Mes_Baja"]
c["ID_Cliente"] = c["cid"].str.replace("CLI", "", regex=False).astype(int)
c[["ID_Cliente","Tipo","Mes_Alta","Mes_Baja"]].to_csv(os.path.join(OUT, "clientes.csv"), index=False)

k = rd("Consultores")
k.columns = ["cid","Nombres","Apellidos","Telefono","email","Area","genero","Estado"]
k["ID_Consultor"] = k["cid"].str.replace("CS", "", regex=False).astype(int)
k[["ID_Consultor","Area","Estado"]].to_csv(os.path.join(OUT, "consultores.csv"), index=False)

rd("Modulos").to_csv(os.path.join(OUT, "modulos.csv"), index=False)
p = rd("Proyectos"); p[["ID_Proyecto","Id_Cliente","Fecha_GoLive_Real"]].to_csv(os.path.join(OUT, "proyectos.csv"), index=False)
d = rd("dim_SLA", 0); d.to_csv(os.path.join(OUT, "dim_sla.csv"), index=False)
print("CSV escritos en", OUT)
