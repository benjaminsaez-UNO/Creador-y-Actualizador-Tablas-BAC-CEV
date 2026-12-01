# Reconstrucción COD51: consolidación de revisiones

**Actualización:** las reglas de consolidación siguen vigentes; el diseño SQL de
fuentes y vista fue reemplazado por [una sola tabla](COD51_TABLA_UNICA.md).

Este documento reemplaza la regla anterior de elegir únicamente la segunda hoja.
El notebook operativo es `procesos/cod51/cod51_revision_observaciones_excel.ipynb`.
La reconstrucción SQL se ejecuta desde la interfaz; el desarrollo sólo preparó y
validó el resultado local, sin conectar a PostgreSQL.

## Unión y observaciones

Dentro de cada archivo, comparar conjuntamente estas 11 columnas: Periodo,
RUN beneficiario, DV beneficiario, Fecha de solicitud, Ap. Paterno, Ap. Materno,
Nombres, Rut AFP, DV AFP, Causal Inconsistencia y Tipo de beneficio.

Se aprobó quitar espacios de los extremos y ceros iniciales numéricos sólo en la
clave de comparación. `00000000` y `0` coinciden como fecha cero. No se alteran los
valores de negocio originales, no se cambia mayúsculas/minúsculas ni se eliminan
espacios internos. No se cruza por RUN solamente ni entre archivos de períodos
distintos. Las descripciones de causal/beneficio no integran esta clave.

Cuando coinciden, cada campo Obs/Obs_2 no vacío de la primera revisión prevalece.
Si está vacío se conserva el de la segunda. Reproceso se toma de la segunda.
Los valores anteriores de la segunda y los valores originales de la primera
quedan en `auditoria_celdas_json` con sus hojas y filas. Un conflicto de notas
entre varias filas de primera revisión con la misma clave detiene el proceso.

Las filas exclusivas se conservan. `revision_presencia` indica `ambas`,
`solo_primera`, `solo_segunda` o `unica` cuando sólo hay una revisión con datos.
`auditoria_hoja_origen` y `auditoria_fila_origen` identifican la ubicación física.
La identidad incluye versión, hoja y fila, de modo que fila 2 de R1 y fila 2 de R2
pueden coexistir. No se multiplican filas mediante un JOIN muchos-a-muchos.

Se mantienen las excepciones de enero (DETALLE), noviembre (primera revisión si
segunda vacía) y exclusión de las 11 filas sin inconsistencia de febrero.

## Auditoría local de las fuentes

| Columna | Finalidad |
| --- | --- |
| version_fuente | Identidad que incorpora reglas, período, archivo y contenido |
| periodo_archivo | Ciclo del Excel, separado del período de inconsistencia |
| archivo y hoja | Fuente y revisiones leídas; la auditoría conserva sus detalles |
| sha256_archivo | Huella del archivo leído |
| Hashes del manifiesto | Verifican registros y metadatos preparados |
| filas, exclusiones y mapeo | Permiten conciliar y revisar la lectura |
| actual.json | Selecciona la versión local vigente de cada período |

Las huellas SHA-256 tienen exactamente 64 caracteres hexadecimales; su longitud
es fija y permite verificar integridad. No son RUN, observaciones cifradas ni
campos para leer manualmente. La tabla principal ya tiene un ID numérico.
Se puede mostrar un prefijo en un reporte, pero no recortar la clave almacenada.

La auditoría y las versiones se conservan en `outputs/historico_cod51` del
directorio de trabajo. Los JSON extensos y las huellas no se publican como columnas
en la tabla SQL vigente. El número de registros puede diferir del de beneficiarios
y el período del Excel puede diferir del de sus inconsistencias. La ausencia de
Reproceso no se interpreta como NO ni como resolución.

## Publicación y Power BI

La versión de reglas participa en la identidad de los archivos preparados.
SQL usa una sola tabla: `sbox_sopben.hist_cod51_revision`. Compara por período,
omite lo que no cambió y reemplaza lo que corresponde dentro de la transacción.
Las versiones anteriores permanecen en el histórico local; SQL conserva la
publicación vigente por período.

Power BI consulta directamente esa tabla. La migración de los objetos anteriores
exige respaldo, estructura reconocida y cobertura de períodos; ver
[COD51 tabla única](COD51_TABLA_UNICA.md). El proceso Excel no modifica `reportcod51`,
correspondiente al TXT. No se interpreta desaparición, observación o Reproceso=SI
como resolución. Este documento no acredita una ejecución SQL.
