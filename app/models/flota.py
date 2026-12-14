from datetime import UTC, datetime

from sqlalchemy import UniqueConstraint

from app.extensions import db


class Vehiculo(db.Model):
    __tablename__ = "vehiculos"
    __table_args__ = (UniqueConstraint("empresa_id", "placa", name="uq_vehiculos_empresa_placa"),)
    id = db.Column(db.Integer, primary_key=True)
    empresa_id = db.Column(db.Integer, db.ForeignKey("empresas.id"), nullable=False, index=True)
    placa = db.Column(db.String(20), nullable=False)
    marca = db.Column(db.String(50))
    tipo = db.Column(db.String(50), nullable=False)
    capacidad = db.Column(db.Integer, nullable=False)
    rendimiento_km_l = db.Column(db.Numeric(8, 2), nullable=False)
    combustible = db.Column(db.String(20), nullable=False, default="Gasolina")
    operativo = db.Column(db.Boolean, default=True, nullable=False)
    base_latitud = db.Column(db.Numeric(10, 7))
    base_longitud = db.Column(db.Numeric(10, 7))
    created_at = db.Column(db.DateTime(timezone=True), default=lambda: datetime.now(UTC))


class Chofer(db.Model):
    __tablename__ = "choferes"
    id = db.Column(db.Integer, primary_key=True)
    empresa_id = db.Column(db.Integer, db.ForeignKey("empresas.id"), nullable=False, index=True)
    usuario_id = db.Column(db.Integer, db.ForeignKey("usuarios.id"))
    nombre = db.Column(db.String(150), nullable=False)
    licencia_categoria = db.Column(db.String(20), nullable=False)
    licencia_vigencia = db.Column(db.Date, nullable=False)
    activo = db.Column(db.Boolean, default=True, nullable=False)
    carga_reciente = db.Column(db.Integer, default=0, nullable=False)


class DocumentacionVehiculo(db.Model):
    __tablename__ = "documentacion_vehiculos"
    id = db.Column(db.Integer, primary_key=True)
    empresa_id = db.Column(db.Integer, nullable=False, index=True)
    vehiculo_id = db.Column(db.Integer, db.ForeignKey("vehiculos.id"), nullable=False)
    tipo = db.Column(db.String(50), nullable=False)
    vence = db.Column(db.Date, nullable=False)


class DocumentacionChofer(db.Model):
    __tablename__ = "documentacion_choferes"
    id = db.Column(db.Integer, primary_key=True)
    empresa_id = db.Column(db.Integer, nullable=False, index=True)
    chofer_id = db.Column(db.Integer, db.ForeignKey("choferes.id"), nullable=False)
    tipo = db.Column(db.String(50), nullable=False)
    vence = db.Column(db.Date, nullable=False)
