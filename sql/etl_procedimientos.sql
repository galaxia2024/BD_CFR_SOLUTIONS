-- Procedimientos del ETL nocturno de DW_CFR_BI (versión para la BD real de CFR).
-- Supuesto: la base transaccional db_tickets tiene las tablas dbo.Tickets, dbo.Clientes, dbo.Consultores,
-- dbo.Modulos y dbo.Proyectos con las mismas columnas que las hojas del archivo BD_CFR_Business_Solutions.xlsx
-- (Clientes.ID_Cliente = 'CLI001' y Consultores.ID_Consultor = 'CS001'; la columna RUC se llama RUC).
-- Ajustar los nombres si el portal usa otros.
USE DW_CFR_BI;
GO

-- 1) Extracción: copia a staging los tickets nuevos o que seguían sin cierre, y las tablas maestras
CREATE OR ALTER PROCEDURE dw.usp_etl_extraer
    @Id_Carga INT OUTPUT
AS
BEGIN
    SET NOCOUNT ON;
    INSERT INTO dw.Log_Carga (Inicio, Estado) VALUES (SYSDATETIME(), 'Iniciado');
    SET @Id_Carga = SCOPE_IDENTITY();
    BEGIN TRY
        TRUNCATE TABLE stg.Tickets;
        TRUNCATE TABLE stg.Clientes;
        TRUNCATE TABLE stg.Consultores;
        TRUNCATE TABLE stg.Modulos;
        TRUNCATE TABLE stg.Proyectos;

        INSERT INTO stg.Tickets (ID_Ticket, ID_Cliente, ID_Consultor, ID_Modulo, Descripcion, Prioridad,
                                 Fecha_Creacion, Fecha_Cierre, Escalado, Estado)
        SELECT t.ID_Ticket, t.ID_Cliente, t.ID_Consultor, t.ID_Modulo, t.Descripcion, t.Prioridad,
               t.Fecha_Creacion, t.Fecha_Cierre, t.Escalado, t.Estado
        FROM db_tickets.dbo.Tickets t
        WHERE NOT EXISTS (SELECT 1 FROM dw.Fact_Tickets f
                          WHERE f.BK_Ticket_ID = t.ID_Ticket AND f.Sin_Cierre = 0);   -- nuevos o aún sin cierre

        INSERT INTO stg.Clientes (ID_Cliente, Tipo, Cliente, RUC, Estado, Mes_Alta, Mes_Baja)
        SELECT TRY_CAST(REPLACE(c.ID_Cliente, 'CLI', '') AS INT), c.Tipo, c.Cliente, c.RUC,
               CASE WHEN c.Mes_Baja IS NULL THEN 1 ELSE 0 END, c.Mes_Alta, c.Mes_Baja
        FROM db_tickets.dbo.Clientes c;

        -- Solo se copian nombres y área: teléfono, correo y género no se cargan al almacén
        INSERT INTO stg.Consultores (ID_Consultor, Nombres, Apellidos, Area, Estado)
        SELECT TRY_CAST(REPLACE(k.ID_Consultor, 'CS', '') AS INT), k.Nombres, k.Apellidos, k.Area, k.Estado
        FROM db_tickets.dbo.Consultores k;

        INSERT INTO stg.Modulos (ID_Modulo, Modulo, Peso_Productividad)
        SELECT m.ID_Modulo, m.Modulo, m.Peso_Productividad FROM db_tickets.dbo.Modulos m;

        INSERT INTO stg.Proyectos (ID_Proyecto, Id_Cliente, Fecha_GoLive_Real)
        SELECT p.ID_Proyecto, p.Id_Cliente, p.Fecha_GoLive_Real FROM db_tickets.dbo.Proyectos p;

        UPDATE dw.Log_Carga SET Registros_Leidos = (SELECT COUNT(*) FROM stg.Tickets)
        WHERE Id_Carga = @Id_Carga;
    END TRY
    BEGIN CATCH
        UPDATE dw.Log_Carga SET Fin = SYSDATETIME(), Estado = 'Error', Mensaje = LEFT(ERROR_MESSAGE(), 400)
        WHERE Id_Carga = @Id_Carga;
        THROW;
    END CATCH
END;
GO

-- 2) Limpieza: tres reglas (iguales a etl_limpieza.py)
CREATE OR ALTER PROCEDURE dw.usp_etl_limpiar
    @Id_Carga INT
AS
BEGIN
    SET NOCOUNT ON;
    DECLARE @dup INT, @inv INT, @imp INT;
    BEGIN TRY
        -- Regla 1: eliminar duplicados por ID_Ticket; se conserva la fila original
        -- (las filas marcadas como duplicadas de prueba se ordenan al final)
        WITH d AS (
            SELECT ROW_NUMBER() OVER (
                       PARTITION BY ID_Ticket
                       ORDER BY CASE WHEN Descripcion LIKE '%duplicada%' THEN 1 ELSE 0 END, Fecha_Creacion) AS rn
            FROM stg.Tickets
        )
        DELETE FROM d WHERE rn > 1;
        SET @dup = @@ROWCOUNT;

        -- Regla 2: descartar cierres anteriores a la creación
        DELETE FROM stg.Tickets WHERE Fecha_Cierre < Fecha_Creacion;
        SET @inv = @@ROWCOUNT;

        -- Regla 3: imputar la prioridad vacía como Media y marcarla
        UPDATE stg.Tickets SET Prioridad = 'Media', Prioridad_Imputada = 1
        WHERE Prioridad IS NULL OR LTRIM(RTRIM(Prioridad)) = '';
        SET @imp = @@ROWCOUNT;

        UPDATE dw.Log_Carga SET Duplicados = @dup, Invalidos = @inv, Imputados = @imp
        WHERE Id_Carga = @Id_Carga;
    END TRY
    BEGIN CATCH
        UPDATE dw.Log_Carga SET Fin = SYSDATETIME(), Estado = 'Error', Mensaje = LEFT(ERROR_MESSAGE(), 400)
        WHERE Id_Carga = @Id_Carga;
        THROW;
    END CATCH
END;
GO

-- 3) Carga: dimensiones (MERGE), calendario y hechos; una sola transacción
CREATE OR ALTER PROCEDURE dw.usp_etl_cargar
    @Id_Carga INT
AS
BEGIN
    SET NOCOUNT ON;
    SET XACT_ABORT ON;
    BEGIN TRY
        BEGIN TRANSACTION;

        -- Calendario: todos los días desde el primer mes hasta el último mes con tickets nuevos
        DECLARE @ini DATE = (SELECT DATEFROMPARTS(YEAR(MIN(Fecha_Creacion)), MONTH(MIN(Fecha_Creacion)), 1) FROM stg.Tickets);
        DECLARE @fin DATE = (SELECT EOMONTH(MAX(Fecha_Creacion)) FROM stg.Tickets);
        IF @ini IS NOT NULL
        BEGIN
            WITH dias AS (
                SELECT @ini AS Fecha
                UNION ALL
                SELECT DATEADD(DAY, 1, Fecha) FROM dias WHERE Fecha < @fin
            )
            INSERT INTO dw.Dim_Tiempo (SK_Tiempo, Fecha, Anio, Mes, Nombre_Mes, Trimestre)
            SELECT YEAR(d.Fecha) * 10000 + MONTH(d.Fecha) * 100 + DAY(d.Fecha), d.Fecha, YEAR(d.Fecha), MONTH(d.Fecha),
                   CHOOSE(MONTH(d.Fecha), 'Enero','Febrero','Marzo','Abril','Mayo','Junio','Julio','Agosto',
                                          'Setiembre','Octubre','Noviembre','Diciembre'),
                   DATEPART(QUARTER, d.Fecha)
            FROM dias d
            WHERE NOT EXISTS (SELECT 1 FROM dw.Dim_Tiempo x
                              WHERE x.SK_Tiempo = YEAR(d.Fecha) * 10000 + MONTH(d.Fecha) * 100 + DAY(d.Fecha))
            OPTION (MAXRECURSION 0);
        END;

        -- Dimensiones
        MERGE dw.Dim_Cliente AS d
        USING (SELECT ID_Cliente, Cliente, ISNULL(RUC, '') AS RUC,
                      CASE Tipo WHEN 1 THEN 'Contrato' WHEN 2 THEN 'Bolsa de horas' ELSE 'Cotización' END AS Tipo_Contrato,
                      Mes_Alta, Mes_Baja
               FROM stg.Clientes) AS s
        ON d.BK_Cliente_ID = s.ID_Cliente
        WHEN MATCHED THEN UPDATE SET Razon_Social = s.Cliente, RUC = s.RUC, Tipo_Contrato = s.Tipo_Contrato,
                                     Mes_Alta = s.Mes_Alta, Mes_Baja = s.Mes_Baja
        WHEN NOT MATCHED THEN INSERT (BK_Cliente_ID, Razon_Social, RUC, Tipo_Contrato, Mes_Alta, Mes_Baja)
             VALUES (s.ID_Cliente, s.Cliente, s.RUC, s.Tipo_Contrato, s.Mes_Alta, s.Mes_Baja);

        MERGE dw.Dim_Consultor AS d
        USING (SELECT ID_Consultor, Nombres + ' ' + Apellidos AS Nombre_Completo, Estado FROM stg.Consultores) AS s
        ON d.BK_Consultor_ID = s.ID_Consultor
        WHEN MATCHED THEN UPDATE SET Nombre_Completo = s.Nombre_Completo, Estado = s.Estado
        WHEN NOT MATCHED THEN INSERT (BK_Consultor_ID, Nombre_Completo, Estado)
             VALUES (s.ID_Consultor, s.Nombre_Completo, s.Estado);

        MERGE dw.Dim_Modulo AS d
        USING (SELECT ID_Modulo, Modulo, Peso_Productividad FROM stg.Modulos) AS s
        ON d.BK_Modulo_ID = s.ID_Modulo
        WHEN MATCHED THEN UPDATE SET Nombre_Modulo = s.Modulo, Peso_Productividad = s.Peso_Productividad
        WHEN NOT MATCHED THEN INSERT (BK_Modulo_ID, Nombre_Modulo, Peso_Productividad)
             VALUES (s.ID_Modulo, s.Modulo, s.Peso_Productividad);

        -- Control: todo ticket debe encontrar su cliente, consultor, módulo y plazo de SLA
        IF EXISTS (SELECT 1
                   FROM stg.Tickets s
                   LEFT JOIN dw.Dim_Cliente c ON c.BK_Cliente_ID = s.ID_Cliente
                   LEFT JOIN dw.Dim_Consultor k ON k.BK_Consultor_ID = s.ID_Consultor
                   LEFT JOIN dw.Dim_Modulo m ON m.BK_Modulo_ID = s.ID_Modulo
                   LEFT JOIN dw.Dim_SLA l ON l.Tipo_Contrato = c.Tipo_Contrato AND l.Prioridad = s.Prioridad
                   WHERE c.SK_Cliente IS NULL OR k.SK_Consultor IS NULL OR m.SK_Modulo IS NULL OR l.SK_SLA IS NULL)
            THROW 50001, 'Hay tickets sin cliente, consultor, módulo o plazo de SLA en las dimensiones.', 1;

        -- Hechos: se insertan los tickets nuevos; los que estaban sin cierre se actualizan una sola vez
        MERGE dw.Fact_Tickets AS f
        USING (
            SELECT s.ID_Ticket,
                   YEAR(s.Fecha_Creacion) * 10000 + MONTH(s.Fecha_Creacion) * 100 + DAY(s.Fecha_Creacion) AS SK_Tiempo,
                   c.SK_Cliente, k.SK_Consultor, m.SK_Modulo, l.SK_SLA,
                   CASE WHEN s.Fecha_Cierre IS NULL THEN NULL
                        ELSE CAST(DATEDIFF(MINUTE, s.Fecha_Creacion, s.Fecha_Cierre) / 60.0 AS DECIMAL(8,2)) END AS Horas_Resolucion,
                   CASE WHEN s.Estado = 'Cerrado por abandono' THEN 0
                        WHEN s.Fecha_Cierre IS NULL THEN NULL
                        WHEN DATEDIFF(MINUTE, s.Fecha_Creacion, s.Fecha_Cierre) / 60.0 <= l.Horas_Limite THEN 1
                        ELSE 0 END AS Cumple_SLA,
                   CASE WHEN s.Escalado IN (N'Sí', N'Si') THEN 1 ELSE 0 END AS Escalado,
                   CASE WHEN s.Estado = 'Cerrado por abandono' THEN 1 ELSE 0 END AS Cerrado_Por_Abandono,
                   CASE WHEN s.Fecha_Cierre IS NULL THEN 1 ELSE 0 END AS Sin_Cierre,
                   s.Prioridad_Imputada
            FROM stg.Tickets s
            JOIN dw.Dim_Cliente c ON c.BK_Cliente_ID = s.ID_Cliente
            JOIN dw.Dim_Consultor k ON k.BK_Consultor_ID = s.ID_Consultor
            JOIN dw.Dim_Modulo m ON m.BK_Modulo_ID = s.ID_Modulo
            JOIN dw.Dim_SLA l ON l.Tipo_Contrato = c.Tipo_Contrato AND l.Prioridad = s.Prioridad
        ) AS s
        ON f.BK_Ticket_ID = s.ID_Ticket
        WHEN MATCHED AND f.Sin_Cierre = 1 THEN
            UPDATE SET Horas_Resolucion = s.Horas_Resolucion, Cumple_SLA = s.Cumple_SLA, Escalado = s.Escalado,
                       Cerrado_Por_Abandono = s.Cerrado_Por_Abandono, Sin_Cierre = s.Sin_Cierre
        WHEN NOT MATCHED BY TARGET THEN
            INSERT (BK_Ticket_ID, SK_Tiempo, SK_Cliente, SK_Consultor, SK_Modulo, SK_SLA, Horas_Resolucion,
                    Cumple_SLA, Escalado, Cerrado_Por_Abandono, Sin_Cierre, Prioridad_Imputada)
            VALUES (s.ID_Ticket, s.SK_Tiempo, s.SK_Cliente, s.SK_Consultor, s.SK_Modulo, s.SK_SLA, s.Horas_Resolucion,
                    s.Cumple_SLA, s.Escalado, s.Cerrado_Por_Abandono, s.Sin_Cierre, s.Prioridad_Imputada);

        COMMIT TRANSACTION;
    END TRY
    BEGIN CATCH
        IF @@TRANCOUNT > 0 ROLLBACK TRANSACTION;
        UPDATE dw.Log_Carga SET Fin = SYSDATETIME(), Estado = 'Error', Mensaje = LEFT(ERROR_MESSAGE(), 400)
        WHERE Id_Carga = @Id_Carga;
        THROW;
    END CATCH
END;
GO

-- 4) Hecho agregado módulo-mes: Y, X1, X2 y X3 para todos los módulos y meses con datos
CREATE OR ALTER PROCEDURE dw.usp_etl_demanda_modulo_mes
    @Id_Carga INT
AS
BEGIN
    SET NOCOUNT ON;
    SET XACT_ABORT ON;
    BEGIN TRY
        DECLARE @ini DATE = (SELECT DATEFROMPARTS(MIN(SK_Tiempo) / 10000, MIN(SK_Tiempo) / 100 % 100, 1) FROM dw.Fact_Tickets);
        DECLARE @fin DATE = (SELECT DATEFROMPARTS(MAX(SK_Tiempo) / 10000, MAX(SK_Tiempo) / 100 % 100, 1) FROM dw.Fact_Tickets);

        BEGIN TRANSACTION;
        DELETE FROM dw.Fact_Demanda_Modulo_Mes;

        WITH meses AS (
            SELECT @ini AS Inicio
            UNION ALL
            SELECT DATEADD(MONTH, 1, Inicio) FROM meses WHERE Inicio < @fin
        )
        INSERT INTO dw.Fact_Demanda_Modulo_Mes (SK_Tiempo, SK_Modulo, Y_Tickets, X1_Clientes_Activos,
                                                X2_GoLive_Mes_Anterior, X3_Peso_Modulo)
        SELECT YEAR(me.Inicio) * 10000 + MONTH(me.Inicio) * 100 + 1,
               m.SK_Modulo,
               (SELECT COUNT(*) FROM dw.Fact_Tickets f
                 WHERE f.SK_Modulo = m.SK_Modulo
                   AND f.SK_Tiempo / 100 = YEAR(me.Inicio) * 100 + MONTH(me.Inicio)),
               (SELECT COUNT(*) FROM dw.Dim_Cliente c
                 WHERE c.Tipo_Contrato IN ('Contrato', 'Bolsa de horas')
                   AND c.Mes_Alta <= YEAR(me.Inicio) * 100 + MONTH(me.Inicio)
                   AND (c.Mes_Baja IS NULL OR c.Mes_Baja >= YEAR(me.Inicio) * 100 + MONTH(me.Inicio))),
               (SELECT COUNT(*) FROM stg.Proyectos p
                 WHERE p.Fecha_GoLive_Real >= DATEADD(MONTH, -1, me.Inicio)
                   AND p.Fecha_GoLive_Real < me.Inicio),
               m.Peso_Productividad
        FROM meses me
        CROSS JOIN dw.Dim_Modulo m
        OPTION (MAXRECURSION 0);
        COMMIT TRANSACTION;

        UPDATE dw.Log_Carga SET Fin = SYSDATETIME(), Estado = 'Correcto' WHERE Id_Carga = @Id_Carga;
    END TRY
    BEGIN CATCH
        IF @@TRANCOUNT > 0 ROLLBACK TRANSACTION;
        UPDATE dw.Log_Carga SET Fin = SYSDATETIME(), Estado = 'Error', Mensaje = LEFT(ERROR_MESSAGE(), 400)
        WHERE Id_Carga = @Id_Carga;
        THROW;
    END CATCH
END;
GO

-- 5) Orquestador: lo invoca etl_nocturno.bat con sqlcmd a las 23:00
CREATE OR ALTER PROCEDURE dw.usp_etl_nocturno
AS
BEGIN
    SET NOCOUNT ON;
    DECLARE @Id_Carga INT;
    BEGIN TRY
        EXEC dw.usp_etl_extraer @Id_Carga = @Id_Carga OUTPUT;
        EXEC dw.usp_etl_limpiar @Id_Carga = @Id_Carga;
        EXEC dw.usp_etl_cargar @Id_Carga = @Id_Carga;
        EXEC dw.usp_etl_demanda_modulo_mes @Id_Carga = @Id_Carga;
    END TRY
    BEGIN CATCH
        IF @Id_Carga IS NOT NULL
            UPDATE dw.Log_Carga SET Fin = SYSDATETIME(), Estado = 'Error', Mensaje = LEFT(ERROR_MESSAGE(), 400)
            WHERE Id_Carga = @Id_Carga;
        THROW;
    END CATCH
END;
GO
