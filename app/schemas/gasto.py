from marshmallow import fields, validate

from app.extensions import ma


class GastoSchema(ma.Schema):
    tipo = fields.String(required=True, validate=validate.Length(min=1, max=50))
    monto = fields.Decimal(required=True, as_string=True, validate=validate.Range(min=0))
    fotografia_url = fields.String(load_default=None)
    fotografia_base64 = fields.String(load_default=None, allow_none=True)
    fotografia_content_type = fields.String(load_default=None, allow_none=True)
    idempotency_key = fields.String(required=True, validate=validate.Length(min=1, max=100))


class SyncSchema(ma.Schema):
    idempotency_key = fields.String(required=True)
    tipo = fields.String(required=True)
    payload = fields.Dict(required=True)
