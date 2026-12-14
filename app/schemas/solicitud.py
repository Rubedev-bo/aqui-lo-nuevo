from marshmallow import fields, pre_load, validate

from app.extensions import ma


class SolicitudSchema(ma.Schema):
    paquete_id = fields.Integer(required=True)
    pasajeros = fields.Integer(required=True, validate=validate.Range(min=1))
    personas_derecho_viatico = fields.Integer(load_default=0, validate=validate.Range(min=0))
    cliente_nombre = fields.String(
        required=True, validate=validate.Length(min=1, max=150)
    )
    cliente_telefono = fields.String(
        required=True, validate=validate.Length(min=1, max=30)
    )
    hotel_nombre = fields.String(required=True)
    hotel_direccion_texto = fields.String(
        required=True, validate=validate.Length(min=1, max=250)
    )
    hotel_latitud = fields.Float(required=True, validate=validate.Range(min=-90, max=90))
    hotel_longitud = fields.Float(required=True, validate=validate.Range(min=-180, max=180))
    salida = fields.DateTime(required=True)
    retorno = fields.DateTime(required=True)
    paradas = fields.List(
        fields.Nested(
            {
                "nombre": fields.String(
                    required=True, validate=validate.Length(min=1, max=150)
                ),
                "direccion": fields.String(
                    load_default=None, allow_none=True, validate=validate.Length(max=250)
                ),
                "latitud": fields.Float(required=True, validate=validate.Range(min=-90, max=90)),
                "longitud": fields.Float(required=True, validate=validate.Range(min=-180, max=180)),
            }
        ),
        load_default=list,
        validate=validate.Length(max=24),
    )
    confirmar_limite = fields.Boolean(load_default=False)

    @pre_load
    def accept_current_api_names(self, data, **kwargs):
        if not isinstance(data, dict):
            return data
        normalized = dict(data)
        aliases = {
            "hotel_hospedaje_nombre": "hotel_nombre",
            "fecha_hora_salida": "salida",
            "fecha_hora_retorno": "retorno",
            "cantidad_pasajeros": "pasajeros",
        }
        for incoming, model_name in aliases.items():
            if incoming in normalized:
                normalized.setdefault(model_name, normalized.pop(incoming))
        return normalized
