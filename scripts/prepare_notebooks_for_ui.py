from __future__ import annotations

from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def update_notebook(path: Path) -> bool:
    text = path.read_text(encoding="utf-8")
    original = text

    if "import os\\n" not in text:
        text = text.replace(
            'from getpass import getpass\\n",',
            'from getpass import getpass\\n",\n    "import os\\n",',
        )
        text = text.replace(
            'from getpass import getpass  # Para pedir contraseña sin mostrarla en pantalla.\\n",',
            'from getpass import getpass  # Para pedir contraseña sin mostrarla en pantalla.\\n",\n    "import os\\n",',
        )

    text = text.replace(
        'DB_USER = \\"bsaez\\"',
        'DB_USER = os.getenv(\\"SQL_TABLE_DB_USER\\", \\"bsaez\\")',
    )
    text = text.replace(
        'DB_PASSWORD = \\"&DebZ!w4FSYjIft\\"',
        'DB_PASSWORD = os.getenv(\\"SQL_TABLE_DB_PASSWORD\\", \\"REEMPLAZAR_PASSWORD\\")',
    )
    text = text.replace(
        'DB_PASSWORD = \\"REEMPLAZAR_PASSWORD\\"',
        'DB_PASSWORD = os.getenv(\\"SQL_TABLE_DB_PASSWORD\\", \\"REEMPLAZAR_PASSWORD\\")',
    )

    if text != original:
        path.write_text(text, encoding="utf-8")
        return True
    return False


def main() -> None:
    updated = 0
    for path in ROOT.glob("*.ipynb"):
        if update_notebook(path):
            updated += 1
    print(f"notebooks_actualizados={updated}")


if __name__ == "__main__":
    main()
