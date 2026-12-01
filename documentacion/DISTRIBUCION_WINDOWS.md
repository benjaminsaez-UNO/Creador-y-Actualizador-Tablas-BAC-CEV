# Distribución Windows del Panel SQL

Actualizado: 1 de diciembre de 2026.

## Entrega operativa

La distribución usa **Panel.exe**, un lanzador .NET Framework de Windows, y Python
embebido 3.14.6. Incluye Jupyter, su kernel y las dependencias privadas. El operador
abre el ejecutable desde la carpeta compartida sin instalar Python ni pgAdmin.

Conservar juntos:

```text
CREACION_TABLAS_SQL/
  Panel.exe
  distribucion/Panel_SQL_Windows/
    entorno.zip
    aplicacion.zip
    runtime.version
    app.version
    runtime.legacy-version
    runtime.python-version
    paquete_compacto.json
```

Los dos ZIP son componentes internos activos. El lanzador verifica sus huellas,
prepara la copia local y reutiliza el entorno compatible. Actualizar sólo el código
cambia `aplicacion.zip`; las preferencias y resultados del operador se conservan.
El primer arranque puede tardar más mientras se prepara el runtime.

Git contiene fuentes, pruebas, manuales y herramientas de construcción.
`Panel.exe` y `distribucion/` son artefactos generados y se excluyen del repositorio.
Un clon necesita una entrega portable completa o el procedimiento de
[Mantenimiento](MANTENIMIENTO.md).

## Ubicaciones efectivas

| Elemento | Ubicación |
| --- | --- |
| Ejecutable y paquetes publicados | Proyecto compartido de OneDrive |
| Runtime y aplicación | `%LOCALAPPDATA%/UnoAFP/PanelSQL/runtime` y `app` |
| Código de trabajo y resultados generales locales | `%LOCALAPPDATA%/UnoAFP/PanelSQL/trabajo` |
| Credenciales, preferencias y seguimiento mensual | `%LOCALAPPDATA%/UnoAFP/PanelSQL` |
| Logs por ejecución | `logs/` del proyecto compartido, por tipo y proceso |
| Históricos PAFE/MODPAFE predeterminados | `outputs/historicos_pafe/` del proyecto compartido |
| Otras salidas | Configuración efectiva del proceso; conservar las personalizadas |
| Entradas Excel/TXT | Carpetas configuradas por proceso |

En desarrollo, el `.env` y las preferencias pueden estar en el proyecto.
`SQL_TABLE_DB_*` prevalece sobre el archivo. El portable conserva configuración
individual y no distribuye las credenciales del desarrollador.

## OneDrive y varios operadores

El arranque localiza `REPO BENEFICIOS - Documentos` desde la ubicación original
del ejecutable y adapta las rutas por su posición relativa. Reconoce rutas antiguas
de otros perfiles y escapes Unicode. Las entradas manuales externas se respetan;
una biblioteca ausente o ambigua produce un aviso.

La copia local del runtime evita rutas excesivas de DLL en OneDrive. Los lectores
y el historial que lo requieren manejan rutas largas de Windows. Mantener las
fuentes disponibles localmente y esperar su sincronización antes de cargar.

OneDrive no coordina de forma global a varios escritores. El seguimiento de cruces
es por operador y cada motor mantiene sus controles SQL particulares. Coordinar
las cargas sobre las mismas tablas: un bloqueo local no bloquea a otros equipos.

## Requisitos y comprobaciones

Se necesita Windows x64 compatible, .NET Framework 4.x, acceso a las fuentes,
red corporativa/VPN cuando corresponda y permisos SQL. El paquete no tiene firma
de código; la ejecución depende de las políticas corporativas.

Se verificaron localmente el runtime portable, la detección de 17 procesos,
los botones, el historial y un notebook sintético. Esto no acredita una carga
PostgreSQL real ni una instalación limpia en otro equipo.

`Panel.exe --diagnostico` conserva un informe técnico en el perfil local.
Consultar [Manual del operador](MANUAL_OPERADOR.md), [Historial de logs](HISTORIAL_LOGS.md)
y [Mantenimiento](MANTENIMIENTO.md).
