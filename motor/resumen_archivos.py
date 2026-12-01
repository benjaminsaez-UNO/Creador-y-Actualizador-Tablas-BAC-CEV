"""Detalle de archivos de una ejecución; no consulta ni modifica SQL."""
from pathlib import Path
import json


class ResumenArchivos:
    def __init__(self, emit=print):
        self.emit = emit
        self.archivos = {}

    @staticmethod
    def nombre(archivo):
        if isinstance(archivo, tuple):
            archivo = archivo[1]
        return Path(archivo).name

    def encontrados(self, archivos):
        for archivo in archivos:
            self.archivos.setdefault(self.nombre(archivo), ('pendiente', 'sin COMMIT confirmado'))

    def omitir(self, archivos, motivo):
        for archivo in archivos:
            self.archivos[self.nombre(archivo)] = ('omitido', motivo)

    def iniciar(self, archivo):
        self.archivos[self.nombre(archivo)] = ('pendiente', 'lectura iniciada; sin COMMIT confirmado')

    def sin_filas(self, archivo):
        self.omitir([archivo], 'sin filas válidas')

    def fallo(self, archivo):
        self.archivos[self.nombre(archivo)] = ('error', 'falló el procesamiento; sin COMMIT confirmado')

    def confirmar(self, frame):
        # Se llama exclusivamente después de que insert_rows retorna del COMMIT.
        if 'source_file' not in frame.columns:
            return
        for archivo, cantidad in frame.groupby('source_file').size().items():
            self.archivos[self.nombre(archivo)] = ('cargado', f'COMMIT confirmado; {cantidad} filas')

    def contar(self, estado):
        return sum(valor == estado for valor, _ in self.archivos.values())

    def mostrar(self):
        self.emit(f'Archivos encontrados: {len(self.archivos)}')
        for estado, titulo in [('cargado', 'Cargados (COMMIT)'), ('omitido', 'Omitidos'),
                               ('error', 'Con error'), ('pendiente', 'Pendientes (sin COMMIT)')]:
            items = [(nombre, motivo) for nombre, (valor, motivo) in self.archivos.items() if valor == estado]
            self.emit(f'Archivos {titulo}: {len(items)}')
            for nombre, motivo in sorted(items):
                self.emit(f'  {nombre} | {motivo}')
        self.emit('ARCHIVOS_RESULTADO ' + json.dumps(
            [{'archivo': nombre, 'estado': estado, 'motivo': motivo}
             for nombre, (estado, motivo) in self.archivos.items()], ensure_ascii=False))
