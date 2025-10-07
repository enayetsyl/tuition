from contextlib import contextmanager
import psycopg
from .config import settings

DSN = f"host={settings.postgres_host} port={settings.postgres_port} dbname={settings.postgres_db} user={settings.postgres_user} password={settings.postgres_password}"

@contextmanager
def get_conn():
    with psycopg.connect(DSN, autocommit=True) as conn:
        yield conn

@contextmanager
def get_cursor():
    with get_conn() as conn:
        with conn.cursor() as cur:
            yield cur
