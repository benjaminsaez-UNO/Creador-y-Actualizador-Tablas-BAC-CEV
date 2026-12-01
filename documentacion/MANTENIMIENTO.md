# Mantenimiento y publicación

Actualizado: 1 de diciembre de 2026. Estas tareas corresponden a mantenimiento;
la operación habitual se realiza desde **Panel.exe**.

## Repositorio y datos locales

Git conserva `motor/`, `src/`, `procesos/`, `tests/`, `scripts/`, `instalacion/`,
los recursos gráficos utilizados y la documentación. Los notebooks publicados
conservan código y explicaciones; sus salidas de ejecuciones quedan fuera de Git.

`.gitignore` excluye credenciales, preferencias, `outputs/`, `logs/`,
`archivo_no_operativo/`, el entorno virtual, `Panel.exe` y `distribucion/`.
La prueba de migración COD51 utiliza una implementación anterior conservada como
fixture de código en `tests/fixtures/`, sin depender de respaldos locales.

Un clon del repositorio no contiene las fuentes operativas, los Parquet, sus
manifiestos ni el runtime portable. No crear históricos vacíos para sustituir
una salida compartida que ya tiene datos.

## Desarrollo en Windows

Requiere un Python de desarrollo compatible con el código actual —3.12 o posterior—
y las dependencias indicadas. El runtime operativo del portable es Python 3.14.6.
Desde la raíz de un clon nuevo:

```powershell
py -3 -m venv .venv
& '.venv/Scripts/python.exe' -m pip install -r instalacion/requirements.txt pytest
& '.venv/Scripts/python.exe' scripts/run_gui.py
```

Para abrir la interfaz se necesita la biblioteca compartida sincronizada. Si el
clon está fuera de ella, configurar `PANEL_SHARED_ROOT` con su ubicación real.
La configuración SQL se toma de `SQL_TABLE_DB_*` o del `.env` correspondiente;
no escribir contraseñas dentro del código ni de los comandos de publicación.

## Verificar cambios

```powershell
& '.venv/Scripts/python.exe' -m pytest tests -q -p no:cacheprovider
```

Las pruebas usan datos sintéticos y SQL simulado o SQLite aislado. Verifican
reglas, estados, rollback local, rutas y la integración de la interfaz; no
acreditan conectividad, permisos ni una carga PostgreSQL real.

`scripts/verificar_actualizacion_cruces_ui.py` prueba los botones con el runtime
portable ya instalado en el perfil local. Incluye dos corridas con logs separados,
advertencia, espera del mes futuro y un notebook inventado sin SQL. Sus evidencias
se guardan en `logs/MANTENIMIENTO/` y archivos auxiliares de QA en `outputs/`.

## Preparar notebooks y documentación para Git

```powershell
& '.venv/Scripts/python.exe' scripts/preparar_notebooks_git.py
git status --short
git diff --check
```

El script conserva los notebooks con sus salidas y los manuales anteriores en
`logs/MANTENIMIENTO/publicacion_git/`, verifica el respaldo y limpia únicamente
outputs y contadores de ejecución de los cuadernos. Comprueba que su código no
cambie. Revisar el contenido preparado antes de agregar archivos a Git.

Actualizar el [índice de manuales](README.md), el [README general](../README.md)
y los documentos del proceso modificado. Conservar reglas de negocio aprobadas;
distinguir evidencia local de operaciones reales en SQL. Revisar el diff del índice
de Git y los archivos nuevos antes del commit y del push. Incorporar y revisar
primero los cambios ajenos cuando exista una divergencia con el remoto.

## Entregar el portable

`instalacion/construir_portable.py` prepara el runtime, el código, el lanzador y
los paquetes compactos; requiere acceso a las dependencias y herramientas de
compilación de Windows. No distribuir una `.venv` de otro usuario.

Para actualizar sólo los archivos declarados de cruces y logs sobre un paquete
operativo ya existente:

```powershell
& '.venv/Scripts/python.exe' instalacion/actualizar_cruces_portable.py
```

El script respalda la versión previa, limpia las salidas de los notebooks del
paquete, verifica el ZIP y publica su hash en `app.version` al final. No reconstruye
el entorno ni debe usarse para cambios fuera de su lista `FILES` sin revisarla.
Comprobar la coincidencia entre código, paquete y versión antes de entregar.
`instalacion/verificar_compacto.py` permite verificar el arranque del paquete
completo y su kernel con datos sintéticos; sus requisitos y rutas deben estar listos.

## Revisar una limpieza de outputs

1. Examinar referencias desde motores, notebooks, configuración y mantenimiento.
2. Preservar fuentes, versiones, `CURRENT.json`, `actual.json`, resultados y respaldos.
3. Ejecutar `scripts/auditar_limpieza_outputs.py` y revisar su `plan.json`.
4. Si sus objetivos corresponden a pruebas realmente descartables, ejecutar
   `scripts/limpiar_outputs_confirmados.ps1 -Plan RUTA_AL_PLAN`.
5. Revisar `resultado.json` y cualquier pendiente de acceso antes de afirmar éxito.

El script de auditoría contiene una lista explícita de candidatos de la revisión
del 1 de diciembre de 2026. No determina por sí mismo si nuevos archivos son basura.
La eliminación valida rutas, inventario y SHA-256; conserva las evidencias previstas
y verifica que los archivos protegidos no cambien. No borrar ni modificar los
planes para eludir una comprobación fallida.

`scripts/ordenar_logs_anteriores.py` organiza logs acumulados verificando sus
hashes. Copia los logs del perfil local del portable y conserva sus originales.
Los informes quedan en `logs/MANTENIMIENTO/organizacion_logs/`.
