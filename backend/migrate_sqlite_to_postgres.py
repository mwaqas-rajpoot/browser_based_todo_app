"""Copy the local SQLite database to an empty PostgreSQL database, then switch .env."""
from datetime import datetime
from pathlib import Path
import sqlite3

from dotenv import dotenv_values, set_key
from sqlalchemy.engine import URL
from sqlmodel import SQLModel, create_engine

from src.models.user import User
from src.models.task import Task


def main():
    backend = Path(__file__).resolve().parent
    source = backend / "todo_app.db"
    if not source.is_file():
        raise RuntimeError("SQLite source database does not exist")
    settings = dotenv_values(backend.parent / ".env.docker")
    url = URL.create(
        "postgresql", username=settings["POSTGRES_USER"],
        password=settings["POSTGRES_PASSWORD"], host="127.0.0.1",
        port=5432, database=settings["POSTGRES_DB"],
    )
    target = create_engine(url, connect_args={"connect_timeout": 10})
    SQLModel.metadata.create_all(target)
    backup_dir = backend / "backups"
    backup_dir.mkdir(exist_ok=True)
    backup = backup_dir / f"before_postgres_{datetime.now():%Y%m%d_%H%M%S}.db"
    with sqlite3.connect(source.as_uri() + "?mode=ro", uri=True) as original:
        with sqlite3.connect(backup) as snapshot:
            original.backup(snapshot)
    old = create_engine(URL.create("sqlite", database=str(backup)))
    with old.connect() as src, target.begin() as dst:
        for model in (User, Task):
            table = model.__table__
            if dst.execute(table.select().limit(1)).first() is not None:
                raise RuntimeError(f"Target {table.name} is not empty; refusing to overwrite")
            rows = [dict(row) for row in src.execute(table.select()).mappings()]
            if rows:
                dst.execute(table.insert(), rows)
            copied = [dict(row) for row in dst.execute(table.select()).mappings()]
            assert sorted(rows, key=lambda row: str(row['id'])) == sorted(copied, key=lambda row: str(row['id']))
            print(f"Verified {len(rows)} {table.name} (all fields match)")
    # Switch only after the PostgreSQL transaction commits successfully.
    set_key(str(backend / ".env"), "DATABASE_URL", url.render_as_string(hide_password=False))
    print(f"Backend configured for PostgreSQL: {url.host}:{url.port}/{url.database}")
    print(f"SQLite backup retained: {backup}")
    old.dispose()
    target.dispose()


if __name__ == "__main__":
    main()
