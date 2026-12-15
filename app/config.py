import math
import os
from collections.abc import Mapping
from typing import Any

from dotenv import load_dotenv
from sqlalchemy.engine import make_url

load_dotenv()

DEFAULT_SECRET_KEY = "local-development-flask-secret-change-before-deploy"
DEFAULT_JWT_SECRET_KEY = "local-development-jwt-secret-change-before-deploy"


def database_url_from_env(env: Mapping[str, str] | None = None) -> str:
    values = os.environ if env is None else env
    raw_url = values.get(
        "DATABASE_URL", "postgresql+psycopg://rutafacil:rutafacil@localhost:5432/rutafacil"
    )
    url = make_url(raw_url)
    if url.get_backend_name() == "postgresql":
        url = url.set(drivername="postgresql+psycopg")

    runtime_role = values.get("DATABASE_RUNTIME_ROLE")
    if runtime_role:
        if runtime_role != "rutafacil_app":
            raise RuntimeError("DATABASE_RUNTIME_ROLE debe ser rutafacil_app")
        if url.get_backend_name() != "postgresql":
            raise RuntimeError("DATABASE_RUNTIME_ROLE requiere una base de datos PostgreSQL")
        runtime_password = values.get("APP_DB_PASSWORD", "")
        if len(runtime_password) < 32:
            raise RuntimeError("APP_DB_PASSWORD debe tener al menos 32 caracteres en Render")
        url = url.set(username=runtime_role, password=runtime_password)

    return url.render_as_string(hide_password=False)


class BaseConfig:
    MAX_CONTENT_LENGTH = 5 * 1024 * 1024
    SECRET_KEY = os.getenv("SECRET_KEY", DEFAULT_SECRET_KEY)
    JWT_SECRET_KEY = os.getenv("JWT_SECRET_KEY", DEFAULT_JWT_SECRET_KEY)
    SQLALCHEMY_DATABASE_URI = database_url_from_env()
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    OSRM_URL = os.getenv("OSRM_URL", "http://127.0.0.1:5001").rstrip("/")
    NOMINATIM_USER_AGENT = (
        os.getenv("NOMINATIM_USER_AGENT", "RutaFacil/1.0").strip() or "RutaFacil/1.0"
    )
    PICKUP_GEOFENCE_BOUNDS = (
        float(os.getenv("PICKUP_LAT_MIN", "-16.65")),
        float(os.getenv("PICKUP_LAT_MAX", "-16.35")),
        float(os.getenv("PICKUP_LNG_MIN", "-68.30")),
        float(os.getenv("PICKUP_LNG_MAX", "-68.00")),
    )
    PICKUP_GEOFENCE_WARNING_DEGREES = float(
        os.getenv("PICKUP_GEOFENCE_WARNING_DEGREES", "0.01")
    )
    CORS_ORIGINS = [
        origin.strip() for origin in os.getenv("CORS_ORIGINS", "").split(",") if origin.strip()
    ]
    JWT_ACCESS_TOKEN_EXPIRES = 900
    JWT_REFRESH_TOKEN_EXPIRES = 2592000
    JWT_TOKEN_LOCATION = ["headers", "cookies"]
    JWT_COOKIE_CSRF_PROTECT = True
    JWT_CSRF_CHECK_FORM = True
    JWT_COOKIE_SAMESITE = "Lax"
    JWT_COOKIE_SECURE = False
    JWT_ACCESS_COOKIE_PATH = "/"
    JWT_REFRESH_COOKIE_PATH = "/api/auth"
    JWT_REFRESH_CSRF_COOKIE_PATH = "/"
    JWT_ACCESS_CSRF_HEADER_NAME = "X-CSRF-TOKEN"
    JWT_REFRESH_CSRF_HEADER_NAME = "X-CSRF-TOKEN"


class DevelopmentConfig(BaseConfig):
    DEBUG = True


class TestingConfig(BaseConfig):
    TESTING = True
    SQLALCHEMY_DATABASE_URI = os.getenv("TEST_DATABASE_URL", "sqlite:///:memory:")


class ProductionConfig(BaseConfig):
    DEBUG = False
    JWT_COOKIE_SECURE = True

    @classmethod
    def validate(cls):
        if (
            cls.SECRET_KEY == DEFAULT_SECRET_KEY
            or cls.JWT_SECRET_KEY == DEFAULT_JWT_SECRET_KEY
            or len(cls.SECRET_KEY) < 32
            or len(cls.JWT_SECRET_KEY) < 32
        ):
            raise RuntimeError(
                "SECRET_KEY y JWT_SECRET_KEY deben ser secretos únicos de al menos 32 caracteres"
            )
        if "*" in cls.CORS_ORIGINS:
            raise RuntimeError("CORS_ORIGINS debe restringirse en producción")


def validate_pickup_geofence(config: Mapping[str, Any]) -> None:
    bounds = config["PICKUP_GEOFENCE_BOUNDS"]
    lat_min, lat_max, lng_min, lng_max = bounds
    valid = (
        all(math.isfinite(value) for value in bounds)
        and -90 <= lat_min < lat_max <= 90
        and -180 <= lng_min < lng_max <= 180
        and math.isfinite(config["PICKUP_GEOFENCE_WARNING_DEGREES"])
        and config["PICKUP_GEOFENCE_WARNING_DEGREES"] >= 0
    )
    if not valid:
        raise RuntimeError("La geocerca de recojos está mal configurada")
