"""Retirar sólo los duplicados de la distribución, después de validarlos."""
from pathlib import Path
import os
import shutil
import stat
import zipfile
from construir_portable import ROOT, OUT


def retry(function,path,error):
    p=Path(path)
    if not p.resolve().is_relative_to(OUT.resolve()):
        raise ValueError('Ruta fuera de la distribución')
    if isinstance(error,FileNotFoundError):
        return
    os.chmod(p,stat.S_IWRITE)
    function(path)


def main():
    # No retirar los duplicados si falta o está dañado su reemplazo operativo.
    for name in ['entorno.zip', 'aplicacion.zip']:
        with zipfile.ZipFile(OUT/name) as archive:
            if archive.testzip() is not None:
                raise RuntimeError('Paquete dañado: se conservan los duplicados.')
    for name in ['runtime','app']:
        target=OUT/name
        if target.exists():
            if target.resolve().parent!=OUT.resolve():
                raise ValueError('Carpeta fuera de distribución')
            shutil.rmtree(target,onexc=retry)
        print('Retirado duplicado:',name,flush=True)


if __name__ == '__main__':
    main()
