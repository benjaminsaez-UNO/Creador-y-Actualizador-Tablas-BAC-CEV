# Manual de actualización de tablas para cruces

Actualizado: 1 de diciembre de 2026.

## Alcance y períodos

El botón **Actualizar las 11 tablas** prepara las fuentes TXT que utiliza Cruces
Automáticos. La fecha de modificación de un archivo se muestra como referencia;
la selección se hace por el período reconocido en su nombre y el formato admitido
por cada motor (`.txt`, `.uno` y, donde corresponda, `.rutcsv`).

| Proceso | Mes del archivo para proceso M |
| --- | --- |
| Anualidad BAC SONDA | M |
| Cálculo CEV SONDA | M |
| Potenciales SONDA | M |
| Histórico TAPS TXT | M |
| Histórico BAC TXT | Mes anterior a M |
| Histórico CEV TXT | Mes anterior a M |
| Histórico PENSPOTBEN TXT | Mes anterior a M |
| Histórico Cotizaciones Informadas TXT | Mes anterior a M |
| Histórico Cotizaciones SONDA TXT | Mes anterior a M |
| Histórico No Concesiones TXT | Mes anterior a M |
| COD51 Respuestas TXT | Mes anterior a M |

**TAPS usa el mes del proceso. Cotizaciones SONDA y No Concesiones usan el anterior.**
El lote no incluye procesos Excel, PAFE/MODPAFE ni revisión de cotizaciones de prueba.

Ejemplos:

| Mes del proceso | SONDA y TAPS | Otros históricos y COD51 TXT |
| --- | --- | --- |
| Diciembre de 2026 | 202612 | 202611 |
| Enero de 2027 | 202701 | 202612 |
| Febrero de 2027 | 202702 | 202701 |

## Ejecutar y revisar

1. Abrir **Panel.exe** y dejar sincronizadas las entradas de los 11 procesos.
2. Pulsar **Revisar archivos** y consultar faltantes, períodos, archivos y carpetas.
3. Corregir lo que corresponda. Las carpetas personalizadas se configuran desde
   **Carpeta...** del proceso individual y también se aplican al lote.
4. Pulsar **Actualizar las 11 tablas**. Si hay una ejecución anterior, la
   advertencia informa el período anterior, su estado y el mes que se comprobará.
5. Confirmar **Sí** para continuar o **No** para cancelar antes de iniciar.
6. Revisar **Resumen** y el registro de la ejecución al terminar.

Los procesos se ejecutan en secuencia. Si falta un archivo o falla un cargador,
se informa cuál es y se continúa con los demás. No existe un único COMMIT que
abarque las 11 tablas: cada motor mantiene sus propias transacciones y reglas.

## Avance automático

El mes inicial es el configurado anteriormente; si no existe configuración se
usa el mes actual en `America/Santiago`. El otro período se calcula como el
mes anterior, incluido el cambio de año.

El mes pendiente avanza **una sola vez** cuando los 11 procesos quedan correctos
en una ejecución de actualización. Una omisión válida porque el archivo o período
ya existe en SQL puede completar un proceso. Sólo revisar los archivos no avanza.

Si todavía no llega el mes pendiente, se muestra **EN ESPERA DEL PERÍODO** y se
revisan las entradas sin ejecutar SQL, aunque existan archivos de ese mes.
El mes se conserva hasta una ejecución posterior. No se saltan meses pendientes.

## Repeticiones e interrupciones

El seguimiento se guarda por operador en `cruces_estado.json`, junto a las
preferencias del panel. En el portable está bajo `%LOCALAPPDATA%/UnoAFP/PanelSQL`.
Se conserva el resultado de cada mes y las confirmaciones registradas por proceso.

Al reintentar un mes incompleto, los mismos archivos ya confirmados se reconocen
mediante SHA-256. También se comprueban la identidad del destino SQL y el código
del notebook. Las cargas coincidentes se omiten y se reintenta lo pendiente.
Si cambian los archivos o el destino se vuelve a evaluar el proceso con las
reglas del motor correspondiente.

Esto incluye COD51 TXT: el lote omite su misma carga ya confirmada durante el
reintento del mes incompleto. Cuando debe ejecutarlo, el motor COD51 mantiene
su regla de reemplazar el período seleccionado en `reportcod51`.

Un archivo vacío, sin filas válidas o con error impide declarar completo el lote.
Detener una ejecución conserva las confirmaciones ya registradas. Una interrupción
durante una escritura requiere revisar el servidor si no se recibió confirmación;
el panel no infiere un COMMIT a partir de la lectura o de la barra de progreso.

El seguimiento pertenece al perfil del operador. No constituye un coordinador
global entre varios equipos que comparten OneDrive. Coordinar las cargas entre
operadores y conservar los controles particulares de cada motor.

## Registros y resolución de problemas

El registro general está en `logs/TXT/ACTUALIZACION_CRUCES/` del proyecto compartido.
Cada actualizador ejecutado crea además su log individual en la carpeta de su
proceso. Los nombres por fecha y hora conservan las corridas anteriores.

| Situación | Qué revisar |
| --- | --- |
| Falta No Concesiones en enero | Buscar `noconcesion202612` en la carpeta configurada. |
| Falta TAPS en enero | Buscar `aIII_taps202701` o la variante admitida por el motor. |
| Un archivo reciente tiene otro mes | El nombre debe corresponder al período mostrado; su fecha de copia no cambia el ciclo. |
| Se completó diciembre y vuelve a pulsarse en diciembre | Enero queda pendiente y aparece la advertencia/espera; no se carga SQL del mes futuro. |
| No puede leerse el seguimiento mensual | Conservar `cruces_estado.json` para revisión; el programa no lo reemplaza silenciosamente. |
| Cambió un archivo ya cargado | Revisar la regla de su motor: no todos recargan por contenido ni por nombre. |

Consultar [Historial de logs](HISTORIAL_LOGS.md), [Detalle de cargas](DETALLE_CARGAS.md)
y el [mapa de los procesos individuales](../README.md#guía-de-operación-de-las-demás-tablas).
