# Manual del operador

Actualizado: 1 de diciembre de 2026.

## Abrir el panel

1. Sincronizar la carpeta compartida completa.
2. Abrir **Panel.exe** desde la raíz de `CREACION_TABLAS_SQL`.
3. Esperar la preparación del entorno privado. Los siguientes inicios reutilizan
   el entorno disponible en el equipo.
4. Si se actualizó el programa, cerrar y volver a abrir el panel.

Conservar `distribucion/Panel_SQL_Windows/entorno.zip`, `aplicacion.zip` y sus
archivos de versión. No extraerlos manualmente ni ejecutar las herramientas de
`instalacion` para una operación habitual. Una descarga del código desde Git no
incluye esos paquetes; la entrega completa se describe en [Distribución Windows](DISTRIBUCION_WINDOWS.md).

## Preparar una carga

- Tener disponibles los archivos de entrada del período y formato correspondiente.
- Revisar la conexión en **Conexion PostgreSQL compartida** y utilizar las
  credenciales asignadas al operador. **Guardar en .env** conserva esa conexión;
  guardar no prueba acceso ni confirma una carga.
- Comprobar el proceso, esquema, tabla y carpeta de entrada antes de ejecutar.
- Usar **Carpeta...** para cambiar una entrada individual. Las rutas internas de
  la biblioteca compartida se adaptan al usuario del equipo.

Los procesos Excel y TXT conservan sus reglas propias. Un archivo con el mismo
nombre, un período existente y una versión idéntica no significan lo mismo para
todos los motores. Consultar la tabla de reglas del [README](../README.md#guía-de-operación-de-las-demás-tablas).

## Actualizar las tablas para cruces

El apartado **Actualizar tablas para cruces automáticos · TXT** reúne 11 procesos.
El mes pendiente y el mes de históricos se muestran automáticamente.

1. Dejar los archivos en las carpetas de cada proceso.
2. Pulsar **Revisar archivos**. Esta opción no carga SQL ni avanza el mes.
3. Revisar los faltantes y las rutas en **Resumen**.
4. Pulsar **Actualizar las 11 tablas** y atender la advertencia si ya hubo una ejecución.
5. Esperar el resultado completo. Con faltantes o errores, el mes permanece pendiente.

Al completar las 11 tablas se prepara automáticamente el mes siguiente. Cada
nueva ejecución sigue iniciándose mediante el botón. El panel no programa cargas
por horario ni ejecuta el proceso de cruces. Ver [el manual del lote](MANUAL_CRUCES_AUTOMATICOS.md).

## Ejecutar un proceso individual

1. Pulsar **Actualizar** si se incorporó una nueva versión del catálogo.
2. Buscar el proceso en la lista izquierda y seleccionarlo.
3. Revisar su destino y entrada en **Resumen**.
4. Pulsar **Ejecutar** o **Ejecutar histórico**, según corresponda.
5. Consultar **Consola**, **Resumen** y **Log** hasta que termine.

PAFE/MODPAFE tienen **Configurar fuentes y destino** y un selector de modo.
**Usar histórico guardado**, **Incorporar Excel actualizado**, **Sólo subir a
PostgreSQL**, **Recrear tabla SQL con respaldo** y **Reconstruir desde Excel**
realizan tareas distintas. Revisar sus efectos en la [guía PAFE/MODPAFE](../README.md#guía-de-operación-de-pafe-y-modpafe).
La casilla **Cargar PostgreSQL** controla la etapa SQL de esos dos procesos.

Vejez e invalidez usan el motor directo con avance por archivo. Los demás
notebooks ejecutados desde el panel guardan una copia de la fuente y, cuando
terminan, un cuaderno con sus salidas en el historial de esa corrida.

## Interpretar el resultado

| Mensaje | Significado y acción |
| --- | --- |
| Cargado / COMMIT confirmado | El motor confirmó la escritura de esas filas o archivos. |
| Omitido | Leer el motivo: puede existir en SQL, estar fuera de selección o no tener filas válidas. |
| Pendiente / sin COMMIT | El proceso no confirmó su carga. Revisar la etapa y reintentar lo pendiente. |
| INCOMPLETO | El lote de cruces tiene faltantes o errores y conserva su mes. |
| EN ESPERA DEL PERÍODO | Todavía no llega el mes pendiente; se revisaron archivos sin cargar SQL. |
| Sin archivos nuevos | En ese reintento se reconocieron archivos ya confirmados, o el motor informa existencia previa. |
| Error o interrupción | Revisar el detalle antes de repetir; las cargas con COMMIT anteriores pueden permanecer. |

Una preparación local, la lectura de un archivo o la barra de avance no equivalen
por sí solas a una carga SQL. La actualización de tablas tampoco actualiza por sí
sola Power BI ni otros sistemas.

## Encontrar ejecuciones anteriores

Abrir **Historial de logs** en el menú superior. Elegir tipo de archivo, proceso
y fecha. **Abrir log** abre el registro del proceso seleccionado o del lote recién
ejecutado. El historial conserva la consola y el resultado de cada corrida.
Los registros anteriores a esta organización están en `ANTERIORES`.

**Detener** interrumpe la ejecución activa. No deshace los COMMIT que ya se hayan
confirmado. El lote conserva el progreso registrado y puede reintentar lo pendiente.
Ver [Historial de logs](HISTORIAL_LOGS.md) para interpretar los archivos guardados.
