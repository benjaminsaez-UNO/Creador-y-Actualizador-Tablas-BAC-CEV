# Históricos de vejez e invalidez

Actualizado: 1 de diciembre de 2026.

Los notebooks `procesos/beneficios/historico_vejez_excel.ipynb` e
`historico_invalidez_excel.ipynb` usan `motor/historicos_beneficios.py`.
El panel ejecuta ese motor directamente para mostrar salida en vivo.

## Encabezados y datos conservados

El lector conserva las columnas con datos y los resultados guardados en Excel.
No recalcula fórmulas ni inventa edades o validaciones.
`motor/beneficios_esquema.py` define alias, exclusiones y orden estable.
`motor/beneficios_columnas.json` define el formato exigido desde 202612.

Se mantienen período, stock/flujo BAC/CEV y grupo. Por ejemplo,
`Tipo Stock/Flujo BAC` se homologa a `tipo_de_stock_flujo_bac`, y
`Grupo de personas` de invalidez a `grupo_bac`. TAPS, concesiones, COD51 y otros
encabezados se consolidan sólo mediante los alias explícitos. Valores incompatibles
en la misma fila detienen la carga.

Los duplicados se conservan con sufijos de repetición, salvo exclusiones expresas.
Se excluyen `query_id_cliente`, `query_num_tramite`, `id_persona_repetida_2`
y el bloque auxiliar antiguo de `EXCLUDED_COLUMNS`. La `id_persona` principal permanece.

Se conservan las edades de corte 31-07-2025 y 01-01-2026, la edad a la pensión y
los campos de trabajo pesado. Los cortes mensuales de trabajo pesado se guardan
en columnas estables con su fecha. Las demás edades con encabezado de fecha se
excluyen según el motor. El orden de referencia procede de agosto de 2026 y está
en `motor/beneficios_orden_agosto.json`.

Desde 202612, una columna requerida ausente del formato anunciado detiene ese
archivo. Se conservan las columnas adicionales futuras con encabezado no ambiguo.
Las homologaciones y correcciones excepcionales se detallan en
[HISTORICOS_VEJEZ_INVALIDEZ.txt](HISTORICOS_VEJEZ_INVALIDEZ.txt).

## Operación habitual

1. Seleccionar **Histórico Vejez Excel** o **Histórico Invalidez Excel**.
2. Revisar carpeta, tabla y conexión; pulsar **Ejecutar**.
3. El motor enumera archivos y extrae su período. Dos archivos del mismo período
   detienen la carga para evitar una elección implícita.
4. Omite los períodos presentes en SQL. Lee, valida e inserta los nuevos mediante
   una transacción por archivo.
5. Compara completamente el contenido contra SQL antes del COMMIT y luego informa
   la confirmación. Revisar **Consola**, **Resumen** y **Log**.

Un encabezado requerido ausente o un conflicto de columnas causa error; no se
completa silenciosamente. Los archivos confirmados permanecen si falla otro.
El motor conserva su bloqueo transaccional por tabla y registra los errores SQL
por tipo, evitando volcar parámetros.

## Reposición excepcional

`--refresh-existing` repone sólo períodos con Excel disponible, crea un respaldo
SQL completo antes del primer cambio y verifica la correspondencia de columnas.
Los períodos sin fuente permanecen. No se deduplica por apariencia ni se borran
respaldos. Si SQL contiene datos que la fuente no representa, se detiene la reposición.

Las herramientas de ampliación y orden físico del documento técnico son tareas
de mantenimiento. Vejez e invalidez Excel no forman parte del lote TXT de cruces.

## Historial y comprobaciones

Las corridas están en `logs/EXCEL/VEJEZ/` y `logs/EXCEL/INVALIDEZ/`.
**Historial de logs** abre las ejecuciones previas; los acumulados antiguos están
en `ANTERIORES`. Ver [Historial de logs](HISTORIAL_LOGS.md).

Las pruebas de beneficios, esquema e interfaz usan datos sintéticos y conexiones
simuladas. La inspección de fuentes y los resultados SQL de intervenciones
anteriores son evidencias distintas. Consultar los informes locales correspondientes;
pytest por sí solo no acredita una carga PostgreSQL real.
