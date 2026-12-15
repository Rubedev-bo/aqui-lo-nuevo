import logging
import os
import subprocess
from pathlib import Path

import click
import requests
from flask import (
    Flask,
    current_app,
    g,
    jsonify,
    make_response,
    redirect,
    render_template,
    request,
    url_for,
)
from flask_cors import CORS
from flask_jwt_extended import unset_jwt_cookies
from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import SQLAlchemyError

from app.extensions import db, jwt, ma, migrate
from app.utils.tenant import tenant_middleware

logger = logging.getLogger(__name__)


def create_app(config_name=None):
    app = Flask(__name__)
    if config_name is None:
        config_name = os.getenv("FLASK_ENV", "development")
    configurations = {
        "development": "app.config.DevelopmentConfig",
        "testing": "app.config.TestingConfig",
        "production": "app.config.ProductionConfig",
    }
    app.config.from_object(configurations.get(config_name, configurations["development"]))
    from app.config import validate_pickup_geofence

    validate_pickup_geofence(app.config)
    if config_name == "production":
        from app.config import ProductionConfig

        ProductionConfig.validate()

    db.init_app(app)
    migrate.init_app(app, db)
    ma.init_app(app)
    jwt.init_app(app)
    CORS(app, origins=app.config["CORS_ORIGINS"])
    tenant_middleware(app)

    from app import models  # noqa: F401
    from app.blueprints.admin.routes import bp as admin_bp
    from app.blueprints.admin.routes import pages_bp as admin_pages_bp
    from app.blueprints.auth.routes import bp as auth_bp
    from app.blueprints.auth.routes import pages_bp as auth_pages_bp
    from app.blueprints.chofer.routes import bp as chofer_bp
    from app.blueprints.chofer.routes import pages_bp as chofer_pages_bp
    from app.blueprints.flota.routes import bp as flota_bp
    from app.blueprints.flota.routes import pages_bp as flota_pages_bp
    from app.blueprints.operaciones.routes import bp as operaciones_bp
    from app.blueprints.operaciones.routes import pages_bp as operaciones_pages_bp
    from app.blueprints.reportes.routes import bp as reportes_bp
    from app.blueprints.reportes.routes import pages_bp as reportes_pages_bp
    from app.models.seguridad import TokenRevocado
    from app.utils.tenant import set_tenant_context

    @jwt.token_in_blocklist_loader
    def is_token_revoked(jwt_header, jwt_payload):
        try:
            set_tenant_context(jwt_payload.get("empresa_id"))
        except ValueError:
            return True
        return TokenRevocado.query.filter_by(jti=jwt_payload["jti"]).first() is not None

    app.register_blueprint(auth_bp, url_prefix="/api/auth")
    app.register_blueprint(admin_bp, url_prefix="/api/admin")
    app.register_blueprint(flota_bp, url_prefix="/api/flota")
    app.register_blueprint(operaciones_bp, url_prefix="/api/operaciones")
    app.register_blueprint(chofer_bp, url_prefix="/api/chofer")
    app.register_blueprint(reportes_bp, url_prefix="/api/reportes")
    app.register_blueprint(reportes_pages_bp)
    app.register_blueprint(auth_pages_bp)
    app.register_blueprint(flota_pages_bp)
    app.register_blueprint(admin_pages_bp)
    app.register_blueprint(operaciones_pages_bp)
    app.register_blueprint(chofer_pages_bp)

    @app.context_processor
    def inject_web_context():
        return {
            "web_user": getattr(g, "web_user", None),
            "web_roles": getattr(g, "web_roles", []),
            "web_company_id": getattr(g, "web_company_id", None),
            "web_csrf_token": getattr(g, "web_csrf_token", ""),
        }

    def jwt_error_response(message, status):
        if request.path == "/login" and request.method == "GET":
            response = make_response(render_template("auth/login.html"))
            unset_jwt_cookies(response)
            return response
        if request.path.startswith(("/admin", "/flota", "/logout")):
            return redirect(url_for("auth_pages.login_page", next=request.path))
        return jsonify({"error": message}), status

    @jwt.unauthorized_loader
    def missing_jwt(_reason):
        return jwt_error_response("Autenticación requerida", 401)

    @jwt.invalid_token_loader
    def invalid_jwt(_reason):
        return jwt_error_response("Token inválido", 401)

    @jwt.expired_token_loader
    def expired_jwt(_header, _payload):
        return jwt_error_response("La sesión expiró", 401)

    @jwt.revoked_token_loader
    def revoked_jwt(_header, _payload):
        return jwt_error_response("La sesión fue revocada", 401)

    @jwt.needs_fresh_token_loader
    def non_fresh_jwt(_header, _payload):
        return jwt_error_response("Se requiere una sesión renovada", 401)

    @app.errorhandler(404)
    def not_found(error):
        if request.accept_mimetypes.accept_html > request.accept_mimetypes.accept_json:
            return render_template(
                "errors/error.html", status=404, message="No encontramos esa página."
            ), 404
        return jsonify({"error": "Recurso no encontrado"}), 404

    @app.errorhandler(403)
    def forbidden(error):
        if request.accept_mimetypes.accept_html > request.accept_mimetypes.accept_json:
            return render_template(
                "errors/error.html", status=403, message="No tienes permiso para ver esta sección."
            ), 403
        return jsonify({"error": "Permisos insuficientes"}), 403

    @app.errorhandler(409)
    def conflict(error):
        return jsonify({"error": "Conflicto"}), 409

    @app.errorhandler(422)
    def unprocessable(error):
        return jsonify({"error": "Entidad no procesable"}), 422

    @app.errorhandler(413)
    def request_too_large(error):
        return jsonify({"error": "El archivo o solicitud supera el límite de 5 MB"}), 413

    @app.errorhandler(500)
    def internal(error):
        app.logger.exception("Error interno")
        return jsonify({"error": "Error interno"}), 500

    @app.teardown_request
    def rollback_failed_request(error):
        if error is not None:
            db.session.rollback()

    @app.after_request
    def add_security_headers(response):
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault(
            "Permissions-Policy",
            "camera=(), microphone=(), geolocation=(self)",
        )
        response.headers.setdefault(
            "Content-Security-Policy",
            "default-src 'self'; base-uri 'self'; form-action 'self'; "
            "frame-ancestors 'none'; script-src 'self'; style-src 'self'; "
            "img-src 'self' data: https://*.tile.openstreetmap.org; "
            "font-src 'self'; connect-src 'self'",
        )
        return response

    def dependency_status():
        checks = {"postgresql": "error", "osrm": "error"}
        try:
            db.session.execute(text("SELECT 1")).scalar_one()
            checks["postgresql"] = "ok"
            if db.session.get_bind().dialect.name == "postgresql":
                bypasses_rls = db.session.execute(
                    text(
                        "SELECT rolsuper OR rolbypassrls FROM pg_roles "
                        "WHERE rolname = current_user"
                    )
                ).scalar_one_or_none()
                checks["rls_role"] = "error" if bypasses_rls is not False else "ok"
        except SQLAlchemyError:
            logger.warning("La comprobación de PostgreSQL falló", exc_info=True)
            db.session.rollback()

        try:
            response = requests.get(
                f"{app.config['OSRM_URL']}/route/v1/driving/-68.1193,-16.5000;-68.15,-16.49",
                params={"overview": "false"},
                timeout=2,
            )
            response.raise_for_status()
            payload = response.json()
            if isinstance(payload, dict) and payload.get("code") == "Ok":
                checks["osrm"] = "ok"
            else:
                logger.warning("OSRM respondió sin una ruta válida en health check")
        except (requests.RequestException, ValueError):
            logger.warning("La comprobación de OSRM falló", exc_info=True)

        healthy = all(value == "ok" for value in checks.values())
        return jsonify(
            {
                "status": "ok" if healthy else "degraded",
                "checks": checks,
                "osrm_url": app.config["OSRM_URL"],
            }
        ), 200 if healthy else 503

    @app.get("/health")
    def health():
        return dependency_status()

    @app.get("/ready")
    def ready():
        return dependency_status()

    @app.get("/")
    def home():
        return redirect(url_for("auth_pages.login_page"))

    @app.cli.command("create-admin")
    @click.option("--empresa-nombre", prompt=True, help="Nombre de la primera empresa.")
    @click.option("--base-latitud", type=float, prompt=True)
    @click.option("--base-longitud", type=float, prompt=True)
    @click.option("--nombre", prompt=True, help="Nombre del administrador.")
    @click.option("--email", prompt=True)
    def create_admin(empresa_nombre, base_latitud, base_longitud, nombre, email):
        from app.models.empresa import Empresa
        from app.models.seguridad import Rol, Usuario, UsuarioRol
        from app.utils.security import hash_password
        from app.utils.tenant import set_tenant_context

        if not -90 <= base_latitud <= 90 or not -180 <= base_longitud <= 180:
            raise click.ClickException("Las coordenadas de la base están fuera de rango")
        if not empresa_nombre.strip() or not nombre.strip():
            raise click.ClickException("El nombre de la empresa y del administrador son requeridos")
        password = click.prompt(
            "Contraseña (mínimo 12 caracteres)",
            hide_input=True,
            confirmation_prompt=True,
        )
        if len(password) < 12:
            raise click.ClickException("La contraseña debe tener al menos 12 caracteres")
        normalized_email = email.strip().lower()
        if "@" not in normalized_email:
            raise click.ClickException("El correo no es válido")
        try:
            company = Empresa(
                nombre=empresa_nombre.strip(),
                base_latitud=base_latitud,
                base_longitud=base_longitud,
            )
            db.session.add(company)
            db.session.flush()
            set_tenant_context(company.id)
            if Usuario.query.filter_by(
                empresa_id=company.id,
                email=normalized_email,
            ).first():
                raise click.ClickException("Ya existe un usuario con ese correo")
            role = Rol.query.filter_by(nombre="Administrador").first()
            if role is None:
                raise click.ClickException(
                    "No existe el rol Administrador; aplica schema.sql primero"
                )
            user = Usuario(
                empresa_id=company.id,
                nombre=nombre.strip(),
                email=normalized_email,
                password_hash=hash_password(password),
            )
            db.session.add(user)
            db.session.flush()
            db.session.add(UsuarioRol(usuario_id=user.id, rol_id=role.id))
            db.session.commit()
        except click.ClickException:
            db.session.rollback()
            raise
        except SQLAlchemyError as exc:
            db.session.rollback()
            raise click.ClickException(f"No se pudo crear el administrador: {exc}") from exc
        click.echo(f"Empresa {company.id} y administrador {user.id} creados correctamente.")

    def postgres_cli_environment():
        database_url = make_url(current_app.config["SQLALCHEMY_DATABASE_URI"])
        if database_url.get_backend_name() != "postgresql":
            raise click.ClickException("Los comandos de respaldo requieren PostgreSQL")
        environment = os.environ.copy()
        if database_url.password:
            environment["PGPASSWORD"] = database_url.password
        args = []
        if database_url.host:
            args.extend(["--host", database_url.host])
        if database_url.port:
            args.extend(["--port", str(database_url.port)])
        if database_url.username:
            args.extend(["--username", database_url.username])
        if database_url.database:
            args.extend(["--dbname", database_url.database])
        return environment, args, database_url.database

    @app.cli.command("backup-db")
    @click.option("--output", type=click.Path(path_type=Path), required=True)
    @click.option("--overwrite", is_flag=True, help="Permite reemplazar un archivo existente.")
    def backup_db(output, overwrite):
        output = output.expanduser().resolve()
        if output.exists() and not overwrite:
            raise click.ClickException("El archivo existe; usa --overwrite para reemplazarlo")
        if not output.parent.is_dir():
            raise click.ClickException("La carpeta de destino no existe")
        environment, connection_args, _database_name = postgres_cli_environment()
        command = [
            "pg_dump",
            *connection_args,
            "--format=custom",
            "--no-owner",
            "--no-privileges",
            "--file",
            str(output),
        ]
        try:
            subprocess.run(command, env=environment, check=True, capture_output=True, text=True)
        except FileNotFoundError as exc:
            raise click.ClickException(
                "No se encontró pg_dump; instala las herramientas cliente de PostgreSQL"
            ) from exc
        except subprocess.CalledProcessError as exc:
            raise click.ClickException(f"pg_dump falló con código {exc.returncode}") from exc
        click.echo(f"Respaldo creado: {output}")

    @app.cli.command("restore-db")
    @click.option(
        "--input",
        "input_file",
        type=click.Path(exists=True, dir_okay=False, path_type=Path),
        required=True,
    )
    @click.option(
        "--confirm-database",
        required=True,
        help="Debe coincidir exactamente con la base destino.",
    )
    def restore_db(input_file, confirm_database):
        input_file = input_file.resolve()
        environment, connection_args, database_name = postgres_cli_environment()
        if not database_name or confirm_database != database_name:
            raise click.ClickException(
                "El nombre de confirmación no coincide con la base configurada"
            )
        inspect_command = ["pg_restore", "--list", str(input_file)]
        restore_command = [
            "pg_restore",
            *connection_args,
            "--clean",
            "--if-exists",
            "--no-owner",
            "--no-privileges",
            "--exit-on-error",
            str(input_file),
        ]
        try:
            subprocess.run(
                inspect_command,
                env=environment,
                check=True,
                capture_output=True,
                text=True,
            )
        except FileNotFoundError as exc:
            raise click.ClickException(
                "No se encontró pg_restore; instala las herramientas cliente de PostgreSQL"
            ) from exc
        except subprocess.CalledProcessError as exc:
            raise click.ClickException(
                "El archivo no parece un respaldo PostgreSQL válido"
            ) from exc
        click.confirm(
            f"Esto reemplazará objetos en la base '{database_name}'. ¿Continuar?",
            abort=True,
        )
        try:
            subprocess.run(
                restore_command,
                env=environment,
                check=True,
                capture_output=True,
                text=True,
            )
        except subprocess.CalledProcessError as exc:
            raise click.ClickException(f"pg_restore falló con código {exc.returncode}") from exc
        click.echo(f"Restauración completada en la base: {database_name}")

    return app
