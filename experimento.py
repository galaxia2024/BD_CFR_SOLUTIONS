"""Experimento comparativo: línea base, regresión lineal simple (A), múltiple (B) y Ridge (C).
Implementa MCO y Ridge con NumPy, sin bibliotecas de caja negra (ver PROTOCOLO.md).
Uso: python experimento.py   (después de etl_limpieza.py)
"""
import os, time, json, hashlib, platform, datetime
import numpy as np
import pandas as pd
from scipy import stats

VERSION = "1.0.0"
SEMILLA = 2026
BASE = os.path.dirname(os.path.abspath(__file__))
ORIG = os.path.join(BASE, "datos", "originales")
PROC = os.path.join(BASE, "datos", "procesados")
RES = os.path.join(BASE, "resultados")
os.makedirs(RES, exist_ok=True)

# ---------- 1. Construcción del conjunto módulo-mes ----------
tk = pd.read_csv(os.path.join(PROC, "tickets_limpios.csv"), parse_dates=["Fecha_Creacion"])
mod = pd.read_csv(os.path.join(ORIG, "modulos.csv"))
cli = pd.read_csv(os.path.join(ORIG, "clientes.csv"))
pry = pd.read_csv(os.path.join(ORIG, "proyectos.csv"), parse_dates=["Fecha_GoLive_Real"])

meses = pd.period_range("2023-10", "2026-09", freq="M")
tk["periodo"] = tk["Fecha_Creacion"].dt.to_period("M")
conteo = tk.groupby(["periodo", "ID_Modulo"]).size()

x1, x2 = [], []
for pm in meses:
    ym = pm.year * 100 + pm.month
    act = cli[cli["Tipo"].isin([1, 2]) & (cli["Mes_Alta"] <= ym) & (cli["Mes_Baja"].isna() | (cli["Mes_Baja"] >= ym))]
    x1.append(len(act))
    x2.append(int((pry["Fecha_GoLive_Real"].dt.to_period("M") == pm - 1).sum()))

filas = []
for i, pm in enumerate(meses):
    for _, m in mod.iterrows():
        filas.append(dict(t=i + 1, periodo=str(pm), id_modulo=int(m["ID_Modulo"]), modulo=m["Modulo"],
                          y=int(conteo.get((pm, m["ID_Modulo"]), 0)), x1=x1[i], x2=x2[i], x3=int(m["Peso_Productividad"])))
D = pd.DataFrame(filas)
dataset_path = os.path.join(PROC, "dataset_modulo_mes.csv")
D.to_csv(dataset_path, index=False)
tr, te = D[D["t"] <= 29], D[D["t"] >= 30]
print(f"Casos módulo-mes: {len(D)} (entrenamiento {len(tr)}, prueba {len(te)})")

# ---------- 2. Núcleo matemático ----------
def ols_fit(X, y):
    """Mínimos cuadrados ordinarios: resuelve (X'X) b = X'y con intercepto."""
    Xd = np.column_stack([np.ones(len(X)), X])
    beta, *_ = np.linalg.lstsq(Xd, y, rcond=None)
    return beta

def ols_predict(beta, X):
    return beta[0] + X @ beta[1:]

def ridge_fit(X, y, lam, mu, sd):
    """Ridge sobre X estandarizado; el intercepto no se penaliza."""
    Z = (X - mu) / sd
    ym = y.mean()
    p = Z.shape[1]
    b = np.linalg.solve(Z.T @ Z + lam * np.eye(p), Z.T @ (y - ym))
    return np.concatenate([[ym], b])

def ridge_predict(par, X, mu, sd):
    return par[0] + ((X - mu) / sd) @ par[1:]

rmse = lambda a, b: float(np.sqrt(np.mean((a - b) ** 2)))
mae = lambda a, b: float(np.mean(np.abs(a - b)))
cols = ["x1", "x2", "x3"]
ytr, yte = tr["y"].values.astype(float), te["y"].values.astype(float)
Xtr, Xte = tr[cols].values.astype(float), te[cols].values.astype(float)
sst = float(((ytr - ytr.mean()) ** 2).sum()); n = len(ytr)
r2aj = lambda sse, k: 1 - (sse / (n - k - 1)) / (sst / (n - 1))

# ---------- 3. Modelos ----------
modelos = {}
# Línea base: promedio del módulo en el entrenamiento
prom = tr.groupby("id_modulo")["y"].mean()
p_ent, p_pru = tr["id_modulo"].map(prom).values, te["id_modulo"].map(prom).values
modelos["Línea base (promedio por módulo)"] = (p_ent, p_pru, 19)
# A. Regresión lineal simple sobre el índice del mes
bA = ols_fit(tr[["t"]].values.astype(float), ytr)
modelos["A. Regresión lineal simple"] = (ols_predict(bA, tr[["t"]].values.astype(float)),
                                         ols_predict(bA, te[["t"]].values.astype(float)), 1)
# B. Regresión lineal múltiple
bB = ols_fit(Xtr, ytr)
modelos["B. Regresión lineal múltiple"] = (ols_predict(bB, Xtr), ols_predict(bB, Xte), 3)
# C. Ridge: λ con validación de origen móvil (4 bloques de 3 meses, meses 18 a 29)
lams = [0.01, 0.1, 1, 3, 10, 30, 100, 300, 1000]
cv = {}
for lam in lams:
    errs = []
    for a, b in [(18, 20), (21, 23), (24, 26), (27, 29)]:
        ent, val = D[D["t"] < a], D[(D["t"] >= a) & (D["t"] <= b)]
        X = ent[cols].values.astype(float); mu = X.mean(0); sd = X.std(0); sd[sd == 0] = 1
        par = ridge_fit(X, ent["y"].values.astype(float), lam, mu, sd)
        errs.append((val["y"].values - ridge_predict(par, val[cols].values.astype(float), mu, sd)) ** 2)
    cv[lam] = float(np.sqrt(np.concatenate(errs).mean()))
lam_opt = min(cv, key=cv.get)
mu, sd = Xtr.mean(0), Xtr.std(0)
bC = ridge_fit(Xtr, ytr, lam_opt, mu, sd)
modelos[f"C. Regresión Ridge (λ = {lam_opt})"] = (ridge_predict(bC, Xtr, mu, sd), ridge_predict(bC, Xte, mu, sd), 3)
pd.DataFrame({"lambda": list(cv), "rmse_validacion": list(cv.values())}).to_csv(os.path.join(RES, "seleccion_lambda.csv"), index=False)

# ---------- 4. Métricas ----------
met = []
for nom, (pe, pp, k) in modelos.items():
    sse = float(((ytr - pe) ** 2).sum())
    met.append(dict(modelo=nom, rmse_entrenamiento=rmse(ytr, pe), rmse_prueba=rmse(yte, pp),
                    mae_entrenamiento=mae(ytr, pe), mae_prueba=mae(yte, pp),
                    r2_ajustado=(1 - (sse / (n - k)) / (sst / (n - 1))) if k == 19 else r2aj(sse, k),
                    razon_prueba_entrenamiento=rmse(yte, pp) / rmse(ytr, pe)))
M = pd.DataFrame(met); M.to_csv(os.path.join(RES, "metricas.csv"), index=False)

# Coeficientes de la RLM con errores estándar y valores p
Xd = np.column_stack([np.ones(n), Xtr]); res = ytr - Xd @ bB
s2 = float(res @ res) / (n - 4); se = np.sqrt(np.diag(s2 * np.linalg.inv(Xd.T @ Xd)))
tt = bB / se; pv = 2 * (1 - stats.t.cdf(np.abs(tt), n - 4))
pd.DataFrame({"coeficiente": ["b0", "b1 (X1)", "b2 (X2)", "b3 (X3)"], "valor": bB, "error_estandar": se,
              "t": tt, "p": pv}).to_csv(os.path.join(RES, "coeficientes.csv"), index=False)
F = ((sst - float(res @ res)) / 3) / s2
print(f"RLM: F = {F:.2f}; p = {stats.f.sf(F, 3, n - 4):.2e}")

# VIF
vif = []
for c in cols:
    otras = [x for x in cols if x != c]
    b = ols_fit(tr[otras].values.astype(float), tr[c].values.astype(float))
    pr = ols_predict(b, tr[otras].values.astype(float))
    r2 = 1 - ((tr[c] - pr) ** 2).sum() / ((tr[c] - tr[c].mean()) ** 2).sum()
    vif.append(dict(variable=c, vif=1 / (1 - r2)))
pd.DataFrame(vif).to_csv(os.path.join(RES, "vif.csv"), index=False)

# Predicciones de prueba
pB = modelos["B. Regresión lineal múltiple"][1]
pbase = modelos["Línea base (promedio por módulo)"][1]
pA = modelos["A. Regresión lineal simple"][1]
out = te[["t", "periodo", "id_modulo", "modulo", "x1", "x2", "x3", "y"]].copy()
out["pred_base"], out["pred_simple"], out["pred_rlm"] = pbase, pA, pB
out.to_csv(os.path.join(RES, "predicciones_prueba.csv"), index=False)

# ---------- 5. Cronometraje del núcleo aislado (200 repeticiones) ----------
def mediana_ms(f, rep=200):
    tiempos = []
    for _ in range(rep):
        t0 = time.perf_counter(); f(); tiempos.append((time.perf_counter() - t0) * 1000)
    return float(np.median(tiempos))
XtrA, XteA = tr[["t"]].values.astype(float), te[["t"]].values.astype(float)
tA = mediana_ms(lambda: ols_predict(ols_fit(XtrA, ytr), XteA))
tB = mediana_ms(lambda: ols_predict(ols_fit(Xtr, ytr), Xte))
tC = mediana_ms(lambda: ridge_predict(ridge_fit(Xtr, ytr, lam_opt, mu, sd), Xte, mu, sd))
pd.DataFrame({"candidato": ["A. Regresión lineal simple", "B. Regresión lineal múltiple", f"C. Regresión Ridge (λ = {lam_opt})"],
              "mediana_ms": [tA, tB, tC]}).to_csv(os.path.join(RES, "tiempos_nucleo.csv"), index=False)

# ---------- 6. Registro de la ejecución ----------
sha = hashlib.sha256(open(dataset_path, "rb").read()).hexdigest()
ahora = datetime.datetime.now()
reg = dict(id_ejecucion=f"EJ-{ahora:%Y%m%d-%H%M%S}", marca_tiempo=ahora.isoformat(timespec="seconds"),
           version_algoritmo=VERSION, semilla=SEMILLA, datos="BD CFR",
           particion="entrenamiento t<=29 (551 casos), prueba t>=30 (133 casos)", lambda_ridge=lam_opt,
           beta0=bB[0], beta1=bB[1], beta2=bB[2], beta3=bB[3],
           rmse_prueba=rmse(yte, pB), mae_prueba=mae(yte, pB), sha256_dataset=sha[:12],
           python=platform.python_version(), sistema=platform.system())
pd.DataFrame([reg]).to_csv(os.path.join(RES, "registro_ejecuciones.csv"), index=False)

pd.set_option("display.width", 200)
print(M.round(4).to_string(index=False))
print("Coeficientes RLM:", np.round(bB, 4), "| VIF:", [round(float(v["vif"]), 2) for v in vif], "| λ =", lam_opt)
print("Tiempo del núcleo (ms): A = %.3f, B = %.3f, C = %.3f" % (tA, tB, tC))
print("Ejecución:", reg["id_ejecucion"], "| SHA-256 (12):", sha[:12])
