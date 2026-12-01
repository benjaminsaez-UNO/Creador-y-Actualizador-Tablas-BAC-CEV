"""Configuración PostgreSQL común para la interfaz y los notebooks."""
from __future__ import annotations

import os
from pathlib import Path
from tempfile import NamedTemporaryFile

from dotenv import dotenv_values, set_key

ENV_FILE = Path(os.environ['PANEL_USER_DIR']) / '.env' if os.environ.get('PANEL_USER_DIR') else Path(__file__).resolve().parents[1] / '.env'
DB_DEFAULTS = {
    "SQL_TABLE_DB_HOST": "dwh2-0.ccwgniwt3oej.us-west-1.rds.amazonaws.com",
    "SQL_TABLE_DB_PORT": "5432",
    "SQL_TABLE_DB_NAME": "staging",
    "SQL_TABLE_DB_USER": "",
    "SQL_TABLE_DB_PASSWORD": "",
}


def get_database_config(env_file: Path = ENV_FILE) -> dict[str, str]:
    """Las variables de ejecución prevalecen sobre el .env, luego los valores base."""
    saved = dotenv_values(env_file, encoding="utf-8", interpolate=False)
    return {key: os.environ.get(key, saved.get(key) or default)
            for key, default in DB_DEFAULTS.items()}


def validate_database_config(values: dict[str, str]) -> None:
    for key, label in (("HOST", "Servidor"), ("NAME", "Base de datos"),
                       ("USER", "Usuario"), ("PASSWORD", "Clave")):
        if not values.get(f"SQL_TABLE_DB_{key}"):
            raise ValueError(f"Completa el campo {label}.")
    try:
        port = int(values.get("SQL_TABLE_DB_PORT", ""))
    except ValueError:
        raise ValueError("El puerto debe ser un número entre 1 y 65535.") from None
    if not 1 <= port <= 65535:
        raise ValueError("El puerto debe ser un número entre 1 y 65535.")


def save_database_config(values: dict[str, str], env_file: Path = ENV_FILE) -> None:
    """Guarda sin interpolar caracteres de la clave y conserva otras variables."""
    validate_database_config(values)
    env_file.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with NamedTemporaryFile(mode="w", encoding="utf-8", dir=env_file.parent,
                                prefix=".env-", suffix=".tmp", delete=False) as handle:
            temporary = Path(handle.name)
            if env_file.exists():
                handle.write(env_file.read_text(encoding="utf-8"))
        for key in DB_DEFAULTS:
            set_key(str(temporary), key, values[key], quote_mode="always")
        temporary.replace(env_file)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
