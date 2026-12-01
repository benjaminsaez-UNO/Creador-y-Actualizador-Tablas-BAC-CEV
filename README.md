# Panel de cargas SQL de Beneficios

Actualizado: **1 de diciembre de 2026**.

- [Índice de manuales](documentacion/README.md).
- [Manual del operador](documentacion/MANUAL_OPERADOR.md).
- [Actualización mensual para cruces](documentacion/MANUAL_CRUCES_AUTOMATICOS.md).
- [Historial de ejecuciones y logs](documentacion/HISTORIAL_LOGS.md).
- [Mantenimiento y publicación](documentacion/MANTENIMIENTO.md).

La entrega operativa se abre con **Panel.exe** y sus paquetes internos. Git conserva
fuentes, pruebas y documentación; no incluye credenciales, datos, logs, respaldos
ni los binarios generados. Un clon requiere preparar su entorno de desarrollo
o disponer de la distribución portable completa.

La revisión COD51 desde Excel usa ahora una sola tabla SQL: `hist_cod51_revision`.
El proceso COD51 TXT tiene su propio destino, `reportcod51`. La migración y el
respaldo local están descritos en [COD51 tabla única](documentacion/COD51_TABLA_UNICA.md).

Abrir únicamente **Panel.exe**, ubicado en esta carpeta. Los procesos y sus dependencias están
organizados en carpetas. Si el panel estaba abierto durante la organización,
cerrarlo y abrirlo otra vez.

| Carpeta | Contenido |
| --- | --- |
| `procesos/beneficios` | BAC, CEV, vejez, invalidez, PENSPOTBEN, TAPS y no concesiones |
| `procesos/cotizaciones` | Cotizaciones informadas y revisión de archivos de prueba |
| `procesos/sonda` | Anualidad BAC, cálculo CEV, potenciales y cotizaciones de SONDA |
| `procesos/cod51` | Respuestas TXT y revisión con observaciones desde Excel |
| `procesos/pafe` | Históricos PAFE y MODPAFE desde Excel y TXT |
| `motor` | Código compartido utilizado por los procesos y la interfaz |
| `src` / `assets` | Interfaz y recursos gráficos |
| `logs` | Historial completo por tipo de archivo, proceso y fecha de ejecución |
| `outputs` | Históricos persistentes, versiones, resultados y respaldos que deben conservarse |
| `documentacion` | Reglas, detalle de cargas, organización y distribución |
| `instalacion` | Construcción y verificación del paquete; sólo mantenimiento |
| `scripts` / `tests` | Mantenimiento y pruebas de desarrollo |
| `archivo_no_operativo` | Respaldo anterior, muestras auxiliares y documentación anterior |

## Operación

1. Abrir el panel y pulsar **Actualizar**.
2. Seleccionar el proceso por su nombre descriptivo.
3. Revisar tabla, esquema, carpeta de entrada y conexión.
4. Pulsar **Ejecutar**. Consultar **Consola**, **Log** y **Resumen**.

Los cuadernos cambiaron de nombre; las tablas SQL y reglas de negocio conservan
su significado. `procesos/catalogo.json` registra los nombres anteriores y las
nuevas rutas. Los cuadernos con sufijo `_ejecutado` no se listan como procesos.
La interfaz sigue ejecutando directamente los motores de PAFE/MODPAFE y
vejez/invalidez; los demás procesos se ejecutan como notebooks.

## Actualizar tablas para cruces automáticos

Abrir **Panel.exe** y usar el apartado **Actualizar tablas para cruces automáticos · TXT**.
El mes del proceso se administra automáticamente. SONDA y TAPS usan ese mes;
los demás históricos y COD51 usan el anterior. Por ejemplo, proceso **202701**:
SONDA/TAPS **202701**, históricos/COD51 **202612**. En la primera apertura se
conserva el mes configurado anteriormente, o se toma el mes actual de Chile si
no había configuración. Los campos muestran el mes pendiente y no requieren edición.

1. Dejar los archivos en las carpetas de entrada de cada proceso. Se respetan
   las carpetas personalizadas mediante **Carpeta...** del proceso individual.
2. Pulsar **Revisar archivos** para comprobar las 11 fuentes sin cargar PostgreSQL.
3. Revisar los faltantes y los períodos. Se selecciona por el período del nombre
   del archivo, con las extensiones de texto admitidas por cada proceso (`.txt`,
   `.uno` y, donde corresponda, `.rutcsv`). El archivo más reciente se muestra
   como referencia; su fecha de modificación no cambia el período solicitado.
4. Pulsar **Actualizar las 11 tablas**. Los procesos se ejecutan en secuencia.
   Si falta alguno o falla su carga, se identifica y se continúa con los demás.
   Si ya hubo una ejecución, aparece una advertencia con los meses que se revisarán;
   puede cancelarse antes de iniciar. Si aún no llega el mes pendiente, sólo se
   revisan archivos y se informa **EN ESPERA DEL PERÍODO**, sin ejecutar cargas SQL.
5. Consultar **Resumen**, **Consola** y **Log**. Un lote con faltantes o errores
   queda **INCOMPLETO**. **Abrir log** abre el registro de esa ejecución en
   `logs/TXT/ACTUALIZACION_CRUCES/` del proyecto compartido.

El período SONDA y TAPS se aplica a **Anualidad BAC SONDA**, **Cálculo CEV
SONDA**, **Potenciales SONDA** e **Histórico TAPS**. El otro período se aplica a **Histórico BAC**,
**Histórico CEV**, **Histórico PENSPOTBEN TXT**, **Histórico Cotizaciones Informadas
TXT**, **Histórico Cotizaciones SONDA TXT**, **Histórico No Concesiones**
y **COD51 Respuestas TXT**. No se ejecutan procesos Excel ni
PAFE/MODPAFE, ni el proceso de cruces en sí.

Se mantienen las reglas de cada actualizador: las cargas incrementales omiten
archivos o períodos ya presentes en SQL; COD51 TXT reemplaza el período elegido
en `reportcod51`. Si hay variantes del mismo período, cada motor conserva su
criterio vigente de selección y lo registra. Un archivo vacío o sin filas válidas
impide declarar completo el lote. Los resultados distinguen **COMMIT confirmado**,
omitidos por existencia previa, faltantes y errores. Detener el lote conserva
las cargas que ya hayan confirmado COMMIT. El seguimiento se guarda por usuario
en `cruces_estado.json`, junto a las preferencias del panel, y conserva los resultados
de cada mes. Al reintentar un lote incompleto se omiten las cargas confirmadas
con exactamente los mismos archivos (comprobados mediante SHA-256), incluyendo COD51;
se reintentan los pendientes o aquellos cuyos archivos cambiaron, aplicando las
reglas del motor correspondiente. **Revisar archivos** no avanza el mes.

Sólo cuando los 11 procesos quedan correctos se avanza una vez al mes siguiente.
Completar diciembre pasa a enero y calcula diciembre para los históricos.
Si falta algún archivo o hay errores, se conserva el mes pendiente; una interrupción
conserva el progreso ya registrado. El panel no ejecuta trabajos por horario:
el operador sigue pulsando el botón para iniciar cada revisión o carga.

## Historial de logs

El menú **Historial de logs** abre la carpeta `logs` del proyecto compartido.
Los registros se ordenan por tipo de entrada y proceso:

| Carpeta | Procesos |
| --- | --- |
| `logs/TXT/` | BAC, CEV, PENSPOTBEN, TAPS, No Concesiones, cotizaciones, SONDA, COD51 TXT y actualización conjunta |
| `logs/EXCEL/` | Vejez, invalidez y revisión COD51 Excel |
| `logs/EXCEL_Y_TXT/` | PAFE y MODPAFE |
| `logs/MANTENIMIENTO/` | Verificaciones, organización y limpieza |
| `logs/SIN_CLASIFICAR/` | Registros antiguos cuyo origen no pudo identificarse con certeza |

Cada ejecución del panel crea archivos con un identificador único de fecha, hora
y sufijo aleatorio. Por ejemplo, dentro de `logs/TXT/BAC/`:

- `20261201_123456_123456_a1b2c3.log`: registro del motor.
- El mismo nombre con `.consola.log`: salida completa de la consola.
- `.resumen.txt` y `.json`: resultado, inicio, fin y estado de esa ejecución.
- `.fuente.ipynb`: cuaderno original conservado al iniciar una ejecución individual.
- `.ipynb`: cuaderno con sus salidas, cuando la ejecución mediante notebook termina.

Las ejecuciones anteriores permanecen disponibles; los nombres no se reutilizan.
Los errores, las interrupciones y los fallos de arranque también quedan registrados.
Una ejecución interrumpida sin cierre del panel conserva al menos el log y la consola
ya escritos; su metadata puede permanecer `EN_CURSO`. Los logs acumulados anteriores
se conservan en la subcarpeta `ANTERIORES` de cada proceso. El lote de cruces guarda
su registro general y un registro individual por cada actualizador que ejecuta.
Los notebooks ejecutados por el panel se guardan en el historial y conservan su fuente.

`outputs` mantiene históricos persistentes, versiones, resultados y respaldos.
La depuración retira únicamente pruebas y capturas verificadas como descartables;
su inventario y comprobaciones SHA-256 quedan en `logs/MANTENIMIENTO/limpieza_outputs/`.

## Guía de operación de PAFE y MODPAFE

Esta guía permite ejecutar ambos históricos desde **Panel.exe**, sin usar terminal,
programar ni abrir los notebooks. Los nombres de opciones corresponden al panel.

### 1. Qué proceso elegir y qué resultado produce

| Proceso | Qué contiene | Tabla de destino predeterminada |
| --- | --- | --- |
| Histórico PAFE | Registros de Pensión Autofinanciada de Referencia informados en el Excel histórico y en archivos de intercambio PAFE | `sbox_sopben.hist_pafe` |
| Histórico MODPAFE | Eventos de modificación de PAFE y otros eventos informados en MODPAFE, como anualidad, pérdida del derecho o cambio de entidad | `sbox_sopben.hist_modpafe` |

Se ejecutan **por separado**: terminar PAFE no ejecuta MODPAFE. Cada proceso usa
sus propias fuentes y conserva sus opciones de configuración.

El trabajo tiene dos etapas:

1. **Preparación local:** leer las fuentes que correspondan al modo elegido,
   validar y conservar una versión del histórico en el equipo. El archivo
   principal es Parquet: una tabla que utiliza el programa; no hay que abrirla
   ni editarla manualmente.
2. **Carga PostgreSQL:** enviar ese histórico a la base de datos, si está marcada
   **Cargar PostgreSQL**. PostgreSQL es el servidor donde quedan las tablas que
   consumen otros procesos y consultas.

Un histórico conserva eventos: una persona puede tener varias filas por períodos,
causales o modificaciones. **La cantidad de filas no equivale a personas únicas.**
Estos procesos almacenan antecedentes; no seleccionan por sí solos una PAFE
vigente única por persona ni suman sus eventos como un monto vigente.

### 2. Qué tener preparado antes de ejecutar

- La carpeta completa del programa sincronizada y disponible en el equipo.
- El Excel del histórico correspondiente, cuando se deba crear la base local,
  incorporar novedades del Excel o reconstruirla. Elegir PAFE para PAFE y
  MODPAFE para MODPAFE; conservar las fuentes originales.
- La carpeta con los archivos de intercambio que se incorporarán, si hay novedades
  de este tipo. PAFE y MODPAFE deben tener sus carpetas identificadas por separado.
- Una carpeta de salida con permiso de escritura. Si ya existe un histórico
  preparado, usar la misma salida para continuar desde esa versión.
- Para cargar al servidor: conexión a la red corporativa o VPN cuando corresponda,
  servidor, puerto, base de datos, usuario y clave entregados por el responsable.
  El usuario necesita permisos de lectura y escritura en el destino; crear o
  recrear tablas requiere permisos adicionales que debe revisar el administrador.

En otro equipo, comprobar las rutas: una carpeta de OneDrive puede tener una ruta
distinta. El programa distribuido guarda sus resultados por usuario en
`%LOCALAPPDATA%/UnoAFP/PanelSQL`; no incorpora los históricos del desarrollador.
PAFE/MODPAFE usan ahora por defecto `outputs/historicos_pafe` del proyecto
compartido. El panel localiza esa carpeta desde la biblioteca sincronizada de
cada usuario, sin depender de la ruta `C:\Users\...` de quien configuró el proceso.
Un operador nuevo puede continuar desde el histórico compartido ya publicado.

### 3. Apartado «Resumen» de la parte superior

| Campo | Qué significa y qué revisar |
| --- | --- |
| Proceso | El histórico seleccionado. Verificar si corresponde a PAFE o MODPAFE antes de ejecutar. |
| Tabla | Nombre de la tabla de base de datos asociada al proceso. |
| Esquema | Agrupación de tablas dentro de la base; el destino habitual es `sbox_sopben`. |
| Input / Carpeta... | Entrada general del catálogo de procesos. Para PAFE/MODPAFE, las rutas se ajustan en **Configurar fuentes y destino**. |
| Log | Ubicación del registro de ejecución; permite revisar lo ocurrido y entregar antecedentes ante un error. |

Para PAFE/MODPAFE, revisar siempre el destino efectivo en **Configuración PAFE**.
Al iniciar, la **Consola** también muestra `Destino: esquema.tabla` con los valores
que se usarán en esa ejecución.

### 4. Apartado «Conexion PostgreSQL compartida»

Esta conexión se utiliza para las cargas del panel. «Compartida» significa que
los procesos del panel usan esos datos de conexión; cada operador debe utilizar
sus credenciales asignadas.

| Campo o botón | Qué debe ingresar o hacer el operador |
| --- | --- |
| Servidor | Dirección del servidor PostgreSQL entregada por el responsable. |
| Puerto | Puerto de acceso entregado junto con la conexión. |
| Base de datos | Nombre de la base que contiene el esquema de destino. |
| Usuario | Cuenta autorizada para realizar las cargas. |
| Clave | Contraseña de esa cuenta; se muestra oculta en pantalla. |
| Guardar en .env | Conserva la conexión para próximas aperturas. En el ejecutable distribuido se guarda en el entorno local del usuario. El archivo es texto plano y debe tratarse como una credencial. |

Guardar la conexión no prueba el acceso ni carga registros. Una clave correcta
puede no ser suficiente si falta red o permiso sobre la tabla. No pegar claves
en capturas, reportes o mensajes de soporte.

### 5. Apartado «Configurar fuentes y destino» / «Configuración PAFE»

El botón **Configurar fuentes y destino** abre la pestaña **Configuración PAFE**.
Aunque la pestaña tenga ese nombre, también configura MODPAFE cuando ese es el
proceso seleccionado. Los botones **...** permiten buscar el archivo o carpeta.

| Campo | Uso y comprobación |
| --- | --- |
| Excel inicial / actualizado | Archivo `.xlsx` o `.xlsm` utilizado como base o para incorporar novedades. En la primera carga se lee su estructura y se conserva el contenido original. |
| Carpeta TXT | Carpeta donde se buscan los archivos de intercambio del tipo seleccionado. Confirmar que contiene todos los archivos que se quieren procesar en ese lote. |
| Salida de históricos | Carpeta que conserva la base local, versiones, reportes y registro de archivos incorporados. El motor crea dentro `pafe` o `modpafe`; seleccionar la carpeta común superior. |
| Esquema SQL | Esquema de destino, habitualmente `sbox_sopben`. |
| Tabla SQL | `hist_pafe` para PAFE o `hist_modpafe` para MODPAFE, salvo indicación expresa del responsable. |

Las rutas de Excel, TXT y salida que pertenecen a `REPO BENEFICIOS - Documentos`
se adaptan a la ubicación sincronizada de esa biblioteca en cada equipo. Se
conserva la estructura interior de carpetas, incluido el nombre de su propietario
dentro de «Carpetas personales»; ese nombre no se sustituye por el del operador.
Abrir siempre `Panel.exe` desde el proyecto compartido y esperar la sincronización
completa antes de ejecutar. Las rutas manuales fuera de la biblioteca se respetan.

La salida vacía predeterminada del portable anterior se corrige automáticamente
al seleccionar PAFE o MODPAFE. Si esa salida local ya contiene un histórico publicado,
se conserva para no ocultar datos existentes; elegir expresamente la salida compartida
si se quiere trabajar con ella. El cambio de ruta no fusiona históricos diferentes.

Mantener la salida separada de la carpeta de los Excel originales. Cambiarla por
una carpeta vacía hace que el programa no encuentre la base que estaba usando.
Conservar completos sus archivos; el registro de cargas permite reconocer las
fuentes ya procesadas. Las rutas, el modo y las opciones se guardan por histórico
al preparar su ejecución. Coordinar un solo operador a la vez sobre un mismo
histórico compartido y esperar a que OneDrive termine de sincronizar al cambiar
de equipo: el bloqueo local del proceso no coordina equipos distintos mediante la nube.
La interfaz exige completar los cinco campos incluso
en los modos que sólo utilizan el histórico local y el destino SQL.

La detección automática de archivos de intercambio acepta nombres como:

- PAFE: `aV_pafe202611.txt`.
- MODPAFE: `aIII_modpafe202611.txt`.

`202611` significa noviembre de 2026: cuatro dígitos de año y dos de mes. Se
acepta cualquier extensión simple y no se distinguen mayúsculas de minúsculas;
el contenido debe respetar el formato técnico. Los archivos con otro patrón de
nombre no se seleccionan automáticamente. No basta con que estén en la carpeta
para considerarlos cargados. El período de cada registro debe coincidir con el
nombre del archivo.

### 6. Selector de modo: qué hace cada opción

#### Usar histórico guardado

Es el modo inicial del panel. Si no existe una base local, la crea desde el Excel
configurado. Si ya existe, la reutiliza **sin volver a leer el Excel**, aunque ese
archivo haya cambiado. Después busca e incorpora archivos TXT nuevos de la carpeta.

Usarlo para la primera carga o para continuar agregando TXT a una base existente.
Si está marcada **Cargar PostgreSQL**, al terminar la preparación local sincroniza
el resultado con el servidor.

#### Incorporar Excel actualizado

Requiere una base local existente. Compara el Excel con esa base, incorpora
eventos nuevos válidos y también procesa los TXT nuevos de la carpeta configurada.
Sirve, por ejemplo, cuando se agregaron filas al Excel de un nuevo mes; también
puede incorporar eventos de un período histórico faltante.

La comparación conserva el historial:

- Las filas ya conocidas se omiten.
- Los eventos nuevos válidos se agregan. Las copias exactas de un mismo evento
  nuevo dentro del Excel se reportan y se incorpora una sola.
- Los cambios de monto, nombre u otros datos de un evento conocido, los cambios
  auxiliares y los conflictos se dejan para revisión, sin sobrescribir la fila anterior.
- Las filas que desaparecieron del Excel permanecen en el histórico.

Revisar `excel_pendientes.csv` y `excel_comparacion.csv` en la ruta de reportes
indicada por la ejecución. Terminar correctamente puede dejar pendientes: eso
significa que el proceso preservó esas diferencias para revisión. Si está marcada
**Cargar PostgreSQL**, se envía la versión local resultante.

#### Sólo subir a PostgreSQL

Utiliza la versión local ya preparada. **No lee Excel ni incorpora TXT.** Requiere
que exista un histórico válido en la salida configurada. La casilla de carga queda
marcada y no se puede desactivar en este modo.

Usarlo cuando la preparación local ya terminó y falta subirla, o cuando falló la
conexión SQL después de haberse publicado correctamente el histórico local.
La sincronización inserta identidades de origen nuevas, omite las ya existentes
y puede actualizar campos derivados que hayan cambiado. Conserva los datos fuente
y los identificadores existentes. No elimina filas SQL por faltar en la versión local.

#### Recrear tabla SQL con respaldo

Utiliza el histórico local completo, sin releer Excel ni TXT. Cuando existe una
tabla anterior compatible con este mecanismo, la conserva con otro nombre, crea
la tabla nueva y carga el histórico. Si la tabla de destino no existe, la crea.
La casilla **Cargar PostgreSQL** queda obligatoriamente activada.

Es una operación de mantenimiento para una recarga completa o un cambio de
estructura indicado por el responsable. Antes de usarla, comprobar que la versión
local contiene todos los eventos necesarios. Los IDs de la nueva tabla se generan
de nuevo; no deben suponerse iguales a los de la tabla anterior.

La recreación se confirma en una transacción por tabla: ante un fallo durante esa
transacción se revierte el cambio. Si existen vistas o claves foráneas dependientes,
el proceso se detiene para revisión. PAFE y MODPAFE se confirman por separado.
Al terminar, registrar el nombre del respaldo que muestra el resultado y conservarlo.
Después de una ejecución correcta, el panel vuelve a **Sólo subir a PostgreSQL**;
la recreación tampoco se guarda como modo inicial de la siguiente carga.

#### Reconstruir desde Excel

Crea una nueva base local a partir del Excel seleccionado y reinicia el registro
de fuentes de esa base. Conserva las versiones locales anteriores. Luego procesa
los TXT detectados en la carpeta configurada.

Usarlo sólo cuando se haya decidido rehacer la base local. **Los TXT incorporados
en versiones anteriores deben estar nuevamente disponibles en la carpeta para
formar parte de la nueva versión.** No sustituye a «Incorporar Excel actualizado»
para la actualización habitual. Un cambio de encabezados respecto de la base
anterior detiene la reconstrucción y requiere revisión del responsable técnico.

Si está marcada **Cargar PostgreSQL**, después ejecuta una sincronización normal.
Esta opción no recrea la tabla SQL ni borra las filas que ya tenga el servidor;
«Recrear tabla SQL con respaldo» es una operación diferente.

### 7. Casilla «Cargar PostgreSQL»

- **Marcada:** prepara el histórico según el modo elegido y luego intenta la carga
  al servidor. Es el valor inicial, pero se recuerda la selección de cada histórico.
- **Desmarcada:** procesa y guarda únicamente en el equipo; no se conecta a
  PostgreSQL. Se puede preparar el histórico y subirlo después con **Sólo subir a PostgreSQL**.
- En **Sólo subir a PostgreSQL** y **Recrear tabla SQL con respaldo**, permanece
  marcada porque la finalidad de esos modos es escribir en el servidor.

Un resultado local correcto no confirma una carga SQL. Para dar por terminada
una carga al servidor debe aparecer **COMMIT PostgreSQL confirmado** para el
destino esperado. «COMMIT» significa que la base confirmó los cambios.

### 8. Botones y pestañas de seguimiento

| Elemento | Para qué sirve |
| --- | --- |
| Actualizar | Vuelve a listar los procesos disponibles del panel; no actualiza los registros de PAFE/MODPAFE. |
| Ejecutar histórico | Inicia el proceso seleccionado con las rutas, modo y conexión configurados. |
| Detener | Interrumpe el proceso. Después hay que revisar el log y la confirmación SQL antes de decidir qué reintentar; las etapas locales ya publicadas pueden permanecer. |
| Abrir log | Abre el archivo de registro para revisarlo o conservar evidencia. |
| Abrir notebook | Abre la alternativa Jupyter para trabajo técnico; no es necesario para operar desde el panel. |
| Consola | Muestra el avance de la ejecución, destino, modo, archivos y mensajes de confirmación o error. |
| Resumen | Presenta el resultado al finalizar; revisar estado, cantidades y cualquier error. Es distinto del recuadro superior con los datos del proceso. |
| Log | Permite consultar el registro de esa corrida en `logs/EXCEL_Y_TXT/PAFE/` o `logs/EXCEL_Y_TXT/MODPAFE/`. |
| Detalle | Muestra la descripción y datos del proceso seleccionado; no confirma que se haya ejecutado. |
| Configuración PAFE | Contiene las fuentes, salida local y destino SQL del histórico seleccionado. |

La barra de progreso muestra actividad; no representa necesariamente un porcentaje
calculado. Durante la ejecución se bloquean la selección de proceso y sus controles.
La opción general de guardar la ejecución en el mismo notebook está deshabilitada
para estos históricos: el panel utiliza el motor y deja la evidencia en logs y reportes.

### 9. Pasos según la tarea que se necesita hacer

| Situación | Modo que corresponde |
| --- | --- |
| Primera ejecución en una salida sin histórico | **Usar histórico guardado**: crea la base con el Excel y procesa los TXT disponibles. |
| Llegaron TXT y el Excel no tiene novedades que incorporar | **Usar histórico guardado**. |
| El Excel fue actualizado y ya existe base local | **Incorporar Excel actualizado**. Revisar pendientes después. |
| La base local está preparada y sólo falta enviarla al servidor | **Sólo subir a PostgreSQL**. |
| Hay que rehacer la base local por una instrucción de mantenimiento | **Reconstruir desde Excel**, reuniendo también los TXT que deban conservarse en la nueva versión. |
| Hay que reemplazar la estructura SQL conservando respaldo | **Recrear tabla SQL con respaldo**, con el histórico local completo y revisado. |

Secuencia de una carga habitual:

1. Abrir **Panel.exe**, pulsar **Actualizar** y seleccionar PAFE o MODPAFE.
2. Entrar a **Configurar fuentes y destino** y comprobar los cinco campos.
3. Elegir el modo de la tabla anterior y revisar **Cargar PostgreSQL**.
4. Si se cargará al servidor, revisar los datos de conexión y el destino.
5. Pulsar **Ejecutar histórico** una sola vez y seguir la **Consola**.
6. Al terminar, revisar **Resumen**, los archivos omitidos/rechazados/pendientes
   y las cantidades. Para carga SQL, localizar **COMMIT PostgreSQL confirmado**.
7. Conservar la ruta del reporte, el identificador de carga y, si corresponde,
   el nombre del respaldo. Repetir la secuencia para el otro histórico si también corresponde.

### 10. Cómo interpretar resultados y resolver incidencias

| Mensaje o resultado | Significado y siguiente acción |
| --- | --- |
| Insertadas | Filas nuevas agregadas a SQL. Comparar con las novedades esperadas. |
| Actualizadas / derivadas actualizadas | Se actualizaron campos calculados o normalizados; no significa que se hayan corregido los datos originales de la fuente. |
| Omitidas en SQL | Identidades ya presentes, sin cambios derivados que aplicar. Cero insertadas puede ser correcto al repetir una carga. |
| `omitido_sha256` | El contenido del archivo ya estaba registrado localmente. SHA-256 es una huella de contenido: renombrar una copia idéntica no la convierte en una fuente nueva. |
| Pendientes del Excel | Filas o diferencias que necesitan revisión; consultar `excel_pendientes.csv`, sin asumir que se incorporaron. |
| Archivo rechazado / lote TXT cancelado | Falló una validación. No se incorporan las novedades de ese lote, incluidas las del Excel actualizado si se procesaron juntas. Revisar `rechazados.csv` y `cargas.json` del intento. |
| No hay histórico persistente / falta la tabla persistente | La salida seleccionada no contiene una base local válida. Revisar la ruta o crear la base con **Usar histórico guardado**. |
| Cambió la estructura o los encabezados del Excel | Detener la operación y entregar el archivo y log al responsable técnico para revisar el mapeo. No renombrar columnas por aproximación. |
| Error de conexión, autenticación o permisos SQL | Revisar red y conexión con el responsable. Si la base local quedó preparada, reintentar con **Sólo subir a PostgreSQL**. |
| `pendiente COMMIT` / `todavía sin COMMIT` | Hay trabajo en curso, pero la escritura SQL aún no está confirmada. Esperar el resultado final. |
| `COMMIT PostgreSQL confirmado` | Los cambios de esa tabla fueron confirmados por el servidor. Revisar también cantidades y pendientes locales. |
| `Sólo procesamiento local: no se conectó a PostgreSQL` | Terminó la etapa local; para cargar al servidor hace falta una ejecución posterior de **Sólo subir a PostgreSQL**. |

Los errores TXT pueden deberse al largo de registro, códigos o fechas inválidos,
o a diferencias entre el período del nombre y el contenido. Corregir la fuente
con su responsable y reintentar; no editar el histórico generado. La carga inicial
del Excel conserva las anomalías heredadas y las reporta; no equivale a certificar
que todos sus datos de negocio estén correctos.

La publicación local y la confirmación SQL son etapas separadas. Si se creó una
base inicial antes de un rechazo TXT, esa base puede haber quedado publicada. Si
falla SQL después de preparar el histórico, la versión local no se pierde. Ante
una interrupción sin confirmación, revisar la evidencia y reintentar la sincronización:
el motor verifica las identidades de origen antes de insertar otra vez.

### 11. Archivos que se conservan y lectura de montos

Bajo **Salida de históricos**, cada tipo tiene su carpeta `pafe` o `modpafe`:

- `CURRENT.json`: indica la versión local que el programa considera vigente.
  «Vigente» aquí se refiere a la versión de archivos, no al derecho de una persona.
- `versiones/<identificador>/`: histórico Parquet, esquema, registro de fuentes y
  reportes de esa publicación. No eliminar versiones para intentar resolver errores.
- `intentos/<identificador>/`: evidencia de los archivos evaluados, incluidos los
  omitidos, rechazados y pendientes, aunque no se haya publicado una nueva versión.
- En PAFE, `catalogo_origen.json`: correspondencias aprobadas para estandarizar
  ORIGEN. Su mantenimiento corresponde al responsable de las reglas.

En la actualización normal no se sobrescriben eventos fuente ni se eliminan filas
por coincidir en RUN. Los TXT de contenido distinto pueden contener eventos
coincidentes: se conservan y reportan para revisión. No borrar filas por apariencia.

Los montos tienen dos decimales implícitos en las fuentes: por ejemplo, Excel
`568` representa **5,68 UF**, y TXT `000700` representa **7,00 UF**. El motor hace
esa conversión una sola vez. Las columnas principales SQL `pafe_en_uf` o
`monto_pafe_uf` ya contienen el valor normalizado; no dividirlas nuevamente por 100.
El signo se conserva en una columna separada. ORIGEN original se preserva y su
clasificación estandarizada se entrega en `homologacion_origen`, cuando corresponde.
El operador no necesita modificar factores, catálogos ni archivos internos.

El detalle técnico, las reglas de validación y los mapeos de columnas están en
[Históricos PAFE y MODPAFE](documentacion/HISTORICOS_PAFE.md).

## Guía de operación de las demás tablas

Los siguientes apartados cubren los otros **15 procesos** del panel. Todos se
ejecutan desde **Panel.exe**. El esquema predeterminado es `sbox_sopben`: por
ejemplo, `hist_bac` significa `sbox_sopben.hist_bac` en esta guía.
Los comportamientos descritos corresponden a la configuración actual de los
procesos; los parámetros internos de los notebooks son de mantenimiento.

### 1. Controles comunes y preparación de la carga

| Apartado | Qué debe hacer el operador |
| --- | --- |
| Filtrar notebooks | Escribir parte del nombre, como vejez, cotizaciones o COD51, para localizar el proceso. El filtro sólo cambia la lista visible. |
| Lista de procesos | Seleccionar el proceso correspondiente al origen y tipo de archivo recibido. Una selección no ejecuta los demás procesos de la misma familia. |
| Resumen superior | Comprobar proceso, tabla, esquema, Input y ubicación del log antes de ejecutar. |
| Input / Carpeta... | Elegir la carpeta de archivos fuente de ese proceso. Se recuerda por proceso. Para estos 15 procesos, éste es el control de entrada que corresponde utilizar. |
| Conexion PostgreSQL compartida | Revisar servidor, puerto, base, usuario y clave. **Guardar en .env** conserva la conexión; no ejecuta ni valida una carga. |
| Python | El ejecutable distribuido prepara su intérprete privado. El operador no necesita buscar una instalación personal ni cambiar esta ruta para una carga habitual. |
| Conservar cada ejecución en el historial | Siempre activo. Guarda los logs y una copia del notebook por corrida, sin reemplazar el original. Las cargas SQL dependen del proceso y sus opciones. |
| Ejecutar | Inicia la carga del proceso seleccionado. A diferencia de PAFE/MODPAFE, estos apartados no tienen el selector de cinco modos ni su casilla de carga SQL. |
| Detener | Interrumpe el trabajo. Revisar el log antes de reintentar: puede haber cambios ya confirmados. |
| Abrir notebook | Abre el cuaderno para revisión técnica. No es necesario abrirlo para ejecutar desde el panel. |
| Abrir log | Abre el registro persistente con el avance, advertencias y resultado. |

La carpeta de entrada debe estar disponible en el equipo y contener únicamente
las fuentes destinadas a ese proceso. Conservar los originales; no convertir
archivos de ancho fijo a CSV ni abrirlos y guardarlos desde Excel para cargarlos.
En ancho fijo, cada campo ocupa una posición y cantidad de caracteres determinadas.
La extensión `.rutcsv` aceptada por algunos procesos no cambia ese formato.

En los ejemplos, **202611** significa noviembre de 2026. Usar el período real del
archivo recibido. Las carpetas de entradas históricas y las carpetas SONDA tienen
destinos distintos, aunque sus archivos compartan nombres o campos.

Secuencia habitual:

1. Abrir el panel, pulsar **Actualizar** y seleccionar el proceso.
2. Revisar **Tabla**, **Esquema**, **Input** y conexión; ajustar la entrada con **Carpeta...**.
3. Comprobar en el apartado correspondiente de esta guía qué archivos seleccionará
   y qué hará al encontrar datos ya cargados.
4. Pulsar **Ejecutar** una sola vez y seguir **Consola** y **Log**.
5. Revisar **Resumen**, el estado final y el detalle por archivo. Registrar la
   confirmación de COMMIT, las cantidades y cualquier omisión, error o pendiente.

### 2. Mapa de procesos y reglas al repetir una ejecución

| Proceso | Tabla SQL | Qué hace con lo ya cargado |
| --- | --- | --- |
| Histórico BAC TXT | `hist_bac` | Omite nombres de archivo ya presentes en SQL. |
| Histórico CEV TXT | `hist_cev` | Omite nombres de archivo ya presentes en SQL. |
| Histórico PENSPOTBEN TXT | `hist_penspotben` | Omite nombres de archivo ya presentes en SQL. |
| Histórico TAPS TXT | `hist_taps` | Omite períodos ya presentes en SQL. |
| Histórico de no concesiones TXT | `hist_no_concesiones` | Omite nombres de archivo ya presentes en SQL. |
| Histórico de vejez Excel | `hist_vejez` | Omite períodos ya presentes en SQL. |
| Histórico de invalidez Excel | `hist_invalidez` | Omite períodos ya presentes en SQL. |
| Cotizaciones informadas TXT | `hist_cotizaciones_informadas` | Omite períodos ya presentes en SQL. |
| Revisión de cotizaciones de prueba | `revision_cotizaciones` | Vacía la tabla de revisión y carga la selección actual. |
| Anualidad BAC SONDA | `anualidad_bac_sonda` | Omite nombres de archivo ya presentes en SQL. |
| Cálculo CEV SONDA | `calculocev_sonda` | Omite nombres de archivo ya presentes en SQL. |
| Potenciales SONDA | `potenciales_sonda` | Omite nombres de archivo ya presentes en SQL. |
| Cotizaciones SONDA TXT | `hist_cotizaciones_sonda` | Omite períodos ya presentes en SQL. |
| Respuestas COD51 TXT | `reportcod51` | Reemplaza los registros del período seleccionado. |
| Revisión COD51 Excel | `hist_cod51_revision` | Verifica cada período y reemplaza únicamente los que cambiaron; conserva auditoría local. |

**Omitir por nombre** no equivale a comparar el contenido: un archivo corregido
con el mismo nombre puede seguir omitiéndose, y una copia renombrada puede
incorporarse otra vez. **Omitir por período** significa que cambiar el nombre o
agregar filas al archivo no actualiza un mes que ya existe. Para corregir esas
cargas, entregar el caso al responsable y definir el reproceso; no renombrar
fuentes para intentar forzar la actualización.

### 3. Histórico BAC TXT

**Para qué sirve:** conserva los antecedentes informados del Beneficio por Años
Cotizados (BAC): persona, período, tasa, CNU, valor UF, saldos, bono, anualidad y
rebaja por trabajo pesado. El proceso lee esos valores de la fuente; ejecutarlo
no recalcula el derecho ni genera por sí solo una concesión.

**Qué preparar:** archivos de texto de ancho fijo `.uno` o `.txt` del histórico
BAC. El lector selecciona todas las fuentes con esas extensiones de la carpeta;
no exige un prefijo específico. Por eso, no mezclar archivos CEV u otros TXT.
Comprobar que el nombre contiene el período `AAAAMM`, que alimenta la trazabilidad.

**Cómo ejecutarlo:** seleccionar **Histórico BAC TXT**, configurar **Input** con
su carpeta y comprobar destino `hist_bac`. Pulsar **Ejecutar**.

**Qué revisar al terminar:** archivos nuevos y omitidos por nombre, líneas leídas,
filas transformadas e insertadas y **COMMIT confirmado**. El lector puede descartar
líneas que no interpreta; revisar las advertencias aunque haya filas insertadas.
El detalle queda en `logs/TXT/BAC/FECHA_HORA_ID.log`.

### 4. Histórico CEV TXT

**Para qué sirve:** conserva los antecedentes informados de la Compensación por
Diferencias de Expectativa de Vida (CEV): tipo de beneficiaria, porcentaje de
compensación, anualidades, saldos, CNU, factores, ajustes y monto compensado.

**Qué preparar:** únicamente archivos CEV de ancho fijo `.uno` o `.txt`, con el
período identificable en el nombre. Se buscan todas las fuentes de esas extensiones
en la carpeta, sin restringirlas a un prefijo. No usar la carpeta de cálculo SONDA.

**Cómo ejecutarlo:** seleccionar **Histórico CEV TXT**, revisar **Input** y destino
`hist_cev`, y pulsar **Ejecutar**. Se anexan los archivos cuyo nombre aún no figura
en SQL; un archivo del mismo nombre corregido no se reemplaza automáticamente.

**Qué revisar al terminar:** omisiones por nombre, advertencias de lectura,
cantidades transformadas e insertadas y **COMMIT confirmado**. Los montos proceden
del archivo; la carga no certifica por sí sola el cálculo del beneficio.
Registro: `logs/TXT/CEV/FECHA_HORA_ID.log`.

### 5. Histórico PENSPOTBEN TXT

**Para qué sirve:** conserva la información recibida de potenciales beneficiarios:
identificación, sexo, nacimiento, afiliación, tipo de pensión, calidad de invalidez,
fecha de pensionado e indicadores asociados al beneficio.

**Qué preparar:** los archivos históricos PENSPOTBEN de ancho fijo `.uno` o `.txt`,
en una carpeta exclusiva, con período `AAAAMM` en sus nombres. La búsqueda se hace
por extensión, sin exigir el prefijo del nombre.

**Cómo ejecutarlo:** elegir **Histórico PENSPOTBEN TXT**, revisar que el destino sea
`hist_penspotben`, seleccionar su carpeta y pulsar **Ejecutar**. Omite las fuentes
cuyo nombre ya se encuentra en SQL.

**Qué revisar al terminar:** archivos cargados/omitidos, filas y COMMIT, además de
las advertencias de líneas no interpretadas en `logs/TXT/PENSPOTBEN/FECHA_HORA_ID.log`.
Estar en esta tabla significa que la persona fue informada como potencial;
la elegibilidad efectiva necesita sus verificaciones de negocio. La carga de
**Potenciales SONDA** se realiza aparte.

### 6. Histórico TAPS TXT

**Para qué sirve:** conserva información de resoluciones, pagos y transferencias:
beneficiario, causal de no envío, beneficio, monto, tipo y período de pago,
identificador de pago, días, fecha y código de transferencia y otros montos informados.

**Qué preparar:** archivos `aIII_tapsAAAAMM.ext` o `aIII_reztapsAAAAMM.ext`, con
extensión `.uno`, `.txt` o `.rutcsv`. Por ejemplo, `aIII_taps202611.uno`.
El período de emisión de las filas se contrasta con el del archivo.

**Cómo ejecutarlo:** seleccionar **Histórico TAPS TXT**, revisar destino `hist_taps`
y carpeta, y ejecutar. Se cargan sólo períodos nuevos. Si hay varios archivos
de un período, se toma uno según el orden de selección y se reportan los demás
como omitidos; no se suman automáticamente el ordinario y el rezago del mismo mes.
Dejar definida la fuente que corresponde antes de ejecutar.

**Qué revisar al terminar:** períodos nuevos, archivos omitidos y motivo, filas
insertadas y COMMIT en `logs/TXT/TAPS/FECHA_HORA_ID.log`. Un archivo de rezago de un período
ya presente no completa ese mes mediante la ejecución habitual: requiere revisar
el caso con el responsable.

### 7. Histórico de no concesiones TXT

**Para qué sirve:** conserva las no concesiones o rechazos informados, con persona,
tipo de beneficio, número y fecha de resolución y código de causal. La carga
registra lo recibido; no interpreta una ausencia como concesión o resolución del caso.

**Qué preparar:** archivos `noconcesionAAAAMM.ext`, por ejemplo
`noconcesion202611.uno`, con extensión `.uno`, `.txt` o `.rutcsv` y formato de ancho fijo.

**Cómo ejecutarlo:** seleccionar **Histórico de no concesiones TXT**, comprobar
destino `hist_no_concesiones`, revisar **Input** y pulsar **Ejecutar**. Recorre las
fuentes reconocidas y omite los nombres ya registrados en SQL.

**Qué revisar al terminar:** archivos nuevos y omitidos, advertencias de lectura,
filas insertadas y COMMIT. Un cambio de causal en un archivo del mismo nombre
no se incorpora automáticamente. Registro: `logs/TXT/NO_CONCESIONES/FECHA_HORA_ID.log`.

### 8. Histórico de vejez Excel

**Para qué sirve:** carga por mes la selección de datos de la hoja **VEJEZ** de las
bases de beneficios: identificadores, perfeccionamiento, observaciones BAC/CEV,
stock/flujo, mes de envío y grupos. Conserva las clasificaciones recibidas;
no las recalcula al cargar.

**Qué preparar:** Excel con hoja **VEJEZ** y período reconocible en el nombre,
por ejemplo `Base_202611.xlsx` o `Base noviembre 2026.xlsx`. Dejar un solo archivo
por período en la carpeta; puede ser el mismo libro que contiene INVALIDEZ.
El motor detiene el proceso si encuentra dos archivos para un mismo mes.

**Cómo ejecutarlo:** elegir **Histórico de vejez Excel**, revisar destino `hist_vejez`
y carpeta, y ejecutar. Antes de leer cada libro consulta el mes en SQL: si ya
existe, omite el archivo. Cada período nuevo se confirma por separado.

**Qué revisar al terminar:** hoja leída, columnas, filas y COMMIT por archivo en
`logs/EXCEL/VEJEZ/FECHA_HORA_ID.log`. Se admiten las equivalencias expresas de encabezados, como
`Tipo Stock/Flujo BAC` y `Tipo de stock/flujo BAC`. Una columna requerida ausente
o ambigua detiene ese archivo. Un Excel corregido de un mes ya cargado se seguirá
omitiendo; su reparación necesita una actualización específica.

### 9. Histórico de invalidez Excel

**Para qué sirve:** carga los antecedentes y clasificaciones BAC/CEV de la hoja
**INVALIDEZ** por período. Tiene destino y ejecución independientes de VEJEZ.

**Qué preparar:** los libros mensuales con hoja **INVALIDEZ**, período en el nombre
y un único archivo por mes. Puede apuntar a la misma carpeta de vejez si los
libros contienen ambas hojas: cada proceso lee sólo la suya.

**Cómo ejecutarlo:** seleccionar **Histórico de invalidez Excel**, verificar tabla
`hist_invalidez`, configurar la carpeta y ejecutar. Se omiten períodos existentes
y se confirma cada archivo nuevo en su propia transacción.

**Qué revisar al terminar:** conteos y COMMIT en `logs/EXCEL/INVALIDEZ/FECHA_HORA_ID.log`. Los tres
campos de perfeccionamiento propios de VEJEZ pueden quedar nulos con aviso:
no se sustituyen por la fecha de ejecutoriado. Se reconoce la equivalencia aprobada
de `Grupo de personas` con `Grupo BAC`. Cualquier otro faltante obligatorio debe
revisarse. Si falla un mes, los anteriores que ya tuvieron COMMIT permanecen cargados.

Más detalle de ambos procesos: [Históricos de beneficios](documentacion/HISTORICOS_BENEFICIOS.md).

### 10. Histórico de cotizaciones informadas TXT

**Para qué sirve:** conserva cotizaciones informadas por persona y período, con
mes de remuneración, fecha de pago, indicador DNP, monto en pesos, tipo de cuenta
e indicador de técnico extranjero. Una persona puede tener varias cotizaciones;
las filas y los RUN únicos son conteos diferentes.

**Qué preparar:** archivos cuyo nombre permita reconocer `cotizacionesAAAAMM`,
por ejemplo `cotizaciones202611.uno`, con extensión `.uno`, `.txt` o `.rutcsv`.
El contenido es de ancho fijo. Si hay varias fuentes del mismo mes, la configuración
actual selecciona la de fecha de modificación más reciente.

**Cómo ejecutarlo:** seleccionar **Histórico de cotizaciones informadas TXT**,
revisar tabla `hist_cotizaciones_informadas`, carpeta y conexión, y ejecutar.
Por defecto revisa todos los períodos reconocidos y omite los ya presentes en SQL.

**Qué revisar al terminar:** períodos seleccionados/omitidos, filas insertadas,
RUN únicos, advertencias y COMMIT en `logs/TXT/COTIZACIONES_INFORMADAS/FECHA_HORA_ID.log`. Cambiar una fuente
de un período ya presente no actualiza sus cotizaciones mediante esta carga habitual.

### 11. Revisión de cotizaciones de prueba

**Para qué sirve:** deja en `revision_cotizaciones` las cotizaciones del lote que
se está revisando. Es una tabla de trabajo cuyo contenido se reemplaza en cada
ejecución; no acumula el histórico oficial de cotizaciones informadas.

**Qué preparar:** una carpeta dedicada al lote de prueba, normalmente con un solo
archivo `cotizacionesAAAAMM` de extensión `.uno`, `.txt` o `.rutcsv`. Si hay varios
períodos, procesa la selección de todos ellos; para varias fuentes de un mismo
mes elige la de modificación más reciente.

**Cómo ejecutarlo:** seleccionar **Revisión de cotizaciones de prueba**, confirmar
destino `revision_cotizaciones` y revisar con especial atención **Input**. Al ejecutar,
prepara las filas, borra el contenido previo de esa tabla e inserta el lote actual.
No usa la regla de omitir períodos previamente cargados.

**Qué revisar al terminar:** archivos seleccionados, filas borradas e insertadas,
RUN únicos y COMMIT en `logs/TXT/REVISION_COTIZACIONES/FECHA_HORA_ID.log`. El borrado y la inserción
se confirman en operaciones separadas: si falla la inserción después del borrado,
la revisión anterior puede haber quedado eliminada. Revisar el estado y volver
a cargar el lote correcto antes de usar sus resultados.

### 12. Anualidad BAC SONDA

**Para qué sirve:** carga la anualidad BAC informada por SONDA, con tasas, CNU,
valor UF, saldos, bono y trabajo pesado. El programa importa el cálculo recibido;
no vuelve a calcular la anualidad.

**Qué preparar:** archivos con período reconocible como `anualidad202611.uno`,
de extensión `.uno`, `.txt` o `.rutcsv`, provenientes de la carpeta SONDA correspondiente.

**Cómo ejecutarlo:** seleccionar **Anualidad BAC SONDA**, comprobar tabla
`anualidad_bac_sonda`, revisar carpeta y ejecutar. Por defecto recorre todos los
períodos y carga sólo nombres de archivo que todavía no figuran en SQL. Puede
seleccionar varias fuentes de un mismo mes si tienen nombres diferentes.

**Qué revisar al terminar:** fuentes nuevas/omitidas, coherencia del período,
filas y COMMIT en `logs/TXT/ANUALIDAD_BAC_SONDA/FECHA_HORA_ID.log`. Un archivo corregido con el
mismo nombre seguirá omitiéndose. Este destino se mantiene separado de `hist_bac`.

### 13. Cálculo CEV SONDA

**Para qué sirve:** conserva el resultado CEV recibido de SONDA: porcentaje,
anualidades, saldos, CNU, factor de corrección, tasa, indicadores y montos.
La ejecución importa estos antecedentes, sin rehacer el cálculo del sistema de origen.

**Qué preparar:** archivos como `calculocev202611.uno`, de extensión `.uno`,
`.txt` o `.rutcsv`, en la carpeta de cálculo CEV SONDA.

**Cómo ejecutarlo:** seleccionar **Cálculo CEV SONDA**, revisar destino
`calculocev_sonda`, carpeta y conexión, y ejecutar. Recorre todos los períodos
reconocidos y omite nombres ya cargados; no selecciona un único archivo por mes
cuando existen varias fuentes con nombres distintos.

**Qué revisar al terminar:** archivos incorporados/omitidos, período, filas y COMMIT
en `logs/TXT/CALCULO_CEV_SONDA/FECHA_HORA_ID.log`. Una corrección con el mismo nombre requiere revisar
el reproceso. El destino histórico `hist_cev` se carga desde su propio apartado.

### 14. Potenciales SONDA

**Para qué sirve:** conserva los potenciales informados por SONDA, con datos de
persona, afiliación, pensión, invalidez y beneficio. Su presencia en la fuente
no certifica que cumpla las condiciones para recibir el beneficio en ese período.

**Qué preparar:** archivos como `penspotben202611.uno`, de extensión `.uno`,
`.txt` o `.rutcsv`, procedentes de Potenciales SONDA. Mantenerlos separados de
las fuentes del histórico PENSPOTBEN aunque tengan nombres similares.

**Cómo ejecutarlo:** seleccionar **Potenciales SONDA**, comprobar tabla
`potenciales_sonda` y carpeta, y ejecutar. Procesa todos los períodos reconocidos
y omite nombres que ya existen en SQL. Fuentes de nombre distinto del mismo mes
pueden incorporarse juntas.

**Qué revisar al terminar:** nombres cargados/omitidos, período, filas y COMMIT en
`logs/TXT/POTENCIALES_SONDA/FECHA_HORA_ID.log`. La revisión de elegibilidad, selección de modalidad
y traspaso corresponde a los controles de negocio posteriores.

### 15. Histórico de cotizaciones SONDA TXT

**Para qué sirve:** conserva las cotizaciones recibidas desde SONDA, con persona,
períodos, pago, monto e indicadores del archivo. Su origen y tabla son distintos
de las cotizaciones informadas y de la tabla de revisión de pruebas.

**Qué preparar:** fuentes como `cotizaciones202611.uno`, de extensión `.uno`,
`.txt` o `.rutcsv`, en la carpeta de cotizaciones SONDA. Si hay varias del mismo
mes, se considera la de fecha de modificación más reciente.

**Cómo ejecutarlo:** seleccionar **Histórico de cotizaciones SONDA TXT**, comprobar
destino `hist_cotizaciones_sonda`, revisar carpeta y ejecutar. Revisa todos los
períodos reconocidos y omite los que ya existen en SQL.

**Qué revisar al terminar:** períodos nuevos/omitidos, filas, RUN únicos y COMMIT
en `logs/TXT/COTIZACIONES_SONDA/FECHA_HORA_ID.log`. Un archivo corregido para un mes ya existente
no reemplaza sus registros automáticamente.

### 16. Respuestas COD51 TXT

**Para qué sirve:** carga las inconsistencias recibidas en archivos de respuesta
COD51: período, beneficiario, fecha de solicitud, nombre, AFP, causal y beneficio.
Su destino actual en el notebook es **`reportcod51`**. La tabla Excel de revisión
se carga por separado y añade las observaciones de los revisores.

**Qué preparar:** archivos `reportcod51AAAAMM.ext`, por ejemplo
`reportcod51202611.uno`, de extensión `.uno`, `.txt` o `.rutcsv` y ancho fijo.

**Cómo ejecutarlo:** seleccionar **Respuestas COD51 TXT**, revisar destino
`reportcod51`, carpeta y conexión, y ejecutar. Con la configuración actual, elige
el período más alto disponible en los nombres. Si hay varias fuentes de ese mes,
elige la de modificación más reciente; los demás archivos quedan fuera de selección.
No carga automáticamente todos los meses de la carpeta.

**Qué cambia:** vuelve a cargar el período seleccionado aunque ya exista. Borra
filas que coincidan con ese período en `periodo_archivo` o `periodo`, según las
columnas disponibles, e inserta el contenido seleccionado. No es una omisión por
nombre. Para cargar un mes anterior sin cambiar parámetros técnicos, puede usarse
una carpeta de entrada dedicada únicamente a las fuentes de ese mes.

**Qué revisar al terminar:** período elegido, fuente elegida, filas borradas e
insertadas y COMMIT en `logs/TXT/COD51_RESPUESTAS/FECHA_HORA_ID.log`. El borrado y la inserción se realizan
en transacciones separadas: un fallo de inserción puede dejar aplicado el borrado.
Si el log advierte que no pudo eliminar las filas anteriores, revisar el resultado
SQL con el responsable antes de dar por correcta la sustitución.

### 17. Revisión COD51 con observaciones desde Excel

**Para qué sirve:** consolida las revisiones de los Excel COD51 y publica
`hist_cod51_revision`. Contiene las inconsistencias, descripciones y observaciones
de revisión. No ejecuta la carga TXT ni modifica su tabla `reportcod51`.

**Qué preparar:** libros `reportcod51AAAAMM.xlsx` en la carpeta de revisión.
Conservar las hojas y encabezados originales. No elegir manualmente una revisión
ni borrar la otra: el proceso aplica las reglas de consolidación.

**Cómo se combinan las revisiones:** compara 11 campos de identificación del evento,
no sólo el RUN. Conserva las filas exclusivas de cada revisión. Cuando coinciden,
las observaciones no vacías de la primera tienen prioridad; si están vacías toma
las de la segunda. Reproceso procede de la segunda. La presencia queda como
`ambas`, `solo_primera`, `solo_segunda` o `unica`. Conflictos de notas entre filas
de la primera con la misma clave detienen el proceso para revisión.

Se mantienen las excepciones documentadas: enero de 2026 usa **DETALLE**;
noviembre de 2026 permite la primera revisión si la segunda no contiene datos;
febrero de 2026 contempla las 11 filas con identificación pero sin inconsistencia.
El número entre paréntesis de una hoja no determina cuántas filas se cargarán.

**Cómo ejecutarlo:** seleccionar **Revisión COD51 con observaciones desde Excel**,
confirmar destino `hist_cod51_revision`, revisar carpeta y conexión y pulsar
**Ejecutar**. Primero prepara y verifica el histórico local y luego sincroniza SQL.
La carga SQL está activada por defecto en este notebook.

**Qué cambia en SQL:** verifica los períodos preparados. Los que no cambiaron se
omiten sin escribir; los que cambiaron se reemplazan en una transacción, preservando
los demás períodos. Los IDs de un período reemplazado pueden cambiar. Si reconoce
el diseño anterior de revisión, la primera migración exige todos sus períodos
preparados, respalda localmente los objetos anteriores y crea la tabla única.
Requiere los permisos correspondientes y se detiene ante dependencias no previstas.

**Qué revisar al terminar:** archivos y hojas, exclusiones, presencia en revisiones,
filas insertadas/omitidas/reemplazadas y **COMMIT confirmado** en
`logs/EXCEL/COD51_REVISION/FECHA_HORA_ID.log`. Conservar `outputs/historico_cod51`, su manifiesto
`actual.json`, versiones y `respaldos_sql`. El período del archivo y el de la
inconsistencia se guardan por separado y pueden ser distintos. `Reproceso=SI`,
una observación o la desaparición de una fila no prueban por sí solos que se resolvió el caso.

La explicación vigente de publicación SQL está en
[COD51 tabla única](documentacion/COD51_TABLA_UNICA.md), y las reglas de unión en
[Consolidación de revisiones](documentacion/COD51_CONSOLIDACION_REVISIONES.md).
Las secciones de esos manuales que describen tablas de fuentes o vistas son
antecedentes del diseño anterior; el destino actual es la tabla única.

### 18. Cómo leer Consola, Resumen y Log en estos procesos

| Resultado | Cómo interpretarlo |
| --- | --- |
| Encontrado | El archivo fue detectado; aún no significa que se haya leído ni cargado. |
| Procesado / transformado | Se interpretó su contenido. Confirmar después si hubo inserción y COMMIT. |
| Cargado / COMMIT confirmado | Las filas indicadas se confirmaron en SQL. Revisar también rechazos y advertencias. |
| Omitido | No se cargó. Leer el motivo: nombre conocido, período existente o fuera de selección son situaciones distintas. |
| Con error | El archivo o una etapa falló; revisar motivo y si quedaron otras operaciones confirmadas. |
| Pendiente / sin COMMIT | No hay confirmación de carga para ese archivo. No incluirlo como éxito. |
| Líneas leídas / filas transformadas / filas insertadas | Son etapas distintas y sus cantidades pueden diferir. Revisar las líneas inválidas y la selección aplicada. |
| RUN únicos | Cantidad de personas distintas dentro del conjunto informado; puede ser menor que el total de filas. |
| Sin archivos nuevos / sin períodos nuevos | Puede ser correcto si todo lo esperado ya se cargó. Comprobar que el criterio de omisión corresponde al proceso. |
| Estado ETL ERROR aunque el notebook termine | La carga informó un error interno. No considerar suficiente el código de salida del cuaderno ni una barra completa. |

En los notebooks, algunos mensajes llegan después de que termina una celda; el
**Log** ayuda a revisar el avance. La pestaña **Detalle** describe el proceso y no
confirma una ejecución. El resumen por archivo distingue cargados, omitidos,
errores y pendientes; un texto general de éxito no sustituye esa revisión.

Los lectores TXT tienen reglas distintas de los históricos PAFE/MODPAFE: algunos
descartan líneas no interpretables y continúan con las válidas. Si hay diferencias
de conteo o avisos, entregar nombre del archivo, período, destino, cantidades,
motivo y tramo del log al responsable antes de usar los datos como completos.
No trasladar la regla de conversión de montos PAFE a los demás formatos.

### 19. Qué hacer ante un error o una corrección de fuente

| Situación | Acción del operador |
| --- | --- |
| Carpeta no encontrada o vacía | Revisar **Input**, sincronización de OneDrive y extensiones aceptadas; volver a elegir la carpeta correcta. |
| No se reconocen archivos del mes esperado | Revisar patrón del nombre y período. En COD51 TXT comprobar que no haya un período posterior que esté siendo seleccionado. |
| Falta una hoja o columna Excel | Conservar la fuente y entregar el error al responsable. No inventar encabezados ni rellenar columnas para forzar la carga. |
| Dos Excel para el mismo período en vejez/invalidez | Definir con el responsable cuál es la fuente correcta y usar una carpeta que contenga un único archivo por mes. |
| Archivo corregido omitido por nombre o período | Solicitar el reproceso específico; repetir la ejecución habitual no aplica esa corrección. |
| Error de red, clave o permisos | Revisar conexión y acceso con el responsable. No hace falta borrar históricos para corregir una conexión. |
| Interrupción durante una carga que reemplaza datos | Revisar borrados, inserciones y COMMIT. En COD51 TXT y revisión de cotizaciones, el borrado puede haber quedado confirmado antes del fallo. |
| Fallo de un mes en vejez/invalidez | El archivo en curso se revierte; los meses ya confirmados permanecen. Corregir el problema y reintentar: se omiten los meses existentes. |

Conservar las fuentes, logs y resultados locales. La carga de una tabla no actualiza
por sí sola los reportes Power BI ni ejecuta cruces, consultas o validaciones de
otros sistemas. Cada entrega debe identificar las tablas realmente cargadas y
sus archivos o períodos confirmados.

## Acceso único para usuarios

Hacer doble clic en **Panel.exe** desde esta carpeta compartida. No instalar Python
ni ejecutar instaladores. Conservar sincronizada la carpeta completa, especialmente
los paquetes internos `distribucion/Panel_SQL_Windows/entorno.zip` y `aplicacion.zip`.
El ejecutable ya localiza esas dependencias por rutas relativas.

El ejecutable guarda credenciales, preferencias, seguimiento mensual y resultados
generales en `%LOCALAPPDATA%/UnoAFP/PanelSQL`, por usuario. Los logs se conservan
en el proyecto compartido, agrupados por tipo y proceso. Las salidas personalizadas
se respetan; PAFE/MODPAFE tienen salida compartida de históricos por defecto.
Las variables `SQL_TABLE_DB_*`
prevalecen sobre el `.env` local. No copia el `.env` compartido del proyecto.

**Un `.env` dentro de OneDrive compartido puede sincronizar las credenciales.
Excluirlo de Git no lo excluye de OneDrive.** Para distribuir a otras personas,
usar credenciales individuales y configuración local fuera de la carpeta compartida.

## Ejecutable y OneDrive

El único acceso es `Panel.exe` en la raíz. Las dependencias están en
`distribucion/Panel_SQL_Windows`, con `entorno.zip` y `aplicacion.zip`. Son paquetes internos necesarios; no hay que extraerlos manualmente. No se necesita un ZIP adicional
para trabajar desde la carpeta compartida. `runtime/python314.zip` es una biblioteca
necesaria de Python dentro del entorno local. Los antiguos ZIP de distribución y descarga se retiraron; los dos paquetes compactos actuales sí son utilizados.
Este paquete usa Python privado y un lanzador Windows .NET Framework 4.x.
No contiene las credenciales ni los históricos del desarrollador. Su configuración
y resultados generales se guardan en `%LOCALAPPDATA%/UnoAFP/PanelSQL` por usuario;
PAFE/MODPAFE usan la salida compartida descrita en su guía.
Consultar `LEEME.txt` dentro del paquete y [Distribución Windows](documentacion/DISTRIBUCION_WINDOWS.md). La firma de código y la aprobación
corporativa de TI/Cortex no forman parte del paquete generado.

El paquete incluye el intérprete y los kernels Jupyter necesarios para ejecutar
los cuadernos sin instalar Python por separado.

La distribución Windows incluye `Panel.exe` y un entorno privado,
y prepara su carpeta de trabajo local por usuario al abrirse. OneDrive permite
compartir el programa y las fuentes, con las rutas adaptadas a cada equipo.

El `.bat` y los instaladores antiguos quedaron en
`archivo_no_operativo/arranque_anterior`, sólo como referencia histórica.
El arranque Python para desarrollo está en `scripts/run_gui.py`; no es un acceso
alternativo para los usuarios. La carpeta `instalacion` contiene herramientas de
construcción para mantenimiento, no instaladores que los compañeros deban ejecutar.

- [Requisitos y diseño de distribución](documentacion/DISTRIBUCION_WINDOWS.md).
- [Relación de nombres y organización](documentacion/ORGANIZACION.md).
- [Reglas COD51](documentacion/HISTORICOS_COD51.md).
- [Reglas PAFE/MODPAFE](documentacion/HISTORICOS_PAFE.md).
- [Reglas vejez e invalidez](documentacion/HISTORICOS_BENEFICIOS.md).

## Desarrollo

Los motores residen en `motor`. El entorno de desarrollo y la biblioteca compartida
deben estar configurados según [Mantenimiento](documentacion/MANTENIMIENTO.md).
Para validar con el intérprete de desarrollo, sin cargas reales:

```powershell
& '.venv/Scripts/python.exe' -m pytest tests -q -p no:cacheprovider
```

La consola local de COD51 se invoca como `python motor/historico_cod51.py --solo-local`.
Las pruebas locales no demuestran una carga real contra PostgreSQL.

El primer inicio prepara el entorno privado en `%LOCALAPPDATA%/UnoAFP/PanelSQL/runtime` para evitar rutas de DLL demasiado largas. La ventana de inicio muestra el progreso; las aperturas siguientes reutilizan el entorno preparado.


El arranque compacto muestra el progreso. Descarga dos archivos internos (entorno y código), extrae localmente y reutiliza la copia en aperturas siguientes. Si ya había un entorno local compatible, lo reutiliza sin volver a descargarlo. Al actualizar sólo el código no cambia el paquete del entorno.
