# Nombres y organización de procesos

Los 17 procesos activos se conservan. Cambian sus nombres de archivo y ubicación; los destinos SQL y reglas de negocio conservan su significado.

| Nombre anterior | Ruta actual |
| --- | --- |
| anualidad_bac_sonda.ipynb | procesos/sonda/anualidad_bac_sonda.ipynb |
| calculocev_sonda.ipynb | procesos/sonda/calculo_cev_sonda.ipynb |
| potenciales_sonda.ipynb | procesos/sonda/potenciales_sonda.ipynb |
| hist_cotizaciones_sonda.ipynb | procesos/sonda/historico_cotizaciones_sonda_txt.ipynb |
| cotizaciones.ipynb | procesos/cotizaciones/historico_cotizaciones_informadas_txt.ipynb |
| cotizaciones revision.ipynb | procesos/cotizaciones/revision_cotizaciones_pruebas_txt.ipynb |
| hist_bac.ipynb | procesos/beneficios/historico_bac_txt.ipynb |
| hist_cev.ipynb | procesos/beneficios/historico_cev_txt.ipynb |
| hist_penspotben.ipynb | procesos/beneficios/historico_penspotben_txt.ipynb |
| hist_taps.ipynb | procesos/beneficios/historico_taps_txt.ipynb |
| hist_vejez.ipynb | procesos/beneficios/historico_vejez_excel.ipynb |
| hist_invalidez.ipynb | procesos/beneficios/historico_invalidez_excel.ipynb |
| no_concesiones.ipynb | procesos/beneficios/historico_no_concesiones_txt.ipynb |
| reportcod51.ipynb | procesos/cod51/cod51_respuestas_txt.ipynb |
| historico_cod51.ipynb | procesos/cod51/cod51_revision_observaciones_excel.ipynb |
| historico_pafe.ipynb | procesos/pafe/historico_pafe_excel_txt.ipynb |
| historico_modpafe.ipynb | procesos/pafe/historico_modpafe_excel_txt.ipynb |

El respaldo anterior está descomprimido en archivo_no_operativo/respaldo_antes_de_ordenar. Su contenido se verificó antes de eliminar el ZIP. Las muestras TXT/partial quedaron en archivo_no_operativo/datos_auxiliares; los documentos anteriores, en documentacion_anterior. No son entradas activas del panel.

`outputs` conserva históricos persistentes, versiones, resultados y respaldos.La limpieza verificada del 01-12-2026 retiró 204 archivos de pruebas, capturas ycopias de validación, conservó evidencias y comprobó 372 archivos protegidos.No eliminó fuentes operativas ni ejecutó cargas SQL. Los informes están en`logs/MANTENIMIENTO/limpieza_outputs/`.`logs` se organiza en `TXT`, `EXCEL` y `EXCEL_Y_TXT`, por proceso y fecha de corrida.Los acumulados anteriores están en `ANTERIORES`; los que no pudieron clasificarsecon certeza se conservan en `SIN_CLASIFICAR/ANTERIORES`.El menú **Historial de logs** abre la carpeta compartida.Git conserva código, pruebas y manuales; excluye `outputs`, `logs`, los respaldosno operativos y los paquetes generados. Una implementación antigua de COD51 seconserva como fixture de código en `tests/fixtures` para probar su migración.

Los motores se importan desde motor. La interfaz transmite las rutas a sus procesos; los notebooks también resuelven la raíz al abrirse desde sus subcarpetas. El catálogo mantiene las equivalencias usadas por mantenimiento y pruebas.
Las herramientas puntuales de corrección de orígenes, el generador anterior de notebooks y el resumen de cotizaciones de agosto quedaron en archivo_no_operativo/herramientas_anteriores. No tienen referencias desde procesos, interfaz ni pruebas; se conservan para consulta y no son comandos operativos tras la migración.
