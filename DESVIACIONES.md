# Desviaciones respecto del protocolo

## Versión 3 (BD CFR) — registrada el 7 de diciembre de 2026, antes de la ejecución
1. **Origen de los datos.** Se reemplazan los datos simulados (versiones 1, 2 y 2.1) por los registros reales de la BD CFR: 3,400 filas de tickets, 39 clientes, 11 consultores, 19 módulos, 20 proyectos y la tabla dim_SLA (24, 48 y 72 horas). Se elimina el uso de `generador_cfr.py`.
2. **Datos personales.** Los CSV de `datos/originales/` conservan solo los campos que usa el experimento.
3. **Variable X1.** Clientes de tipo contrato o bolsa de horas con Mes_Alta <= mes y (sin Mes_Baja o Mes_Baja >= mes).
4. **Tickets en atención.** Se conservan (453) porque la variable Y cuenta los tickets por su fecha de creación.
5. **Sin cambios.** Unidad de análisis (módulo-mes), partición temporal (meses 1 a 29 y 30 a 36), candidatos, grilla de λ, métricas, matriz de puntajes y regla de desempate.
