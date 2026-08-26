# Creador y Actualizador de Tablas BAC/CEV

Proyecto para ejecutar, monitorear y mantener notebooks ETL que crean o actualizan tablas SQL asociadas a procesos BAC/CEV. Incluye una interfaz de escritorio en PySide6 que centraliza la ejecucion de los notebooks, muestra sus salidas y permite revisar logs sin abrir cada archivo manualmente.

## Objetivo

El repositorio agrupa notebooks de carga y actualizacion historica hacia PostgreSQL. La aplicacion de escritorio permite seleccionar un proceso, revisar su tabla destino, ejecutar el notebook con `jupyter nbconvert` y verificar el resultado desde una consola integrada.

## Componentes principales

- `run_gui.py`: punto de entrada de la aplicacion.
- `src/sql_table_creator_ui/app.py`: interfaz grafica, descubrimiento de notebooks y ejecucion de procesos.
- `scripts/prepare_notebooks_for_ui.py`: utilidad para preparar notebooks y permitir credenciales por variables de entorno.
- `Panel_Actualizador_tablas.bat`: acceso directo para abrir el panel en Windows usando Anaconda.
- `*.ipynb`: notebooks ETL de cada proceso.
- `requirements.txt`: dependencias Python necesarias.

## Funcionalidades

- Descubrimiento automatico de notebooks `.ipynb` ubicados en la raiz del proyecto.
- Filtro de notebooks por nombre, esquema o tabla.
- Vista de resumen con proceso, tabla destino, esquema, carpeta de entrada y ruta de log.
- Ejecucion del notebook seleccionado mediante `jupyter nbconvert --execute`.
- Consola integrada con salida del proceso en tiempo real.
- Visor de logs asociado al notebook seleccionado.
- Resumen automatico de ejecucion con estado, archivos procesados, filas insertadas y posibles omisiones cuando el log entrega esa informacion.
- Configuracion local de la ruta a `python.exe`.
- Entrega de usuario y clave al notebook mediante variables de entorno, sin guardar credenciales en Git.

## Requisitos

- Windows.
- Python con Anaconda o ambiente equivalente.
- Paquetes listados en `requirements.txt`.
- Acceso a la base PostgreSQL configurada en cada notebook.
- Permisos sobre las carpetas de entrada usadas por los procesos ETL.

## Instalacion

Instalar dependencias si hace falta:

```powershell
C:\ProgramData\anaconda3\python.exe -m pip install -r requirements.txt
```

## Uso

Abrir la interfaz desde Python:

```powershell
C:\ProgramData\anaconda3\python.exe run_gui.py
```

Tambien se puede usar el lanzador de Windows:

```powershell
.\Panel_Actualizador_tablas.bat
```

La aplicacion guarda la ruta local de Python en `.sql_table_ui.json`. Ese archivo esta excluido de Git porque depende de la configuracion de cada equipo.

## Credenciales

Las credenciales ingresadas en la interfaz se entregan al notebook como variables de entorno:

- `SQL_TABLE_DB_USER`
- `SQL_TABLE_DB_PASSWORD`

Los notebooks usan esas variables si existen. Si no estan disponibles, mantienen el flujo manual con `input` / `getpass`.

## Flujo recomendado

1. Abrir el panel.
2. Seleccionar un notebook en el panel izquierdo.
3. Revisar el destino SQL, la carpeta de entrada y el log asociado.
4. Ingresar usuario y clave de PostgreSQL para la ejecucion.
5. Ejecutar el proceso.
6. Validar la pestana `Resumen`, la consola y el log antes de continuar con otro proceso.

## Archivos excluidos

El repositorio ignora archivos locales o generados durante la ejecucion:

- `.sql_table_ui.json`
- `.env`
- `*.log`
- `*_ejecutado.ipynb`
- carpetas de cache y ambientes virtuales

## Mantenimiento

Para preparar notebooks nuevos o actualizar notebooks existentes para que reciban credenciales por entorno:

```powershell
C:\ProgramData\anaconda3\python.exe scripts\prepare_notebooks_for_ui.py
```

La interfaz no modifica la logica de negocio de los notebooks; solo los ejecuta, muestra sus salidas y facilita el monitoreo operativo.
