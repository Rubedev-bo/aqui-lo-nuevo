from flask import current_app, g, has_app_context, request
from flask_jwt_extended import get_jwt, verify_jwt_in_request
from sqlalchemy import event, text
from sqlalchemy.exc import SQLAlchemyError

from app.extensions import db


class TenantIsolationError(RuntimeError):
    pass


def _require_rls_role():
    if db.session.get_bind().dialect.name != "postgresql":
        return
    if getattr(g, "rls_role_checked", False):
        return
    bypasses_rls = db.session.execute(
        text(
            "SELECT rolsuper OR rolbypassrls FROM pg_roles "
            "WHERE rolname = current_user"
        )
    ).scalar_one_or_none()
    if bypasses_rls is not False:
        raise TenantIsolationError(
            "PostgreSQL debe conectarse con un rol que no sea superusuario ni omita RLS"
        )
    g.rls_role_checked = True


def _restore_context_after_transaction_begin(session, transaction, connection):
    if not has_app_context():
        return
    empresa_id = getattr(g, "empresa_id", None)
    if empresa_id is not None and connection.dialect.name == "postgresql":
        connection.execute(
            text("SELECT set_config('app.empresa_id', :empresa_id, true)"),
            {"empresa_id": str(_tenant_id(empresa_id))},
        )


def _tenant_id(value: object) -> int:
    if isinstance(value, bool):
        raise ValueError("empresa_id debe ser un entero positivo")
    if not isinstance(value, (int, str)):
        raise ValueError("empresa_id debe ser un entero positivo")
    try:
        empresa_id = int(value)
    except (TypeError, ValueError) as exc:
        raise ValueError("empresa_id debe ser un entero positivo") from exc
    if empresa_id <= 0:
        raise ValueError("empresa_id debe ser un entero positivo")
    return empresa_id


def set_tenant_context(empresa_id: object) -> int:
    tenant_id = _tenant_id(empresa_id)
    g.empresa_id = tenant_id
    if db.session.get_bind().dialect.name == "postgresql":
        _require_rls_role()
        db.session.execute(
            text("SELECT set_config('app.empresa_id', :empresa_id, true)"),
            {"empresa_id": str(tenant_id)},
        )
    return tenant_id


def get_current_empresa_id() -> int:
    tenant_id = getattr(g, "empresa_id", None)
    if tenant_id is None:
        raise RuntimeError("No hay contexto de empresa activo")
    tenant_id = _tenant_id(tenant_id)
    if db.session.get_bind().dialect.name == "postgresql":
        current_id = db.session.execute(
            text("SELECT NULLIF(current_setting('app.empresa_id', true), '')::integer")
        ).scalar_one_or_none()
        if current_id != tenant_id:
            raise RuntimeError("El contexto de empresa PostgreSQL no coincide con la petición")
    return tenant_id


def tenant_middleware(app):
    session_factory = db.session.session_factory
    if not event.contains(session_factory, "after_begin", _restore_context_after_transaction_begin):
        event.listen(session_factory, "after_begin", _restore_context_after_transaction_begin)

    @app.before_request
    def establish_authenticated_tenant():
        is_public_page = (
            request.path in {"/", "/health", "/ready", "/favicon.ico"}
            or request.path.startswith("/static/")
            or (request.path == "/login" and request.method == "GET")
        )
        if not is_public_page:
            try:
                _require_rls_role()
            except TenantIsolationError as exc:
                current_app.logger.error("Configuración RLS insegura: %s", exc)
                return {"error": str(exc)}, 503
            except SQLAlchemyError:
                current_app.logger.exception("No se pudo validar el rol PostgreSQL de RLS")
                db.session.rollback()
                return {
                    "error": "No se pudo validar la configuración de seguridad de PostgreSQL"
                }, 503
        if is_public_page:
            return
        if request.method == "POST" and request.endpoint in {
            "auth.login",
            "auth_pages.login_page",
        }:
            return
        verify_jwt_in_request(
            optional=True,
            refresh=request.endpoint in {"auth.refresh", "auth.logout_refresh"},
        )
        claims = get_jwt()
        empresa_id = claims.get("empresa_id")
        if empresa_id is not None:
            set_tenant_context(empresa_id)
