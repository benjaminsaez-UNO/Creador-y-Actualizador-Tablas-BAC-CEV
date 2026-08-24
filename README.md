# Creacion de Tablas SQL

Interfaz de escritorio en PySide6 para ejecutar y monitorear los notebooks ETL que crean o actualizan tablas SQL del proyecto BAC/CEV.

## Que incluye

- Descubrimiento automatico de notebooks `.ipynb` en la carpeta del proyecto.
- Vista de esquema, tabla destino, carpeta de entrada y log asociado.
- Ejecucion del notebook seleccionado con `jupyter nbconvert --execute`.
- Consola integrada y visor de logs en tiempo real.
- Configuracion local de la ruta a `python.exe`.
- Paso seguro de usuario y clave por variables de entorno, sin guardarlas en Git.

## Requisitos

- Python con Anaconda o ambiente equivalente.
- Paquetes listados en `requirements.txt`.
- Acceso a la base PostgreSQL configurada en cada notebook.

## Uso

Instalar dependencias si hace falta:

```powershell
C:\ProgramData\anaconda3\python.exe -m pip install -r requirements.txt
```

Abrir la interfaz:

```powershell
C:\ProgramData\anaconda3\python.exe run_gui.py
```

La aplicacion guarda la ruta local de Python en `.sql_table_ui.json`, archivo excluido de Git.

Las credenciales ingresadas en la interfaz se entregan al notebook como:

- `SQL_TABLE_DB_USER`
- `SQL_TABLE_DB_PASSWORD`

Los notebooks usan esas variables si existen; si no, mantienen el flujo manual con `input` / `getpass`.

## Flujo recomendado

1. Seleccionar un notebook en el panel izquierdo.
2. Revisar el destino SQL y el log asociado.
3. Ejecutar el proceso.
4. Validar la consola y el log antes de continuar con otro proceso.

## Notas

- La interfaz no modifica la logica de los notebooks; solo los ejecuta y muestra sus salidas.
- Si se desmarca la opcion de guardar en el mismo archivo, se crea un notebook `*_ejecutado.ipynb`, ignorado por Git.
- Las credenciales deben mantenerse fuera del repositorio cuando sea posible.

## Mantenimiento

Para volver a preparar notebooks nuevos con credenciales por entorno:

```powershell
C:\ProgramData\anaconda3\python.exe scripts\prepare_notebooks_for_ui.py
```
