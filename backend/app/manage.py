"""Command line tasks:  python -m app.manage [migrate | import | seed-demo]"""
import json
import sys

from alembic import command
from alembic.config import Config

from .config import BACKEND_DIR, PROJECT_DIR, get_settings
from .db import new_session
from .services.importer import Importer


def migrate():
    config = Config(str(BACKEND_DIR / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND_DIR / "migrations"))
    command.upgrade(config, "head")


def run_import(folder=None):
    folder = folder or get_settings().data_source_dir
    with new_session() as db:
        report = Importer(db, folder).run()
        print(json.dumps(report.summary, indent=2))
        print(f"{len(report.issues)} issue(s); see Data Quality → Import report")


def main():
    task = sys.argv[1] if len(sys.argv) > 1 else ""
    if task not in ("migrate", "import", "seed-demo"):
        raise SystemExit(__doc__)
    migrate()
    if task == "import":
        run_import()
    elif task == "seed-demo":
        run_import(PROJECT_DIR / "demo_data")


if __name__ == "__main__":
    main()
