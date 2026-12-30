import hashlib
from pathlib import Path
import pymysql
from app.core.config import settings

MIGRATIONS_DIR = Path(__file__).resolve().parents[2] / "migrations"


def _root_conn():
    return pymysql.connect(
        host=settings.db_host,
        port=settings.db_port,
        user=settings.db_root_user,
        password=settings.db_root_password,
        autocommit=True,
        connect_timeout=5,
    )


def _conn():
    return pymysql.connect(
        host=settings.db_host,
        port=settings.db_port,
        user=settings.db_user,
        password=settings.db_password,
        database=settings.db_name,
        autocommit=True,
        connect_timeout=5,
    )


def ensure_database():
    try:
        conn = _root_conn()
    except Exception as e:
        # DB may already exist; fall back to service user connection.
        print(f"recommendation migration: root DB connect skipped ({e})")
        return
    try:
        with conn.cursor() as cur:
            cur.execute(f"CREATE DATABASE IF NOT EXISTS `{settings.db_name}`")
    finally:
        conn.close()


def ensure_schema_table(cur):
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS schema_migrations (
            id INT AUTO_INCREMENT PRIMARY KEY,
            name VARCHAR(255) NOT NULL UNIQUE,
            checksum CHAR(64) NOT NULL,
            applied_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
        """
    )


def _checksum(content: str) -> str:
    return hashlib.sha256(content.encode("utf-8")).hexdigest()


def run_migrations():
    ensure_database()
    conn = _conn()
    try:
        with conn.cursor() as cur:
            ensure_schema_table(cur)
            cur.execute("SELECT name, checksum FROM schema_migrations")
            applied = {row[0]: row[1] for row in cur.fetchall()}
            for path in sorted(MIGRATIONS_DIR.glob("*.sql")):
                sql = path.read_text(encoding="utf-8")
                name = path.name
                digest = _checksum(sql)
                if name in applied:
                    if applied[name] != digest:
                        raise RuntimeError(f"Migration checksum mismatch: {name}")
                    continue
                for statement in [s.strip() for s in sql.split(";") if s.strip()]:
                    cur.execute(statement)
                cur.execute(
                    "INSERT INTO schema_migrations (name, checksum) VALUES (%s, %s)",
                    (name, digest),
                )
                print(f"applied migration: {name}")
    finally:
        conn.close()
