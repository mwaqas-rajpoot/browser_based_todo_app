"""Share the PostgreSQL configuration with the regular application."""
from .database import engine, get_session, get_db_session, init_db
