-- Verificación de la primera carga completa con la BD real (prueba PR-01 y PR-02).
USE DW_CFR_BI;
GO
-- Bitácora de la última carga: debe mostrar Registros_Leidos = 3400, Duplicados = 20, Invalidos = 0, Imputados = 0
SELECT TOP 1 * FROM dw.Log_Carga ORDER BY Id_Carga DESC;
-- Tickets limpios: debe devolver 3380 (2668 cerrados, 259 por abandono y 453 en atención sin cierre)
SELECT COUNT(*) AS Tickets_Limpios, SUM(CAST(Cerrado_Por_Abandono AS INT)) AS Abandonos, SUM(CAST(Sin_Cierre AS INT)) AS Sin_Cierre
FROM dw.Fact_Tickets;
-- Conjunto módulo-mes: debe devolver 684 casos y 3380 tickets en total
SELECT COUNT(*) AS Casos, SUM(Y_Tickets) AS Tickets FROM dw.Fact_Demanda_Modulo_Mes;
-- Rangos de las variables: Y de 0 a 15, X1 de 5 a 17, X2 de 0 a 2 y X3 de 2 a 5
SELECT MIN(Y_Tickets) AS Y_min, MAX(Y_Tickets) AS Y_max, MIN(X1_Clientes_Activos) AS X1_min, MAX(X1_Clientes_Activos) AS X1_max,
       MIN(X2_GoLive_Mes_Anterior) AS X2_min, MAX(X2_GoLive_Mes_Anterior) AS X2_max,
       MIN(X3_Peso_Modulo) AS X3_min, MAX(X3_Peso_Modulo) AS X3_max
FROM dw.Fact_Demanda_Modulo_Mes;
-- Cumplimiento del SLA por tipo de contrato: 9.15 %, 20.83 % y 27.74 % (global 18.55 %) (abandonos cuentan como incumplimiento)
SELECT c.Tipo_Contrato, COUNT(*) AS Clasificados,
       CAST(100.0 * SUM(CASE WHEN f.Cumple_SLA = 1 THEN 1 ELSE 0 END) / COUNT(*) AS DECIMAL(5,2)) AS Cumplimiento_Pct
FROM dw.Fact_Tickets f JOIN dw.Dim_Cliente c ON c.SK_Cliente = f.SK_Cliente
WHERE f.Cumple_SLA IS NOT NULL
GROUP BY c.Tipo_Contrato;
GO
