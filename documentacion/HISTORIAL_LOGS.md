# Historial de ejecuciones y logs

Actualizado: 1 de diciembre de 2026.

## Abrir y localizar una ejecución

El menú **Historial de logs** abre `logs` en el proyecto compartido. Dentro se
elige el tipo de entrada, el proceso y el archivo identificado por fecha y hora.
**Abrir log** abre el registro de la corrida actual o el último del proceso seleccionado.

| Carpeta | Contenido |
| --- | --- |
| `TXT` | BAC, CEV, PENSPOTBEN, TAPS, No Concesiones, cotizaciones, SONDA, COD51 TXT y lote de cruces |
| `EXCEL` | Vejez, invalidez y revisión COD51 Excel |
| `EXCEL_Y_TXT` | PAFE y MODPAFE |
| `MANTENIMIENTO` | Validaciones, pruebas aisladas, organización y depuración |
| `SIN_CLASIFICAR/ANTERIORES` | Logs antiguos cuyo proceso no pudo identificarse con certeza |

Ejemplos de carpetas: `logs/TXT/TAPS/`, `logs/TXT/NO_CONCESIONES/`,
`logs/EXCEL/COD51_REVISION/` y `logs/EXCEL_Y_TXT/PAFE/`.

## Archivos de una corrida del panel

El identificador tiene fecha y hora de Chile, fracción de segundo y un sufijo
único. El nombre no se reutiliza en la siguiente ejecución.

| Archivo | Para qué sirve |
| --- | --- |
| `IDENTIFICADOR.log` | Mensajes del motor. |
| `IDENTIFICADOR.consola.log` | Consola completa recibida por el panel, incluidas salidas y errores del proceso. |
| `IDENTIFICADOR.resumen.txt` | Resumen final legible. |
| `IDENTIFICADOR.json` | Proceso, inicio, fin, estado y contexto de la ejecución. No contiene la clave SQL. |
| `IDENTIFICADOR.fuente.ipynb` | Copia del notebook al iniciar una ejecución individual desde el panel. |
| `IDENTIFICADOR.ipynb` | Notebook con sus salidas cuando nbconvert termina su ejecución. |

La vista **Log** del panel puede mostrar sólo el tramo final para mantener ágil
la interfaz. El archivo del historial y la consola guardada conservan el contenido
escrito. El indicador **Conservar cada ejecución en el historial** permanece activo.
Las ejecuciones directas de notebooks asignan un nuevo log, y los motores respetan
una ruta de log explícita cuando el invocador la proporciona.

## Estados y límites

- `EN_CURSO`: se creó el registro y todavía no se guardó su cierre. También puede
  quedar así tras cerrar forzosamente el panel o apagar el equipo.
- `OK` o `correcto`: el proceso terminó según su resumen. Comprobar los mensajes
  de COMMIT para distinguir carga SQL de preparación o revisión local.
- `Con error` o `ERROR`: falló el proceso o quedó incompleto según el motor.
- `INTERRUMPIDO`: se solicitó detenerlo o se registró una interrupción.
- `NO_INICIADO`: no pudo arrancar Python; se conserva el motivo.
- `En espera`: aún no corresponde el mes pendiente del lote; no se cargó SQL.

Los logs y resúmenes son evidencia de lo informado por los motores. No sustituyen
una comprobación SQL cuando hubo una desconexión durante el COMMIT. Los registros
pueden incluir nombres de fuentes y mensajes de validación; conservarlos dentro
de las ubicaciones autorizadas del equipo.

## Registros anteriores y limpieza

Los logs acumulados previos se trasladaron a `ANTERIORES` por proceso verificando
SHA-256. Los encontrados en el perfil local del portable se copiaron al historial
compartido y se conservaron sus originales locales.

La limpieza de `outputs` del 1 de diciembre de 2026 retiró 204 archivos de pruebas,
capturas y copias de validación. Conservó 14 evidencias y comprobó 372 archivos
protegidos. Los planes, rutas, hashes y resultados están en
`logs/MANTENIMIENTO/limpieza_outputs/`. Son resultados de esa revisión, no una
instrucción para eliminar automáticamente nuevos archivos en el futuro.

Conservar históricos, manifiestos, versiones, resultados, fuentes y respaldos.
El procedimiento para revisar futuras limpiezas está en [Mantenimiento](MANTENIMIENTO.md).
