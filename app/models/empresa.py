from datetime import UTC, datetime

from app.extensions import db


class Empresa(db.Model):
    __tablename__ = "empresas"
    id = db.Column(db.Integer, primary_key=True)
    nombre = db.Column(db.String(150), nullable=False)
    nit = db.Column(db.String(30), unique=True)
    nombre_base_agencia = db.Column(db.String(100))
    direccion_base_agencia = db.Column(db.String(250))
    base_latitud = db.Column(db.Numeric(10, 7))
    base_longitud = db.Column(db.Numeric(10, 7))
    activo = db.Column(db.Boolean, default=True, nullable=False)
    created_at = db.Column(db.DateTime(timezone=True), default=lambda: datetime.now(UTC))
    updated_at = db.Column(
        db.DateTime(timezone=True),
        default=lambda: datetime.now(UTC),
        onupdate=lambda: datetime.now(UTC),
    )

    usuarios = db.relationship("Usuario", backref="empresa", lazy="select")
    vehiculos = db.relationship("Vehiculo", backref="empresa", lazy="select")
