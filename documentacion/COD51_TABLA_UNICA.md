# COD51: una tabla para Power BI

El destino vigente es exclusivamente `sbox_sopben.hist_cod51_revision`. Esta regla
reemplaza el diseño anterior de fuentes y vista. Las reglas de consolidación de
las dos revisiones se conservan como fueron aprobadas.

SQL contiene los campos de negocio, ID numérico, fecha interpretada, presencia
en las revisiones y columnas simples de origen: archivo, hoja y fila. No se envían
SHA-256 ni JSON de auditoría a la tabla. La auditoría completa y versiones siguen
en el histórico local por usuario.

Cada período se compara con SQL. Si no cambió, se omite sin escribir. Si cambió,
se reemplazan sus registros en una transacción; los demás períodos permanecen.
Los IDs de un período reemplazado pueden cambiar: no constituyen una clave de
beneficiario. La clave de origen distingue hoja y fila y permite RUN repetidos.

La primera carga reconoce el diseño anterior conocido, exige que todos sus períodos
estén preparados localmente y respalda las dos tablas anteriores en JSONL y su
estructura en `outputs/historico_cod51/respaldos_sql`. A continuación elimina la
vista anterior reconocida y las tablas del diseño anterior y crea la única tabla
consolidada. No usa CASCADE ni modifica reportcod51 de TXT. Dependencias externas o
estructura desconocida provocan error; en PostgreSQL la transacción revierte los
cambios. Se requiere permiso para cambiar esos objetos existentes.

La preparación y pruebas no ejecutan esta migración contra PostgreSQL. La realiza
el operador al pulsar Ejecutar en el notebook COD51. Si aparece un error de permisos
o dependencias, revisar el log y coordinar con el propietario de los objetos.

Power BI debe consultar directamente `sbox_sopben.hist_cod51_revision`.
