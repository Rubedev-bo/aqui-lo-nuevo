CREATE TABLE IF NOT EXISTS empresas (
  id SERIAL PRIMARY KEY, nombre VARCHAR(150) NOT NULL, nit VARCHAR(30) UNIQUE,
  nombre_base_agencia VARCHAR(100), direccion_base_agencia VARCHAR(250),
  base_latitud NUMERIC(10,7), base_longitud NUMERIC(10,7),
  activo BOOLEAN NOT NULL DEFAULT TRUE, created_at TIMESTAMPTZ DEFAULT NOW(), updated_at TIMESTAMPTZ DEFAULT NOW()
);
ALTER TABLE empresas ADD COLUMN IF NOT EXISTS nombre_base_agencia VARCHAR(100);

CREATE TABLE IF NOT EXISTS roles (id SERIAL PRIMARY KEY, nombre VARCHAR(50) UNIQUE NOT NULL);
CREATE TABLE IF NOT EXISTS usuarios (
  id SERIAL PRIMARY KEY, empresa_id INTEGER NOT NULL REFERENCES empresas(id), nombre VARCHAR(150) NOT NULL,
  email VARCHAR(150) NOT NULL, password_hash VARCHAR(255) NOT NULL, activo BOOLEAN NOT NULL DEFAULT TRUE,
  created_at TIMESTAMPTZ DEFAULT NOW()
);
ALTER TABLE usuarios DROP CONSTRAINT IF EXISTS usuarios_email_key;
CREATE UNIQUE INDEX IF NOT EXISTS uq_usuarios_empresa_email ON usuarios (empresa_id, email);
CREATE TABLE IF NOT EXISTS usuario_roles (
  usuario_id INTEGER NOT NULL REFERENCES usuarios(id), rol_id INTEGER NOT NULL REFERENCES roles(id),
  PRIMARY KEY (usuario_id, rol_id)
);
CREATE TABLE IF NOT EXISTS auditoria (
  id SERIAL PRIMARY KEY, empresa_id INTEGER NOT NULL, usuario_id INTEGER, accion VARCHAR(100) NOT NULL,
  entidad VARCHAR(100) NOT NULL, entidad_id INTEGER, motivo TEXT, datos JSONB, created_at TIMESTAMPTZ DEFAULT NOW()
);
CREATE TABLE IF NOT EXISTS tokens_revocados (
  id SERIAL PRIMARY KEY, empresa_id INTEGER NOT NULL REFERENCES empresas(id),
  jti VARCHAR(36) UNIQUE NOT NULL, usuario_id INTEGER NOT NULL REFERENCES usuarios(id),
  vence_at TIMESTAMPTZ NOT NULL, created_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS vehiculos (
  id SERIAL PRIMARY KEY, empresa_id INTEGER NOT NULL REFERENCES empresas(id), placa VARCHAR(20) NOT NULL,
  marca VARCHAR(50), tipo VARCHAR(50) NOT NULL, capacidad INTEGER NOT NULL, rendimiento_km_l NUMERIC(8,2) NOT NULL,
  combustible VARCHAR(20) NOT NULL DEFAULT 'Gasolina',
  operativo BOOLEAN NOT NULL DEFAULT TRUE, base_latitud NUMERIC(10,7), base_longitud NUMERIC(10,7),
  created_at TIMESTAMPTZ DEFAULT NOW()
);
ALTER TABLE vehiculos ADD COLUMN IF NOT EXISTS marca VARCHAR(50);
ALTER TABLE vehiculos ADD COLUMN IF NOT EXISTS combustible VARCHAR(20) NOT NULL DEFAULT 'Gasolina';
CREATE UNIQUE INDEX IF NOT EXISTS uq_vehiculos_empresa_placa ON vehiculos (empresa_id, placa);
CREATE TABLE IF NOT EXISTS choferes (
  id SERIAL PRIMARY KEY, empresa_id INTEGER NOT NULL REFERENCES empresas(id),
  usuario_id INTEGER REFERENCES usuarios(id), nombre VARCHAR(150) NOT NULL,
  licencia_categoria VARCHAR(20) NOT NULL, licencia_vigencia DATE NOT NULL,
  activo BOOLEAN NOT NULL DEFAULT TRUE, carga_reciente INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS documentacion_vehiculos (
  id SERIAL PRIMARY KEY, empresa_id INTEGER NOT NULL, vehiculo_id INTEGER NOT NULL REFERENCES vehiculos(id),
  tipo VARCHAR(50) NOT NULL, vence DATE NOT NULL
);
CREATE TABLE IF NOT EXISTS documentacion_choferes (
  id SERIAL PRIMARY KEY, empresa_id INTEGER NOT NULL, chofer_id INTEGER NOT NULL REFERENCES choferes(id),
  tipo VARCHAR(50) NOT NULL, vence DATE NOT NULL
);

CREATE TABLE IF NOT EXISTS paquetes_turisticos (
  id SERIAL PRIMARY KEY, empresa_id INTEGER NOT NULL REFERENCES empresas(id), nombre VARCHAR(150) NOT NULL,
  destino_latitud NUMERIC(10,7) NOT NULL, destino_longitud NUMERIC(10,7) NOT NULL,
  distancia_estimada_km NUMERIC(10,2) NOT NULL DEFAULT 0, viatico_diario NUMERIC(10,2) NOT NULL DEFAULT 0,
  dias INTEGER NOT NULL DEFAULT 1, activo BOOLEAN NOT NULL DEFAULT TRUE
);
CREATE TABLE IF NOT EXISTS solicitudes (
  id SERIAL PRIMARY KEY, empresa_id INTEGER NOT NULL REFERENCES empresas(id),
  paquete_id INTEGER NOT NULL REFERENCES paquetes_turisticos(id),
  cliente_nombre VARCHAR(150), cliente_telefono VARCHAR(30), pasajeros INTEGER NOT NULL,
  personas_derecho_viatico INTEGER NOT NULL DEFAULT 0, hotel_nombre VARCHAR(150) NOT NULL,
  hotel_direccion_texto VARCHAR(250),
  hotel_latitud NUMERIC(10,7) NOT NULL, hotel_longitud NUMERIC(10,7) NOT NULL,
  salida TIMESTAMPTZ NOT NULL, retorno TIMESTAMPTZ NOT NULL, estado VARCHAR(30) NOT NULL DEFAULT 'Nueva',
  created_at TIMESTAMPTZ DEFAULT NOW()
);
ALTER TABLE solicitudes ADD COLUMN IF NOT EXISTS cliente_nombre VARCHAR(150);
ALTER TABLE solicitudes ADD COLUMN IF NOT EXISTS cliente_telefono VARCHAR(30);
ALTER TABLE solicitudes ADD COLUMN IF NOT EXISTS hotel_direccion_texto VARCHAR(250);
CREATE TABLE IF NOT EXISTS paradas_solicitud (
  id SERIAL PRIMARY KEY, empresa_id INTEGER NOT NULL REFERENCES empresas(id),
  solicitud_id INTEGER NOT NULL REFERENCES solicitudes(id) ON DELETE CASCADE,
  orden INTEGER NOT NULL, nombre VARCHAR(150) NOT NULL, direccion VARCHAR(250),
  latitud NUMERIC(10,7) NOT NULL, longitud NUMERIC(10,7) NOT NULL,
  CONSTRAINT uq_solicitud_parada_orden UNIQUE (empresa_id, solicitud_id, orden)
);
CREATE INDEX IF NOT EXISTS ix_paradas_solicitud_empresa_id ON paradas_solicitud (empresa_id);
CREATE TABLE IF NOT EXISTS servicios (
  id SERIAL PRIMARY KEY, empresa_id INTEGER NOT NULL REFERENCES empresas(id),
  solicitud_id INTEGER NOT NULL REFERENCES solicitudes(id), vehiculo_id INTEGER NOT NULL REFERENCES vehiculos(id),
  chofer_id INTEGER NOT NULL REFERENCES choferes(id), estado VARCHAR(30) NOT NULL DEFAULT 'Borrador',
  distancia_a_km NUMERIC(10,2) DEFAULT 0, distancia_b_km NUMERIC(10,2) DEFAULT 0,
  duracion_estimada_min NUMERIC(10,1) NOT NULL DEFAULT 0,
  costo_estimado NUMERIC(12,2) DEFAULT 0, ruta_geometry JSONB, sugerencia_original JSONB,
  distancia_real_km NUMERIC(10,2), combustible_real_litros NUMERIC(10,2), motivo TEXT,
  created_at TIMESTAMPTZ DEFAULT NOW(), updated_at TIMESTAMPTZ DEFAULT NOW()
);
ALTER TABLE servicios ADD COLUMN IF NOT EXISTS duracion_estimada_min NUMERIC(10,1) NOT NULL DEFAULT 0;
ALTER TABLE servicios ADD COLUMN IF NOT EXISTS sugerencia_original JSONB;
ALTER TABLE servicios ADD COLUMN IF NOT EXISTS distancia_real_km NUMERIC(10,2);
ALTER TABLE servicios ADD COLUMN IF NOT EXISTS combustible_real_litros NUMERIC(10,2);
CREATE TABLE IF NOT EXISTS historial_estado_servicio (
  id SERIAL PRIMARY KEY, empresa_id INTEGER NOT NULL, servicio_id INTEGER NOT NULL REFERENCES servicios(id),
  estado_anterior VARCHAR(30), estado_nuevo VARCHAR(30) NOT NULL, motivo TEXT, usuario_id INTEGER,
  created_at TIMESTAMPTZ DEFAULT NOW()
);
CREATE TABLE IF NOT EXISTS alternativas_sugeridas (
  id SERIAL PRIMARY KEY, empresa_id INTEGER NOT NULL, solicitud_id INTEGER NOT NULL REFERENCES solicitudes(id),
  vehiculo_id INTEGER NOT NULL REFERENCES vehiculos(id), chofer_id INTEGER NOT NULL REFERENCES choferes(id),
  costo_estimado NUMERIC(12,2) NOT NULL, ranking INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS historial_asignaciones (
  id SERIAL PRIMARY KEY, empresa_id INTEGER NOT NULL REFERENCES empresas(id),
  servicio_id INTEGER NOT NULL REFERENCES servicios(id),
  vehiculo_anterior_id INTEGER NOT NULL REFERENCES vehiculos(id),
  chofer_anterior_id INTEGER NOT NULL REFERENCES choferes(id),
  vehiculo_nuevo_id INTEGER NOT NULL REFERENCES vehiculos(id),
  chofer_nuevo_id INTEGER NOT NULL REFERENCES choferes(id),
  motivo_sustitucion TEXT NOT NULL, sugerencia_original JSONB,
  usuario_id INTEGER NOT NULL REFERENCES usuarios(id), created_at TIMESTAMPTZ DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS ix_historial_asignaciones_empresa_id ON historial_asignaciones (empresa_id);
CREATE TABLE IF NOT EXISTS parametros_sistema (
  id SERIAL PRIMARY KEY, empresa_id INTEGER NOT NULL, clave VARCHAR(100) NOT NULL, valor NUMERIC(12,4) NOT NULL,
  UNIQUE (empresa_id, clave)
);
CREATE TABLE IF NOT EXISTS precios_combustible (
  id SERIAL PRIMARY KEY, empresa_id INTEGER NOT NULL, combustible VARCHAR(20) NOT NULL DEFAULT 'Gasolina',
  precio NUMERIC(10,2) NOT NULL, vigente_desde DATE NOT NULL
);
ALTER TABLE precios_combustible ADD COLUMN IF NOT EXISTS combustible VARCHAR(20) NOT NULL DEFAULT 'Gasolina';
CREATE TABLE IF NOT EXISTS gastos_ruta (
  id SERIAL PRIMARY KEY, empresa_id INTEGER NOT NULL, servicio_id INTEGER NOT NULL REFERENCES servicios(id),
  tipo VARCHAR(50) NOT NULL, monto NUMERIC(12,2) NOT NULL, fotografia_url VARCHAR(500),
  sincronizado BOOLEAN NOT NULL DEFAULT FALSE, idempotency_key VARCHAR(100) UNIQUE,
  fotografia_content_type VARCHAR(100), fotografia_contenido BYTEA,
  created_at TIMESTAMPTZ DEFAULT NOW()
);
ALTER TABLE gastos_ruta ADD COLUMN IF NOT EXISTS fotografia_content_type VARCHAR(100);
ALTER TABLE gastos_ruta ADD COLUMN IF NOT EXISTS fotografia_contenido BYTEA;
CREATE TABLE IF NOT EXISTS gastos_adicionales (
  id SERIAL PRIMARY KEY, empresa_id INTEGER NOT NULL REFERENCES empresas(id),
  servicio_id INTEGER NOT NULL REFERENCES servicios(id), tipo VARCHAR(80) NOT NULL,
  descripcion VARCHAR(250) NOT NULL, monto NUMERIC(12,2) NOT NULL,
  subcontratado BOOLEAN NOT NULL DEFAULT FALSE,
  usuario_id INTEGER NOT NULL REFERENCES usuarios(id), created_at TIMESTAMPTZ DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS ix_gastos_adicionales_empresa_id ON gastos_adicionales (empresa_id);
CREATE TABLE IF NOT EXISTS comprobantes (
  id SERIAL PRIMARY KEY, empresa_id INTEGER NOT NULL, gasto_id INTEGER NOT NULL REFERENCES gastos_ruta(id),
  archivo_url VARCHAR(500) NOT NULL, contenido BYTEA, content_type VARCHAR(100),
  nombre_archivo VARCHAR(255)
);
ALTER TABLE comprobantes ADD COLUMN IF NOT EXISTS contenido BYTEA;
ALTER TABLE comprobantes ADD COLUMN IF NOT EXISTS content_type VARCHAR(100);
ALTER TABLE comprobantes ADD COLUMN IF NOT EXISTS nombre_archivo VARCHAR(255);
CREATE TABLE IF NOT EXISTS liquidaciones (
  id SERIAL PRIMARY KEY, empresa_id INTEGER NOT NULL, servicio_id INTEGER NOT NULL UNIQUE REFERENCES servicios(id),
  monto_total NUMERIC(12,2) NOT NULL, cerrado BOOLEAN NOT NULL DEFAULT FALSE,
  cerrada_at TIMESTAMPTZ, created_at TIMESTAMPTZ DEFAULT NOW()
);
CREATE TABLE IF NOT EXISTS ajustes_liquidacion (
  id SERIAL PRIMARY KEY, empresa_id INTEGER NOT NULL, liquidacion_id INTEGER NOT NULL REFERENCES liquidaciones(id),
  monto NUMERIC(12,2) NOT NULL, motivo TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS eventos_sync (
  id SERIAL PRIMARY KEY, empresa_id INTEGER NOT NULL, idempotency_key VARCHAR(100) UNIQUE NOT NULL,
  tipo VARCHAR(50) NOT NULL, payload JSONB NOT NULL, procesado BOOLEAN NOT NULL DEFAULT FALSE,
  created_at TIMESTAMPTZ DEFAULT NOW()
);

DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'rutafacil_app') THEN
    EXECUTE 'CREATE ROLE rutafacil_app LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOBYPASSRLS';
  ELSE
    EXECUTE 'ALTER ROLE rutafacil_app WITH LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOBYPASSRLS';
  END IF;
END $$;

GRANT CONNECT ON DATABASE rutafacil TO rutafacil_app;
GRANT USAGE ON SCHEMA public TO rutafacil_app;
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO rutafacil_app;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO rutafacil_app;
ALTER DEFAULT PRIVILEGES FOR ROLE rutafacil IN SCHEMA public
  GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO rutafacil_app;
ALTER DEFAULT PRIVILEGES FOR ROLE rutafacil IN SCHEMA public
  GRANT USAGE, SELECT ON SEQUENCES TO rutafacil_app;

CREATE OR REPLACE FUNCTION set_updated_at() RETURNS TRIGGER LANGUAGE plpgsql AS $$
BEGIN NEW.updated_at = NOW(); RETURN NEW; END; $$;
DROP TRIGGER IF EXISTS trg_empresas_updated ON empresas;
CREATE TRIGGER trg_empresas_updated BEFORE UPDATE ON empresas FOR EACH ROW EXECUTE FUNCTION set_updated_at();
DROP TRIGGER IF EXISTS trg_servicios_updated ON servicios;
CREATE TRIGGER trg_servicios_updated BEFORE UPDATE ON servicios FOR EACH ROW EXECUTE FUNCTION set_updated_at();
CREATE OR REPLACE FUNCTION prevent_liquidated_service_update() RETURNS TRIGGER LANGUAGE plpgsql AS $$
BEGIN
  IF OLD.estado = 'Liquidado' THEN
    RAISE EXCEPTION 'Un servicio liquidado es inmutable';
  END IF;
  RETURN NEW;
END; $$;
DROP TRIGGER IF EXISTS trg_prevent_liquidated_service_update ON servicios;
CREATE TRIGGER trg_prevent_liquidated_service_update BEFORE UPDATE ON servicios
FOR EACH ROW EXECUTE FUNCTION prevent_liquidated_service_update();

CREATE OR REPLACE FUNCTION prevent_liquidated_expense_change() RETURNS TRIGGER LANGUAGE plpgsql AS $$
DECLARE target_service_id INTEGER;
BEGIN
  IF TG_TABLE_NAME = 'gastos_ruta' OR TG_TABLE_NAME = 'gastos_adicionales' THEN
    IF TG_OP = 'DELETE' THEN
      target_service_id := OLD.servicio_id;
    ELSE
      target_service_id := NEW.servicio_id;
    END IF;
  ELSE
    IF TG_OP = 'DELETE' THEN
      SELECT servicio_id INTO target_service_id FROM gastos_ruta WHERE id = OLD.gasto_id;
    ELSE
      SELECT servicio_id INTO target_service_id FROM gastos_ruta WHERE id = NEW.gasto_id;
    END IF;
  END IF;
  IF EXISTS (SELECT 1 FROM servicios WHERE id = target_service_id AND estado = 'Liquidado') THEN
    RAISE EXCEPTION 'No se pueden modificar gastos de un servicio liquidado';
  END IF;
  IF TG_OP = 'DELETE' THEN RETURN OLD; END IF;
  RETURN NEW;
END; $$;
DROP TRIGGER IF EXISTS trg_gastos_ruta_liquidated ON gastos_ruta;
CREATE TRIGGER trg_gastos_ruta_liquidated BEFORE INSERT OR UPDATE OR DELETE ON gastos_ruta
FOR EACH ROW EXECUTE FUNCTION prevent_liquidated_expense_change();
DROP TRIGGER IF EXISTS trg_gastos_adicionales_liquidated ON gastos_adicionales;
CREATE TRIGGER trg_gastos_adicionales_liquidated BEFORE INSERT OR UPDATE OR DELETE ON gastos_adicionales
FOR EACH ROW EXECUTE FUNCTION prevent_liquidated_expense_change();
DROP TRIGGER IF EXISTS trg_comprobantes_liquidated ON comprobantes;
CREATE TRIGGER trg_comprobantes_liquidated BEFORE INSERT OR UPDATE OR DELETE ON comprobantes
FOR EACH ROW EXECUTE FUNCTION prevent_liquidated_expense_change();

ALTER TABLE usuarios ENABLE ROW LEVEL SECURITY;
ALTER TABLE usuario_roles ENABLE ROW LEVEL SECURITY;
ALTER TABLE vehiculos ENABLE ROW LEVEL SECURITY;
ALTER TABLE choferes ENABLE ROW LEVEL SECURITY;
ALTER TABLE documentacion_vehiculos ENABLE ROW LEVEL SECURITY;
ALTER TABLE documentacion_choferes ENABLE ROW LEVEL SECURITY;
ALTER TABLE paquetes_turisticos ENABLE ROW LEVEL SECURITY;
ALTER TABLE solicitudes ENABLE ROW LEVEL SECURITY;
ALTER TABLE servicios ENABLE ROW LEVEL SECURITY;
ALTER TABLE historial_estado_servicio ENABLE ROW LEVEL SECURITY;
ALTER TABLE alternativas_sugeridas ENABLE ROW LEVEL SECURITY;
ALTER TABLE paradas_solicitud ENABLE ROW LEVEL SECURITY;
ALTER TABLE historial_asignaciones ENABLE ROW LEVEL SECURITY;
ALTER TABLE parametros_sistema ENABLE ROW LEVEL SECURITY;
ALTER TABLE precios_combustible ENABLE ROW LEVEL SECURITY;
ALTER TABLE gastos_ruta ENABLE ROW LEVEL SECURITY;
ALTER TABLE comprobantes ENABLE ROW LEVEL SECURITY;
ALTER TABLE liquidaciones ENABLE ROW LEVEL SECURITY;
ALTER TABLE ajustes_liquidacion ENABLE ROW LEVEL SECURITY;
ALTER TABLE gastos_adicionales ENABLE ROW LEVEL SECURITY;
ALTER TABLE auditoria ENABLE ROW LEVEL SECURITY;
ALTER TABLE eventos_sync ENABLE ROW LEVEL SECURITY;
ALTER TABLE tokens_revocados ENABLE ROW LEVEL SECURITY;

ALTER TABLE usuarios FORCE ROW LEVEL SECURITY;
ALTER TABLE usuario_roles FORCE ROW LEVEL SECURITY;
ALTER TABLE vehiculos FORCE ROW LEVEL SECURITY;
ALTER TABLE choferes FORCE ROW LEVEL SECURITY;
ALTER TABLE documentacion_vehiculos FORCE ROW LEVEL SECURITY;
ALTER TABLE documentacion_choferes FORCE ROW LEVEL SECURITY;
ALTER TABLE paquetes_turisticos FORCE ROW LEVEL SECURITY;
ALTER TABLE solicitudes FORCE ROW LEVEL SECURITY;
ALTER TABLE servicios FORCE ROW LEVEL SECURITY;
ALTER TABLE historial_estado_servicio FORCE ROW LEVEL SECURITY;
ALTER TABLE alternativas_sugeridas FORCE ROW LEVEL SECURITY;
ALTER TABLE paradas_solicitud FORCE ROW LEVEL SECURITY;
ALTER TABLE historial_asignaciones FORCE ROW LEVEL SECURITY;
ALTER TABLE parametros_sistema FORCE ROW LEVEL SECURITY;
ALTER TABLE precios_combustible FORCE ROW LEVEL SECURITY;
ALTER TABLE gastos_ruta FORCE ROW LEVEL SECURITY;
ALTER TABLE comprobantes FORCE ROW LEVEL SECURITY;
ALTER TABLE liquidaciones FORCE ROW LEVEL SECURITY;
ALTER TABLE ajustes_liquidacion FORCE ROW LEVEL SECURITY;
ALTER TABLE gastos_adicionales FORCE ROW LEVEL SECURITY;
ALTER TABLE auditoria FORCE ROW LEVEL SECURITY;
ALTER TABLE eventos_sync FORCE ROW LEVEL SECURITY;
ALTER TABLE tokens_revocados FORCE ROW LEVEL SECURITY;

INSERT INTO roles (nombre) VALUES ('Administrador'), ('Operador'), ('Chofer')
ON CONFLICT (nombre) DO NOTHING;

DO $$
DECLARE t TEXT;
BEGIN
  FOREACH t IN ARRAY ARRAY[
    'usuarios','vehiculos','choferes','documentacion_vehiculos','documentacion_choferes',
    'paquetes_turisticos','solicitudes','servicios','historial_estado_servicio',
    'paradas_solicitud','alternativas_sugeridas','historial_asignaciones',
    'parametros_sistema','precios_combustible','gastos_ruta','gastos_adicionales',
    'comprobantes','liquidaciones','ajustes_liquidacion','auditoria','eventos_sync','tokens_revocados'
  ] LOOP
    EXECUTE format('DROP POLICY IF EXISTS tenant_isolation ON %I', t);
    EXECUTE format(
      'CREATE POLICY tenant_isolation ON %I USING (empresa_id = NULLIF(current_setting(''app.empresa_id'', true), '''')::integer) ' ||
      'WITH CHECK (empresa_id = NULLIF(current_setting(''app.empresa_id'', true), '''')::integer)',
      t
    );
  END LOOP;
  DROP POLICY IF EXISTS tenant_isolation ON usuario_roles;
  CREATE POLICY tenant_isolation ON usuario_roles
    USING (EXISTS (
      SELECT 1 FROM usuarios u
      WHERE u.id = usuario_roles.usuario_id
        AND u.empresa_id = NULLIF(current_setting('app.empresa_id', true), '')::integer
    ))
    WITH CHECK (EXISTS (
      SELECT 1 FROM usuarios u
      WHERE u.id = usuario_roles.usuario_id
        AND u.empresa_id = NULLIF(current_setting('app.empresa_id', true), '')::integer
    ));
END $$;
