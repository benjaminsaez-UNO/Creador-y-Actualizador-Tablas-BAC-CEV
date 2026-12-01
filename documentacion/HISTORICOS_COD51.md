# Histórico de revisión COD51 desde Excel

Actualizado: 1 de diciembre de 2026.

## Proceso y destino vigentes

El notebook es `procesos/cod51/cod51_revision_observaciones_excel.ipynb`.
`motor/historico_cod51.py` prepara las versiones locales y
`motor/cod51_sql.py` sincroniza **una sola tabla**:
`sbox_sopben.hist_cod51_revision`.

COD51 TXT es otro proceso y carga `sbox_sopben.reportcod51`. La revisión Excel
no modifica esa tabla. Power BI consulta directamente `hist_cod51_revision`;
la tabla de fuentes y la vista del diseño anterior no son destinos vigentes.

## Lectura y consolidación

Los Excel se abren para lectura, sin recalcular ni guardar fórmulas. El período
del nombre `reportcod51AAAAMM.xlsx` se conserva como `periodo_archivo`; la columna
Periodo se guarda por separado como `periodo_inconsistencia`.

Cuando existen dos revisiones se consolidan mediante las 11 columnas aprobadas:
período de inconsistencia, RUN/DV, fecha de solicitud, apellidos, nombres,
RUT/DV AFP, causal y beneficio. La comparación admite los espacios extremos y
ceros iniciales numéricos aprobados, sin alterar los originales. No se empareja
por RUN solamente ni entre archivos de períodos distintos.

Para filas coincidentes, Obs y Obs_2 no vacías de la primera revisión prevalecen;
si están vacías se usa el valor de la segunda. Reproceso proviene de la segunda.
Las filas exclusivas se conservan. `revision_presencia` informa `ambas`,
`solo_primera`, `solo_segunda` o `unica`. Observaciones contradictorias para una
clave repetida de primera revisión detienen el proceso.

Se conservan las excepciones aprobadas: DETALLE en enero de 2026, primera revisión
de noviembre si la segunda está vacía y exclusión de las once filas de febrero
sin inconsistencia. No se extrapolan a otros meses ni se descartan filas adicionales
por apariencia. Las descripciones de causal y beneficio no generan otra fila.

Los encabezados se buscan en las primeras veinte filas. Los dos DV se distinguen
por su posición después de RUN beneficiario y Rut AFP. Alertas, Obs_2 y Reproceso
pueden faltar como encabezados; la auditoría lo informa. Faltantes requeridos,
archivos no reconocidos o ambigüedades detienen la lectura.

Ver [Consolidación de revisiones](COD51_CONSOLIDACION_REVISIONES.md).

## Campos de negocio y auditoría

| Origen | Campo |
| --- | --- |
| Nombre del archivo / columna Periodo | `periodo_archivo` / `periodo_inconsistencia` |
| RUN beneficiario / DV siguiente | `run_beneficiario` / `dv_beneficiario` |
| Fecha de solicitud | `fecha_solicitud_original` |
| Apellidos y nombres | `apellido_paterno`, `apellido_materno`, `nombres` |
| Rut AFP / DV siguiente | `rut_afp` / `dv_afp` |
| Causal / tipo de beneficio | `causal_codigo` / `beneficio_codigo` |
| Sus descripciones | `causal_descripcion` / `beneficio_descripcion` |
| Alertas / Obs / Obs_2 / Reproceso | `alertas_original`, `obs`, `obs_2`, `reproceso_original` |

Los textos originales, errores Excel y fórmulas sin resultado guardado se preservan
o señalan según el lector. La fecha interpretada es otra columna:
`fecha_solicitud`. Fecha cero queda nula sin alterar su representación original.
No se infiere que Reproceso=SI u otra observación signifique resolución.

SQL conserva los campos de negocio, ID, fecha interpretada, archivo, hoja, fila,
presencia de revisión, calidad y fecha de carga. Los SHA-256 y JSON extensos
permanecen en la auditoría local, no se publican como columnas SQL.
Ver [Tabla única](COD51_TABLA_UNICA.md).

## Operar desde el panel

1. Abrir **Panel.exe** y seleccionar **Cod51 Revision Observaciones Excel**.
2. Revisar carpeta de revisión y destino `sbox_sopben.hist_cod51_revision`.
3. Configurar la conexión y pulsar **Ejecutar**.
4. Esperar el resultado y comprobar COMMIT cuando corresponda.

El notebook carga SQL por defecto. `COD51_CARGAR_SQL=0` permite preparación local;
no hay que interpretar ese resultado como carga PostgreSQL.
`COD51_INPUT_FOLDER`, `COD51_OUTPUT_FOLDER` y `COD51_LOG_FILE` admiten rutas explícitas.
El panel transmite las rutas y crea un log nuevo por corrida en
`logs/EXCEL/COD51_REVISION/`.

## Versiones locales y consola de mantenimiento

El motor de consola prepara localmente por defecto. Su modo de carga SQL es
separado y explícito. Desde la raíz y con el intérprete de desarrollo:

```powershell
python motor/historico_cod51.py --solo-local
python motor/historico_cod51.py --validar-sin-conexion
python motor/historico_cod51.py --generar-esquema-sql
```

`--carpeta` cambia la entrada y `--salida` el destino local. Se conservan:

- `actual.json`: manifiesto vigente por período.
- `versiones/`: registros JSONL y metadatos de cada versión.
- `revision_vigente.csv`: auxiliar para revisar; no es la fuente de carga SQL.
- `resumen.json` y `estructura_propuesta.sql`: diagnóstico y esquema generado.

El manifiesto y los hashes validan la integridad. Un archivo cambiado produce
otra versión; un mes ausente de la entrada no elimina su versión local vigente.
Un fallo no publica un manifiesto nuevo; revisar cualquier preparación incompleta
antes de reutilizar la misma salida. Los respaldos no se borran automáticamente.

## Sincronización SQL y Power BI

La sincronización compara cada período preparado con SQL. Omite el que no cambió
y reemplaza el que corresponde dentro de la transacción, conservando los demás
períodos y verificando los conteos. Sólo después del COMMIT informa éxito.
Los IDs de un período reemplazado pueden cambiar; no son una clave de beneficiario.

Una migración desde el diseño anterior conocido exige todos sus períodos preparados,
respalda los objetos anteriores y verifica su estructura y dependencias antes de
crear la tabla única. No usa CASCADE. Una estructura o vista ajena al proceso
provoca error. Revisar [la migración](COD51_TABLA_UNICA.md) antes de efectuarla.

El siguiente comando **conecta y escribe SQL** con el histórico local preparado;
no vuelve a leer los Excel:

```powershell
python motor/historico_cod51.py --cargar-sql
```

Power BI consulta `sbox_sopben.hist_cod51_revision`. Distinguir registros de
inconsistencia de personas y mantener separados ambos períodos. Un cruce con TXT
requiere una correspondencia validada; enlazar sólo por RUN puede multiplicar filas.

## Verificación

Las pruebas de COD51 utilizan XLSX sintéticos, SQLite aislado y conexiones bloqueadas
o simuladas. Incluyen consolidación, hashes, migración, recargas y rollback.
Estas comprobaciones no prueban conectividad, permisos o una carga real en PostgreSQL.
Los registros de cada corrida se describen en [Historial de logs](HISTORIAL_LOGS.md).
