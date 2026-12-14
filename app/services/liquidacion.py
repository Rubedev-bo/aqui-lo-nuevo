from datetime import UTC, datetime
from decimal import Decimal

from app.extensions import db
from app.models.costos import GastoAdicional, GastoRuta, Liquidacion


def conciliar_liquidacion(servicio, empresa_id):
    if servicio.estado != "Liquidado":
        raise ValueError("El servicio debe estar en estado Liquidado")
    existing = Liquidacion.query.filter_by(servicio_id=servicio.id).first()
    if existing:
        if existing.cerrado:
            raise ValueError("La liquidación ya está cerrada e inmutable")
        return existing
    gastos = GastoRuta.query.filter_by(servicio_id=servicio.id).all()
    extras = GastoAdicional.query.filter_by(servicio_id=servicio.id).all()
    total = (
        (servicio.costo_estimado or Decimal("0"))
        + sum((g.monto for g in gastos), Decimal("0"))
        + sum((expense.monto for expense in extras), Decimal("0"))
    )
    liquidacion = Liquidacion(empresa_id=empresa_id, servicio_id=servicio.id, monto_total=total)
    db.session.add(liquidacion)
    db.session.flush()
    return liquidacion


def cerrar_liquidacion(liquidacion):
    if liquidacion.cerrado:
        return liquidacion
    liquidacion.cerrado = True
    liquidacion.cerrada_at = datetime.now(UTC)
    db.session.add(liquidacion)
    return liquidacion
