-- DDL del almacén de datos DW_CFR_BI (SQL Server Express 2019 o superior)
-- Versión para la BD real de CFR. Cambios respecto a la versión anterior:
--   1) RUC pasa de CHAR(11) a VARCHAR(15) (la columna real es "RUC / CUI" y hay valores de 10 y 11 caracteres).
--   2) Fact_Tickets agrega Sin_Cierre (1 = ticket sin fecha de cierre: en atención o cerrado sin fecha).
--   3) Dim_SLA se carga con los plazos reales de la hoja dim_SLA (24 / 48 / 72 horas).
--   4) Log_Carga admite el estado 'Iniciado' mientras la carga está en curso.
CREATE DATABASE DW_CFR_BI;
GO
USE DW_CFR_BI;
GO
CREATE SCHEMA stg;
GO
CREATE SCHEMA dw;
GO
-- Staging: copia de las tablas de origen antes de la limpieza
CREATE TABLE stg.Tickets (
    ID_Ticket INT NOT NULL,
    ID_Cliente INT NOT NULL,
    ID_Consultor INT NOT NULL,
    ID_Modulo INT NOT NULL,
    Descripcion VARCHAR(500) NULL,
    Prioridad VARCHAR(10) NULL,
    Fecha_Creacion DATETIME NOT NULL,
    Fecha_Cierre DATETIME NULL,
    Escalado CHAR(2) NULL,
    Estado VARCHAR(25) NOT NULL,
    Prioridad_Imputada BIT NOT NULL DEFAULT 0
);
CREATE TABLE stg.Clientes (
    ID_Cliente INT NOT NULL, Tipo TINYINT NOT NULL, Cliente VARCHAR(150) NOT NULL,
    RUC VARCHAR(15) NULL, Estado BIT NOT NULL DEFAULT 1, Mes_Alta INT NOT NULL, Mes_Baja INT NULL
);
CREATE TABLE stg.Consultores (
    ID_Consultor INT NOT NULL, Nombres VARCHAR(80) NOT NULL, Apellidos VARCHAR(80) NOT NULL,
    Area VARCHAR(20) NOT NULL, Estado BIT NOT NULL
);
CREATE TABLE stg.Modulos (
    ID_Modulo INT NOT NULL, Modulo VARCHAR(60) NOT NULL, Peso_Productividad TINYINT NOT NULL
);
CREATE TABLE stg.Proyectos (
    ID_Proyecto INT NOT NULL, Id_Cliente INT NOT NULL, Fecha_GoLive_Real DATE NULL
);
-- Dimensiones
CREATE TABLE dw.Dim_Tiempo (
    SK_Tiempo INT PRIMARY KEY,            -- AAAAMMDD
    Fecha DATE NOT NULL,
    Anio SMALLINT NOT NULL,
    Mes TINYINT NOT NULL,
    Nombre_Mes VARCHAR(15) NOT NULL,
    Trimestre TINYINT NOT NULL
);
CREATE TABLE dw.Dim_Cliente (
    SK_Cliente INT IDENTITY(1,1) PRIMARY KEY,
    BK_Cliente_ID INT NOT NULL,
    Razon_Social VARCHAR(150) NOT NULL,
    RUC VARCHAR(15) NOT NULL,
    Tipo_Contrato VARCHAR(15) NOT NULL,   -- Contrato, Bolsa de horas, Cotización
    Mes_Alta INT NOT NULL,                -- AAAAMM
    Mes_Baja INT NULL
);
CREATE TABLE dw.Dim_Consultor (
    SK_Consultor INT IDENTITY(1,1) PRIMARY KEY,
    BK_Consultor_ID INT NOT NULL,
    Nombre_Completo VARCHAR(165) NOT NULL,
    Estado BIT NOT NULL
);
CREATE TABLE dw.Dim_Modulo (
    SK_Modulo INT IDENTITY(1,1) PRIMARY KEY,
    BK_Modulo_ID INT NOT NULL,
    Nombre_Modulo VARCHAR(60) NOT NULL,
    Peso_Productividad TINYINT NOT NULL CHECK (Peso_Productividad BETWEEN 1 AND 5)
);
CREATE TABLE dw.Dim_SLA (
    SK_SLA INT IDENTITY(1,1) PRIMARY KEY,
    Tipo_Contrato VARCHAR(15) NOT NULL,   -- el SLA se pacta por tipo de contrato (E-01)
    Prioridad VARCHAR(10) NOT NULL,       -- Alta, Media, Baja
    Horas_Limite SMALLINT NOT NULL
);
-- Plazos reales de la hoja dim_SLA (iguales para las tres prioridades)
INSERT INTO dw.Dim_SLA (Tipo_Contrato, Prioridad, Horas_Limite) VALUES
 ('Contrato','Alta',24), ('Contrato','Media',24), ('Contrato','Baja',24),
 ('Bolsa de horas','Alta',48), ('Bolsa de horas','Media',48), ('Bolsa de horas','Baja',48),
 ('Cotización','Alta',72), ('Cotización','Media',72), ('Cotización','Baja',72);
-- Hecho por ticket
CREATE TABLE dw.Fact_Tickets (
    Id_Hecho BIGINT IDENTITY(1,1) PRIMARY KEY,
    BK_Ticket_ID INT NOT NULL UNIQUE,
    SK_Tiempo INT NOT NULL REFERENCES dw.Dim_Tiempo(SK_Tiempo),      -- fecha de creación
    SK_Cliente INT NOT NULL REFERENCES dw.Dim_Cliente(SK_Cliente),
    SK_Consultor INT NOT NULL REFERENCES dw.Dim_Consultor(SK_Consultor),
    SK_Modulo INT NOT NULL REFERENCES dw.Dim_Modulo(SK_Modulo),
    SK_SLA INT NOT NULL REFERENCES dw.Dim_SLA(SK_SLA),
    Horas_Resolucion DECIMAL(8,2) NULL,
    Cumple_SLA BIT NULL,
    Escalado BIT NOT NULL DEFAULT 0,
    Cerrado_Por_Abandono BIT NOT NULL DEFAULT 0,
    Sin_Cierre BIT NOT NULL DEFAULT 0,                                -- 1 = sin fecha de cierre
    Prioridad_Imputada BIT NOT NULL DEFAULT 0,
    Bono_Ticket DECIMAL(10,2) NOT NULL DEFAULT 0,
    Conteo_Tickets INT NOT NULL DEFAULT 1
);
-- Hecho agregado por módulo y mes (entrada del modelo)
CREATE TABLE dw.Fact_Demanda_Modulo_Mes (
    SK_Tiempo INT NOT NULL REFERENCES dw.Dim_Tiempo(SK_Tiempo),       -- primer día del mes
    SK_Modulo INT NOT NULL REFERENCES dw.Dim_Modulo(SK_Modulo),
    Y_Tickets INT NOT NULL,
    X1_Clientes_Activos INT NOT NULL,
    X2_GoLive_Mes_Anterior INT NOT NULL,
    X3_Peso_Modulo TINYINT NOT NULL,
    PRIMARY KEY (SK_Tiempo, SK_Modulo)
);
-- Registro de resultados por ejecución del modelo
CREATE TABLE dw.Ejecucion_Modelo (
    Id_Ejecucion VARCHAR(30) PRIMARY KEY, -- EJ-AAAAMMDD-HHMMSS
    Marca_Tiempo DATETIME2 NOT NULL,
    Version_Algoritmo VARCHAR(10) NOT NULL,
    Semilla INT NULL,
    Parametros NVARCHAR(400) NOT NULL,    -- partición, variables, lambda
    Beta0 DECIMAL(10,4) NOT NULL,
    Beta1 DECIMAL(10,4) NOT NULL,
    Beta2 DECIMAL(10,4) NOT NULL,
    Beta3 DECIMAL(10,4) NOT NULL,
    RMSE_Prueba DECIMAL(8,4) NOT NULL,
    MAE_Prueba DECIMAL(8,4) NOT NULL,
    Vigente BIT NOT NULL DEFAULT 0
);
CREATE TABLE dw.Prediccion_Modulo_Mes (
    Id_Ejecucion VARCHAR(30) NOT NULL REFERENCES dw.Ejecucion_Modelo(Id_Ejecucion),
    SK_Tiempo INT NOT NULL REFERENCES dw.Dim_Tiempo(SK_Tiempo),
    SK_Modulo INT NOT NULL REFERENCES dw.Dim_Modulo(SK_Modulo),
    Y_Estimada DECIMAL(8,2) NOT NULL,
    PRIMARY KEY (Id_Ejecucion, SK_Tiempo, SK_Modulo)
);
-- Bitácora del ETL
CREATE TABLE dw.Log_Carga (
    Id_Carga INT IDENTITY(1,1) PRIMARY KEY,
    Inicio DATETIME2 NOT NULL,
    Fin DATETIME2 NULL,
    Registros_Leidos INT NULL,
    Duplicados INT NULL,
    Invalidos INT NULL,
    Imputados INT NULL,
    Estado VARCHAR(10) NOT NULL,          -- Iniciado, Correcto, Error
    Mensaje NVARCHAR(400) NULL
);
CREATE NONCLUSTERED INDEX IX_Fact_Tickets_Tiempo_Modulo ON dw.Fact_Tickets (SK_Tiempo, SK_Modulo);
GO
-- Vista que entrega el conjunto módulo-mes al núcleo RLM
CREATE VIEW dw.vw_Demanda_Modulo_Mes AS
SELECT d.SK_Tiempo, t.Anio, t.Mes, m.Nombre_Modulo,
       d.Y_Tickets, d.X1_Clientes_Activos, d.X2_GoLive_Mes_Anterior, d.X3_Peso_Modulo
FROM dw.Fact_Demanda_Modulo_Mes d
JOIN dw.Dim_Tiempo t ON t.SK_Tiempo = d.SK_Tiempo
JOIN dw.Dim_Modulo m ON m.SK_Modulo = d.SK_Modulo;
GO
