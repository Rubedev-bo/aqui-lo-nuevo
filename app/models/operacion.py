from datetime import UTC, datetime

from app.extensions import db


class PaqueteTuristico(db.Model):
    __tablename__ = "paquetes_turisticos"
    id = db.Column(db.Integer, primary_key=True)
    empresa_id = db.Column(db.Integer, db.ForeignKey("empresas.id"), nullable=False, index=True)
    nombre = db.Column(db.String(150), nullable=False)
    destino_latitud = db.Column(db.Numeric(10, 7), nullable=False)
    destino_longitud = db.Column(db.Numeric(10, 7), nullable=False)
    distancia_estimada_km = db.Column(db.Numeric(10, 2), nullable=False, default=0)
    viatico_diario = db.Column(db.Numeric(10, 2), nullable=False, default=0)
    dias = db.Column(db.Integer, nullable=False, default=1)
    activo = db.Column(db.Boolean, default=True, nullable=False)


class Solicitud(db.Model):
    __tablename__ = "solicitudes"
    id = db.Column(db.Integer, primary_key=True)
    empresa_id = db.Column(db.Integer, db.ForeignKey("empresas.id"), nullable=False, index=True)
    paquete_id = db.Column(db.Integer, db.ForeignKey("paquetes_turisticos.id"), nullable=False)
    cliente_nombre = db.Column(db.String(150))
    cliente_telefono = db.Column(db.String(30))
    pasajeros = db.Column(db.Integer, nullable=False)
    personas_derecho_viatico = db.Column(db.Integer, nullable=False, default=0)
    hotel_nombre = db.Column(db.String(150), nullable=False)
    hotel_direccion_texto = db.Column(db.String(250))
    hotel_latitud = db.Column(db.Numeric(10, 7), nullable=False)
    hotel_longitud = db.Column(db.Numeric(10, 7), nullable=False)
    salida = db.Column(db.DateTime(timezone=True), nullable=False)
    retorno = db.Column(db.DateTime(timezone=True), nullable=False)
    estado = db.Column(db.String(30), default="Nueva", nullable=False)
    created_at = db.Column(db.DateTime(timezone=True), default=lambda: datetime.now(UTC))


class ParadaSolicitud(db.Model):
    __tablename__ = "paradas_solicitud"
    __table_args__ = (
        db.UniqueConstraint(
            "empresa_id",
            "solicitud_id",
            "orden",
            name="uq_solicitud_parada_orden",
        ),
    )
    id = db.Column(db.Integer, primary_key=True)
    empresa_id = db.Column(db.Integer, nullable=False, index=True)
    solicitud_id = db.Column(db.Integer, db.ForeignKey("solicitudes.id"), nullable=False)
    orden = db.Column(db.Integer, nullable=False)
    nombre = db.Column(db.String(150), nullable=False)
    direccion = db.Column(db.String(250))
    latitud = db.Column(db.Numeric(10, 7), nullable=False)
    longitud = db.Column(db.Numeric(10, 7), nullable=False)


class Servicio(db.Model):
    __tablename__ = "servicios"
    id = db.Column(db.Integer, primary_key=True)
    empresa_id = db.Column(db.Integer, db.ForeignKey("empresas.id"), nullable=False, index=True)
    solicitud_id = db.Column(db.Integer, db.ForeignKey("solicitudes.id"), nullable=False)
    vehiculo_id = db.Column(db.Integer, db.ForeignKey("vehiculos.id"), nullable=False)
    chofer_id = db.Column(db.Integer, db.ForeignKey("choferes.id"), nullable=False)
    estado = db.Column(db.String(30), default="Borrador", nullable=False)
    distancia_a_km = db.Column(db.Numeric(10, 2), default=0)
    distancia_b_km = db.Column(db.Numeric(10, 2), default=0)
    duracion_estimada_min = db.Column(db.Numeric(10, 1), nullable=False, default=0)
    costo_estimado = db.Column(db.Numeric(12, 2), default=0)
    ruta_geometry = db.Column(db.JSON)
    sugerencia_original = db.Column(db.JSON)
    distancia_real_km = db.Column(db.Numeric(10, 2))
    combustible_real_litros = db.Column(db.Numeric(10, 2))
    motivo = db.Column(db.Text)
    created_at = db.Column(db.DateTime(timezone=True), default=lambda: datetime.now(UTC))
    updated_at = db.Column(
        db.DateTime(timezone=True),
        default=lambda: datetime.now(UTC),
        onupdate=lambda: datetime.now(UTC),
    )


class HistorialEstadoServicio(db.Model):
    __tablename__ = "historial_estado_servicio"
    id = db.Column(db.Integer, primary_key=True)
    empresa_id = db.Column(db.Integer, nullable=False, index=True)
    servicio_id = db.Column(db.Integer, db.ForeignKey("servicios.id"), nullable=False)
    estado_anterior = db.Column(db.String(30))
    estado_nuevo = db.Column(db.String(30), nullable=False)
    motivo = db.Column(db.Text)
    usuario_id = db.Column(db.Integer)
    created_at = db.Column(db.DateTime(timezone=True), default=lambda: datetime.now(UTC))


class AlternativaSugerida(db.Model):
    __tablename__ = "alternativas_sugeridas"
    id = db.Column(db.Integer, primary_key=True)
    empresa_id = db.Column(db.Integer, nullable=False, index=True)
    solicitud_id = db.Column(db.Integer, db.ForeignKey("solicitudes.id"), nullable=False)
    vehiculo_id = db.Column(db.Integer, db.ForeignKey("vehiculos.id"), nullable=False)
    chofer_id = db.Column(db.Integer, db.ForeignKey("choferes.id"), nullable=False)
    costo_estimado = db.Column(db.Numeric(12, 2), nullable=False)
    ranking = db.Column(db.Integer, nullable=False)


class HistorialAsignacion(db.Model):
    __tablename__ = "historial_asignaciones"
    id = db.Column(db.Integer, primary_key=True)
    empresa_id = db.Column(db.Integer, nullable=False, index=True)
    servicio_id = db.Column(db.Integer, db.ForeignKey("servicios.id"), nullable=False)
    vehiculo_anterior_id = db.Column(db.Integer, db.ForeignKey("vehiculos.id"), nullable=False)
    chofer_anterior_id = db.Column(db.Integer, db.ForeignKey("choferes.id"), nullable=False)
    vehiculo_nuevo_id = db.Column(db.Integer, db.ForeignKey("vehiculos.id"), nullable=False)
    chofer_nuevo_id = db.Column(db.Integer, db.ForeignKey("choferes.id"), nullable=False)
    motivo_sustitucion = db.Column(db.Text, nullable=False)
    sugerencia_original = db.Column(db.JSON)
    usuario_id = db.Column(db.Integer, db.ForeignKey("usuarios.id"), nullable=False)
    created_at = db.Column(db.DateTime(timezone=True), default=lambda: datetime.now(UTC))
