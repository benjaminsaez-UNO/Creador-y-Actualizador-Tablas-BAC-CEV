# Detalle de archivos en las cargas

Actualizado: 1 de diciembre de 2026.

La consola, el log y el resumen identifican los archivos de la ejecución actual.
El historial conserva los resultados de las corridas anteriores.

| Estado | Qué confirma |
| --- | --- |
| Cargado / COMMIT confirmado | El motor confirmó la escritura. |
| Omitido | Leer el motivo: existencia en SQL, versión verificada, fuera de selección o falta de filas válidas. |
| Error | Falló el archivo o el proceso. |
| Pendiente / sin COMMIT | Su carga no fue confirmada; leer o preparar el archivo no demuestra inserción. |
| Faltante | El lote no encontró un archivo compatible del período solicitado o lo encontró vacío. |
| En espera del período | El mes pendiente aún no corresponde; no se ejecutó SQL. |

## COD51

`procesos/cod51/cod51_respuestas_txt.ipynb` carga TXT en `reportcod51`.
Individualmente selecciona el período más reciente o el configurado, elige el
archivo según su regla y reemplaza ese período. Los demás archivos se identifican
como fuera de selección. No se presentan como ya cargados cuando el motor no
realizó esa comprobación.

`procesos/cod51/cod51_revision_observaciones_excel.ipynb` prepara versiones y
auditoría locales y sincroniza una sola tabla: `hist_cod51_revision`. Compara
cada período contra SQL y omite o reemplaza lo que corresponde. Power BI consulta
esa tabla directamente. Ver [COD51 tabla única](COD51_TABLA_UNICA.md).

## PAFE/MODPAFE y beneficios Excel

PAFE/MODPAFE distingue archivos incorporados u omitidos **localmente** de filas
insertadas, actualizadas u omitidas **en SQL**. Un archivo puede contener ambas
clases de filas; el detalle informa sus cantidades.

Vejez e invalidez confirman por archivo y conservan los COMMIT anteriores si
falla uno posterior. La carga habitual omite períodos existentes; la reposición
excepcional con respaldo se describe en su manual.

## Cruces e historial

El lote aplica la [selección mensual](MANUAL_CRUCES_AUTOMATICOS.md). Un faltante o
error mantiene el mes pendiente, aunque otros procesos se hayan confirmado.
Durante un reintento reconoce las mismas cargas confirmadas mediante huellas
de archivos, destino y código. Los motores mantienen sus reglas particulares.

Cada corrida del panel conserva consola y resultado con nombre único en
`logs/TXT/`, `logs/EXCEL/` o `logs/EXCEL_Y_TXT/`. La pestaña Log puede mostrar
sólo el tramo final. **Historial de logs** permite revisar los archivos completos;
ver [su manual](HISTORIAL_LOGS.md).

Las pruebas usan fuentes y SQL simulados, SQLite aislado y un notebook sintético.
No confirman una carga real en PostgreSQL.
