from datetime import UTC, datetime

from sqlalchemy import LargeBinary

from app.extensions import db


class ParametroSistema(db.Model):
    __tablename__ = "parametros_sistema"
    id = db.Column(db.Integer, primary_key=True)
    empresa_id = db.Column(db.Integer, nullable=False, index=True)
    clave = db.Column(db.String(100), nullable=False)
    valor = db.Column(db.Numeric(12, 4), nullable=False)


class PrecioCombustible(db.Model):
    __tablename__ = "precios_combustible"
    id = db.Column(db.Integer, primary_key=True)
    empresa_id = db.Column(db.Integer, nullable=False, index=True)
    combustible = db.Column(db.String(20), nullable=False, default="Gasolina")
    precio = db.Column(db.Numeric(10, 2), nullable=False)
    vigente_desde = db.Column(db.Date, nullable=False)


class GastoRuta(db.Model):
    __tablename__ = "gastos_ruta"
    id = db.Column(db.Integer, primary_key=True)
    empresa_id = db.Column(db.Integer, nullable=False, index=True)
    servicio_id = db.Column(db.Integer, db.ForeignKey("servicios.id"), nullable=False)
    tipo = db.Column(db.String(50), nullable=False)
    monto = db.Column(db.Numeric(12, 2), nullable=False)
    fotografia_url = db.Column(db.String(500))
    fotografia_content_type = db.Column(db.String(100))
    fotografia_contenido = db.Column(LargeBinary)
    sincronizado = db.Column(db.Boolean, default=False, nullable=False)
    idempotency_key = db.Column(db.String(100), unique=True)
    created_at = db.Column(db.DateTime(timezone=True), default=lambda: datetime.now(UTC))


class GastoAdicional(db.Model):
    __tablename__ = "gastos_adicionales"
    id = db.Column(db.Integer, primary_key=True)
    empresa_id = db.Column(db.Integer, nullable=False, index=True)
    servicio_id = db.Column(db.Integer, db.ForeignKey("servicios.id"), nullable=False)
    tipo = db.Column(db.String(80), nullable=False)
    descripcion = db.Column(db.String(250), nullable=False)
    monto = db.Column(db.Numeric(12, 2), nullable=False)
    subcontratado = db.Column(db.Boolean, nullable=False, default=False)
    usuario_id = db.Column(db.Integer, db.ForeignKey("usuarios.id"), nullable=False)
    created_at = db.Column(db.DateTime(timezone=True), default=lambda: datetime.now(UTC))


class Comprobante(db.Model):
    __tablename__ = "comprobantes"
    id = db.Column(db.Integer, primary_key=True)
    empresa_id = db.Column(db.Integer, nullable=False, index=True)
    gasto_id = db.Column(db.Integer, db.ForeignKey("gastos_ruta.id"), nullable=False)
    archivo_url = db.Column(db.String(500), nullable=False)
    contenido = db.Column(LargeBinary)
    content_type = db.Column(db.String(100))
    nombre_archivo = db.Column(db.String(255))


class Liquidacion(db.Model):
    __tablename__ = "liquidaciones"
    id = db.Column(db.Integer, primary_key=True)
    empresa_id = db.Column(db.Integer, nullable=False, index=True)
    servicio_id = db.Column(db.Integer, db.ForeignKey("servicios.id"), nullable=False, unique=True)
    monto_total = db.Column(db.Numeric(12, 2), nullable=False)
    cerrado = db.Column(db.Boolean, default=False, nullable=False)
    cerrada_at = db.Column(db.DateTime(timezone=True))
    created_at = db.Column(db.DateTime(timezone=True), default=lambda: datetime.now(UTC))


class AjusteLiquidacion(db.Model):
    __tablename__ = "ajustes_liquidacion"
    id = db.Column(db.Integer, primary_key=True)
    empresa_id = db.Column(db.Integer, nullable=False, index=True)
    liquidacion_id = db.Column(db.Integer, db.ForeignKey("liquidaciones.id"), nullable=False)
    monto = db.Column(db.Numeric(12, 2), nullable=False)
    motivo = db.Column(db.Text, nullable=False)
