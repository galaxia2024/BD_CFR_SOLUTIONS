# BD_CFR_SOLUTIONS — Sistema de inteligencia de negocios para CFR Business & Solutions E.I.R.L.

Paquete reproducible de la tesis. Usa los registros reales de la BD CFR (octubre de 2023 a septiembre de 2026),
exportados a CSV **sin datos personales** (sin nombres, RUC, direcciones, teléfonos, correos ni género).

## Contenido
| Ruta | Descripción |
|---|---|
| `PROTOCOLO.md` | Protocolo del experimento (se conserva del repositorio anterior). |
| `DESVIACIONES.md` | Cambios respecto del protocolo; la versión 3 reemplaza los datos simulados por los de la BD CFR. |
| `datos/originales/` | tickets, clientes, consultores, modulos, proyectos y dim_sla en CSV, sin limpiar y sin datos personales. |
| `datos/procesados/` | `tickets_limpios.csv` y `dataset_modulo_mes.csv`. |
| `preparar_datos.py` | Exporta la BD (Excel) a CSV sin datos personales; solo la investigadora lo ejecuta. |
| `etl_limpieza.py` | Tres reglas de limpieza equivalentes a la capa de staging del ETL. |
| `experimento.py` | Conjunto módulo-mes, línea base, regresión simple, múltiple y Ridge; métricas, VIF, selección de λ y tiempos. |
| `contraste_hipotesis.py` | Contraste preliminar de HE1 y HE2. |
| `resultados/` | Salidas del experimento (métricas, coeficientes, VIF, predicciones, contraste, bitácora de limpieza y registro de ejecuciones). |
| `sql/` | `ddl_dw_cfr_bi.sql`, `etl_procedimientos.sql`, `etl_nocturno.bat` y `verificacion_etl.sql` (almacén DW_CFR_BI y ETL en T-SQL). |
| `prototipo/` | Prototipo web de verificación (Flask): P-01 Proyección de demanda, P-02 Cumplimiento del SLA y P-03 Ejecuciones y cargas. |
| `pruebas/` | Pruebas automatizadas (PU unitarias, PR de regresión y PE de extremo a extremo con Playwright). |
| `capturas/` | Capturas de las tres pantallas del prototipo (Figuras 26 a 28). |
| `uml/`, `uml_png/` | Diagramas en PlantUML y sus imágenes. Se actualizaron `16_clases_diseno.puml`, `17_maquina_estados_ticket.puml` y `19_modelo_fisico_dw.puml`; los demás se conservan del repositorio anterior. |
| `historial_v1/`, `historial_v2/` | Versiones con datos simulados, conservadas solo para trazabilidad. |

## Orden de ejecución
```
python etl_limpieza.py
python experimento.py
python contraste_hipotesis.py
```
Requiere Python 3 y las bibliotecas de `requirements.txt` (`pip install -r requirements.txt`).

## Prototipo y pruebas
```
python prototipo/app.py                                   # abre http://127.0.0.1:5000
playwright install chromium                               # una sola vez, para las pruebas de extremo a extremo
python -m pytest pruebas --junitxml=pruebas/reporte_pruebas.xml
```
Las pruebas PE usan identificadores estables de la página y esperas sobre el estado de la pantalla.

## Resultados con la BD CFR
- Limpieza: 3,400 filas, 20 duplicados, 0 cierres inválidos, 0 prioridades vacías, 3,380 tickets limpios.
- 684 casos módulo-mes (551 de entrenamiento y 133 de prueba).
- RLM: β = (−3.2087; 0.5857; −0.0934; 0.1759); RMSE de prueba 2.7431 y MAE 2.2312; línea base con RMSE 3.7097.
- Ridge (λ = 0.01): mismas métricas que la RLM. HE2: t = 5.115; p unilateral = 5.4e-07.

## Notas
- `resultados/tiempos_nucleo.csv` y `resultados/registro_ejecuciones.csv` dependen del equipo y del momento; se reescriben al ejecutar `experimento.py`.
- No se publica el archivo Excel de la BD (compromiso de confidencialidad con la empresa).
