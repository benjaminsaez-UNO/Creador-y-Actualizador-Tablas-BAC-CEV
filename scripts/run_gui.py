from pathlib import Path
import sys

_root = next(p for p in (Path(__file__).resolve().parent, *Path(__file__).resolve().parents)
             if (p/'motor'/'db_config.py').is_file())
sys.path[:0] = [str(_root/'motor'), str(_root)]
from src.sql_table_creator_ui.app import main


if __name__ == "__main__":
    main()
