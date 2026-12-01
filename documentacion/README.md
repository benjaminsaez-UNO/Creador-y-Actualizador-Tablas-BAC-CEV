# Manuales del Panel SQL de Beneficios

Actualizado: 1 de diciembre de 2026.

| Necesidad | Documento |
| --- | --- |
| Abrir el panel, configurar entradas y ejecutar una carga | [Manual del operador](MANUAL_OPERADOR.md) |
| Actualizar las 11 tablas para cruces y entender el avance mensual | [Cruces automáticos](MANUAL_CRUCES_AUTOMATICOS.md) |
| Encontrar una ejecución anterior, su consola y su resultado | [Historial de logs](HISTORIAL_LOGS.md) |
| Revisar las reglas de los 17 procesos y las opciones PAFE/MODPAFE | [README general](../README.md) |
| Entregar el programa a otro operador | [Distribución Windows](DISTRIBUCION_WINDOWS.md) |
| Conocer carpetas y equivalencias de nombres | [Organización](ORGANIZACION.md) |
| Mantener el código, preparar Git y verificar una entrega | [Mantenimiento](MANTENIMIENTO.md) |
| Interpretar cargados, omitidos, errores y pendientes | [Detalle de cargas](DETALLE_CARGAS.md) |
| Revisar PAFE/MODPAFE, sus montos y su persistencia | [Históricos PAFE/MODPAFE](HISTORICOS_PAFE.md) |
| Revisar vejez/invalidez y sus encabezados | [Históricos de beneficios](HISTORICOS_BENEFICIOS.md) |
| Revisar consolidación de observaciones COD51 Excel | [Consolidación COD51](COD51_CONSOLIDACION_REVISIONES.md) |
| Conocer el destino SQL vigente de COD51 Excel | [COD51: tabla única](COD51_TABLA_UNICA.md) |
| Operar COD51 Excel y distinguirlo de COD51 TXT | [Histórico COD51](HISTORICOS_COD51.md) |

La distribución operativa se abre con **Panel.exe** y sus dos paquetes internos.
El repositorio Git contiene el código, las pruebas y estos manuales. Los datos,
credenciales, logs, respaldos, ejecutable y paquetes generados permanecen fuera de Git.

Las instrucciones describen el código vigente. Las pruebas locales y el notebook
sintético verifican funcionamiento local; no acreditan una carga PostgreSQL real,
una actualización de Power BI ni la instalación en otro equipo.
