"""Copy application data to an empty hosted PostgreSQL database and switch .env.

The local database is retained for rollback. Existing hosted data is never overwritten.
Run while application writes are paused.
"""
from pathlib import Path

from dotenv import dotenv_values, set_key
from sqlalchemy import create_engine
from sqlalchemy.engine import make_url
from sqlmodel import SQLModel

from src.models.user import User
from src.models.task import Task


def main():
    env_path = Path(__file__).resolve().parent / ".env"
    settings = dotenv_values(env_path)
    source_url = settings["DATABASE_URL"]
    target_url = settings["HOSTED_DATABASE_URL"]
    if not source_url or not target_url:
        raise RuntimeError("Both DATABASE_URL and HOSTED_DATABASE_URL are required")
    if source_url == target_url:
        raise RuntimeError("Hosted database is already active; migration skipped")
    if make_url(target_url).get_backend_name() != "postgresql":
        raise RuntimeError("Hosted destination must use PostgreSQL")

    source = create_engine(source_url, connect_args={"connect_timeout": 15}, hide_parameters=True)
    target = create_engine(target_url, connect_args={"connect_timeout": 15}, hide_parameters=True)
    try:
        with source.connect().execution_options(isolation_level="REPEATABLE READ") as src:
            with src.begin(), target.begin() as dst:
                SQLModel.metadata.create_all(dst)
                for model in (User, Task):
                    table = model.__table__
                    if dst.execute(table.select().limit(1)).first() is not None:
                        raise RuntimeError("Destination tables contain data; refusing to overwrite")
                    rows = [dict(row) for row in src.execute(table.select()).mappings()]
                    if rows:
                        dst.execute(table.insert(), rows)
                    copied = [dict(row) for row in dst.execute(table.select()).mappings()]
                    sort_key = lambda row: str(row["id"])
                    if sorted(rows, key=sort_key) != sorted(copied, key=sort_key):
                        raise RuntimeError("Copied data does not match source; rolling back")
                    print(f"Verified {len(rows)} {table.name}: all fields match")
        set_key(str(env_path), "LOCAL_DATABASE_URL", source_url)
        set_key(str(env_path), "DATABASE_URL", target_url)
        print("Hosted PostgreSQL is configured; local database retained for rollback")
    finally:
        source.dispose()
        target.dispose()


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        # Connection exceptions can contain credentials or record values.
        print(f"Migration stopped ({type(exc).__name__}); do not switch the backend until verified")
        raise SystemExit(1) from None
