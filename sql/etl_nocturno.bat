@echo off
REM Carga nocturna del almacén DW_CFR_BI. Se programa a las 23:00 en el Programador de tareas de Windows.
REM Ajustar el nombre de la instancia (aquí .\SQLEXPRESS).
sqlcmd -S .\SQLEXPRESS -d DW_CFR_BI -E -b -Q "EXEC dw.usp_etl_nocturno"
if errorlevel 1 echo %date% %time% ERROR en la carga nocturna >> etl_nocturno.log
