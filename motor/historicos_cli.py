"""Entrada de consola y de la interfaz para PAFE/MODPAFE."""
from __future__ import annotations

import argparse
import os
from contextlib import redirect_stdout, redirect_stderr
from pathlib import Path
import sys

from db_config import get_database_config, validate_database_config
from historicos_pafe import load_current, run_history
from historicos_sql import DEFAULT_SCHEMA, TARGETS, column_mapping, sync_history, validate_identifier, tables_for

from rutas_proyecto import PROJECT_ROOT as ROOT
from rutas_datos import shared_path, resolve_shared_path, source_project_root
from historial_logs import ruta_log_ejecucion
DEFAULT_HISTORICOS = shared_path('Archivos históricos/APS')


def parser():
    p = argparse.ArgumentParser(description='Construir/actualizar históricos PAFE o MODPAFE y sincronizar PostgreSQL.')
    p.add_argument('--tipo',choices=list(TARGETS),required=True)
    p.add_argument('--modo',choices=['auto','actualizar','actualizar_excel','reconstruir'],default='auto')
    p.add_argument('--excel',type=Path)
    p.add_argument('--txt-dir',type=Path)
    p.add_argument('--txt',type=Path,action='append',help='Archivo TXT explícito; puede repetirse.')
    p.add_argument('--output-dir',type=Path,default=source_project_root()/'outputs/historicos_pafe')
    p.add_argument('--schema',default=DEFAULT_SCHEMA)
    p.add_argument('--table')
    p.add_argument('--chunk-size',type=int,default=1000)
    p.add_argument('--recrear-sql-con-respaldo',action='store_true',
                   help='Conservar la tabla SQL anterior con otro nombre y cargar una nueva con ID numérico.')
    mode = p.add_mutually_exclusive_group()
    mode.add_argument('--solo-local',action='store_true',help='Actualizar Parquet sin conectarse a SQL.')
    mode.add_argument('--solo-sql',action='store_true',help='Subir el Parquet vigente sin leer Excel ni TXT.')
    p.add_argument('--validar-sin-conexion',action='store_true',help='Verificar configuración y versión local sin modificar datos ni conectarse.')
    return p


class Tee:
    def __init__(self,*streams):
        self.streams = streams
    def write(self,text):
        for stream in self.streams:
            stream.write(text)
            stream.flush()
        return len(text)
    def flush(self):
        for stream in self.streams:
            stream.flush()


def execute(args):
    args.output_dir = resolve_shared_path(args.output_dir)
    if args.excel:
        args.excel = resolve_shared_path(args.excel)
    if args.txt_dir:
        args.txt_dir = resolve_shared_path(args.txt_dir)
    if args.recrear_sql_con_respaldo and args.solo_local:
        raise ValueError('La recreación SQL no se puede combinar con --solo-local.')
    validate_identifier(args.schema)
    table = validate_identifier(args.table or TARGETS[args.tipo])
    folder = args.output_dir/args.tipo
    factors = {'pafe':'0.01',('anios' if args.tipo=='pafe' else 'anualidad'):'0.01'}
    if args.validar_sin_conexion:
        current = load_current(folder)
        if current is None:
            raise FileNotFoundError(f'Falta la tabla persistente: {folder}')
        frame,schema,_,state = current
        mapping = column_mapping(frame,schema)
        _,sql_table,_ = tables_for(table,args.schema,mapping)
        if not args.solo_local:
            validate_database_config(get_database_config())
        print(f'Validación sin conexión OK: {args.tipo}; {len(frame)} filas; {sum(c["principal"] for c in mapping)} campos principales; {len(sql_table.columns)} columnas SQL totales; destino {args.schema}.{table}')
        print('No se conectó a PostgreSQL ni se modificaron tablas.')
        return 0
    if not args.solo_sql:
        filename = 'Histórico PAFE.xlsx' if args.tipo=='pafe' else 'Histórico MODPAFE.xlsx'
        run_history(args.tipo,args.excel or DEFAULT_HISTORICOS/filename,
                    args.txt_dir or source_project_root()/'entradas'/args.tipo,folder,mode=args.modo,
                    selected=args.txt,excel_scales=factors)
    if not args.solo_local:
        sync_history(folder,args.schema,table,args.chunk_size,recreate=args.recrear_sql_con_respaldo)
    else:
        print('Sólo procesamiento local: no se conectó a PostgreSQL.')
    print('Fin ETL status=OK')
    return 0


def main(argv=None):
    args = parser().parse_args(argv)
    # La validación es estrictamente de lectura; tampoco crea el archivo de log.
    if args.validar_sin_conexion:
        try:
            return execute(args)
        except (ValueError,FileNotFoundError,RuntimeError) as exc:
            print(f'Validación fallida: {exc}',file=sys.stderr)
            return 1
    logfile = ruta_log_ejecucion(f'historico_{args.tipo}_excel_txt', os.environ.get('PANEL_LOG_FILE'))
    logfile.parent.mkdir(parents=True,exist_ok=True)
    with logfile.open('a',encoding='utf-8') as log:
        with redirect_stdout(Tee(sys.stdout,log)),redirect_stderr(Tee(sys.stderr,log)):
            print(f'Inicio ETL {args.tipo.upper()} | modo={args.modo} | SQL={not args.solo_local}')
            try:
                return execute(args)
            except Exception as exc:
                # El motor SQL ya transforma errores del driver en mensajes sin parámetros.
                if isinstance(exc,(ValueError,FileNotFoundError,RuntimeError,PermissionError)):
                    print(f'Error: {exc}')
                else:
                    print(f'Error de ejecución: {type(exc).__name__}. No se confirmó la finalización; revisar la etapa en el log.')
                print('Fin ETL status=ERROR')
                return 1


if __name__=='__main__':
    raise SystemExit(main())
