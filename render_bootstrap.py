import os
import subprocess
import sys
from pathlib import Path

from psycopg import sql
from sqlalchemy import create_engine
from sqlalchemy.engine import make_url

from app.config import database_url_from_env

RUNTIME_ROLE = "rutafacil_app"
DATABASE_NAME = "rutafacil"


def initialize_database() -> str:
    owner_url = database_url_from_env({"DATABASE_URL": os.environ["DATABASE_URL"]})
    parsed_url = make_url(owner_url)
    if parsed_url.get_backend_name() != "postgresql":
        raise RuntimeError("Render requiere una URL PostgreSQL en DATABASE_URL")
    if parsed_url.database != DATABASE_NAME:
        raise RuntimeError(f"La base debe llamarse {DATABASE_NAME} porque schema.sql la referencia")

    password = os.environ.get("APP_DB_PASSWORD", "")
    if len(password) < 32:
        raise RuntimeError("APP_DB_PASSWORD debe tener al menos 32 caracteres")

    schema = Path(__file__).with_name("schema.sql").read_text(encoding="utf-8")
    engine = create_engine(owner_url)
    connection = engine.raw_connection()
    try:
        with connection.cursor() as cursor:
            cursor.execute(schema, prepare=False)
            cursor.execute(
                sql.SQL("ALTER ROLE {} WITH PASSWORD {}").format(
                    sql.Identifier(RUNTIME_ROLE), sql.Literal(password)
                )
            )
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()
        engine.dispose()

    return owner_url


def main() -> None:
    owner_url = initialize_database()
    migration_env = os.environ.copy()
    migration_env["DATABASE_URL"] = owner_url
    migration_env.pop("DATABASE_RUNTIME_ROLE", None)
    migration_env.pop("APP_DB_PASSWORD", None)
    subprocess.run(
        [sys.executable, "-m", "flask", "--app", "app:create_app", "db", "upgrade"],
        check=True,
        env=migration_env,
    )

    port = os.environ.get("PORT", "10000")
    if not port.isdecimal() or not 1 <= int(port) <= 65535:
        raise RuntimeError("PORT debe ser un puerto válido")
    os.execvp(
        "gunicorn",
        [
            "gunicorn",
            "--workers",
            "1",
            "--threads",
            "4",
            "--timeout",
            "60",
            "--bind",
            f"0.0.0.0:{port}",
            "app:create_app()",
        ],
    )


if __name__ == "__main__":
    main()
