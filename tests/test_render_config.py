import unittest

from sqlalchemy.engine import make_url

from app.config import database_url_from_env


class RenderDatabaseConfigTests(unittest.TestCase):
    def test_render_postgres_url_uses_psycopg_and_restricted_role(self):
        uri = database_url_from_env(
            {
                "DATABASE_URL": "postgresql://owner:owner%40pass@db.example:5432/rutafacil",
                "DATABASE_RUNTIME_ROLE": "rutafacil_app",
                "APP_DB_PASSWORD": "runtime-password-with-at-least-32-characters",
            }
        )

        url = make_url(uri)
        self.assertEqual(url.drivername, "postgresql+psycopg")
        self.assertEqual(url.username, "rutafacil_app")
        self.assertEqual(url.password, "runtime-password-with-at-least-32-characters")
        self.assertEqual(url.host, "db.example")
        self.assertEqual(url.database, "rutafacil")

    def test_restricted_role_requires_a_strong_password(self):
        with self.assertRaisesRegex(RuntimeError, "APP_DB_PASSWORD"):
            database_url_from_env(
                {
                    "DATABASE_URL": "postgresql://owner:secret@db.example/rutafacil",
                    "DATABASE_RUNTIME_ROLE": "rutafacil_app",
                    "APP_DB_PASSWORD": "short",
                }
            )

    def test_restricted_role_cannot_be_overridden(self):
        with self.assertRaisesRegex(RuntimeError, "DATABASE_RUNTIME_ROLE"):
            database_url_from_env(
                {
                    "DATABASE_URL": "postgresql://owner:secret@db.example/rutafacil",
                    "DATABASE_RUNTIME_ROLE": "owner",
                    "APP_DB_PASSWORD": "runtime-password-with-at-least-32-characters",
                }
            )
