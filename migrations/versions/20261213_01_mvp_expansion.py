"""Expand RutaFacil MVP entities without removing existing data."""

from alembic import op

revision = "20261213_01"
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    statements = [
        "ALTER TABLE empresas ADD COLUMN IF NOT EXISTS nombre_base_agencia VARCHAR(100)",
        "ALTER TABLE vehiculos ADD COLUMN IF NOT EXISTS marca VARCHAR(50)",
        "ALTER TABLE solicitudes ADD COLUMN IF NOT EXISTS cliente_nombre VARCHAR(150)",
        "ALTER TABLE solicitudes ADD COLUMN IF NOT EXISTS cliente_telefono VARCHAR(30)",
        "ALTER TABLE solicitudes ADD COLUMN IF NOT EXISTS hotel_direccion_texto VARCHAR(250)",
        "ALTER TABLE servicios ADD COLUMN IF NOT EXISTS sugerencia_original JSONB",
        "ALTER TABLE servicios ADD COLUMN IF NOT EXISTS distancia_real_km NUMERIC(10,2)",
        "ALTER TABLE servicios ADD COLUMN IF NOT EXISTS combustible_real_litros NUMERIC(10,2)",
        "ALTER TABLE comprobantes ADD COLUMN IF NOT EXISTS contenido BYTEA",
        "ALTER TABLE comprobantes ADD COLUMN IF NOT EXISTS content_type VARCHAR(100)",
        "ALTER TABLE comprobantes ADD COLUMN IF NOT EXISTS nombre_archivo VARCHAR(255)",
        "ALTER TABLE gastos_ruta ADD COLUMN IF NOT EXISTS fotografia_content_type VARCHAR(100)",
        "ALTER TABLE gastos_ruta ADD COLUMN IF NOT EXISTS fotografia_contenido BYTEA",
        """
        CREATE TABLE IF NOT EXISTS paradas_solicitud (
          id SERIAL PRIMARY KEY,
          empresa_id INTEGER NOT NULL REFERENCES empresas(id),
          solicitud_id INTEGER NOT NULL REFERENCES solicitudes(id) ON DELETE CASCADE,
          orden INTEGER NOT NULL,
          nombre VARCHAR(150) NOT NULL,
          direccion VARCHAR(250),
          latitud NUMERIC(10,7) NOT NULL,
          longitud NUMERIC(10,7) NOT NULL,
          CONSTRAINT uq_solicitud_parada_orden UNIQUE (empresa_id, solicitud_id, orden)
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS historial_asignaciones (
          id SERIAL PRIMARY KEY,
          empresa_id INTEGER NOT NULL REFERENCES empresas(id),
          servicio_id INTEGER NOT NULL REFERENCES servicios(id),
          vehiculo_anterior_id INTEGER NOT NULL REFERENCES vehiculos(id),
          chofer_anterior_id INTEGER NOT NULL REFERENCES choferes(id),
          vehiculo_nuevo_id INTEGER NOT NULL REFERENCES vehiculos(id),
          chofer_nuevo_id INTEGER NOT NULL REFERENCES choferes(id),
          motivo_sustitucion TEXT NOT NULL,
          sugerencia_original JSONB,
          usuario_id INTEGER NOT NULL REFERENCES usuarios(id),
          created_at TIMESTAMPTZ DEFAULT NOW()
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS gastos_adicionales (
          id SERIAL PRIMARY KEY,
          empresa_id INTEGER NOT NULL REFERENCES empresas(id),
          servicio_id INTEGER NOT NULL REFERENCES servicios(id),
          tipo VARCHAR(80) NOT NULL,
          descripcion VARCHAR(250) NOT NULL,
          monto NUMERIC(12,2) NOT NULL,
          subcontratado BOOLEAN NOT NULL DEFAULT FALSE,
          usuario_id INTEGER NOT NULL REFERENCES usuarios(id),
          created_at TIMESTAMPTZ DEFAULT NOW()
        )
        """,
        "CREATE INDEX IF NOT EXISTS ix_paradas_solicitud_empresa_id "
        "ON paradas_solicitud (empresa_id)",
        "CREATE INDEX IF NOT EXISTS ix_historial_asignaciones_empresa_id "
        "ON historial_asignaciones (empresa_id)",
        "CREATE INDEX IF NOT EXISTS ix_gastos_adicionales_empresa_id "
        "ON gastos_adicionales (empresa_id)",
        """
        DO $$
        DECLARE table_name TEXT;
        BEGIN
          FOREACH table_name IN ARRAY ARRAY[
            'paradas_solicitud', 'historial_asignaciones', 'gastos_adicionales'
          ] LOOP
            EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', table_name);
            EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', table_name);
            EXECUTE format('DROP POLICY IF EXISTS tenant_isolation ON %I', table_name);
            EXECUTE format(
              'CREATE POLICY tenant_isolation ON %I ' ||
              'USING (empresa_id = NULLIF(current_setting(%L, true), %L)::integer) ' ||
              'WITH CHECK (empresa_id = NULLIF(current_setting(%L, true), %L)::integer)',
              table_name, 'app.empresa_id', '', 'app.empresa_id', ''
            );
          END LOOP;
          IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'rutafacil_app') THEN
            EXECUTE 'GRANT SELECT, INSERT, UPDATE, DELETE ON paradas_solicitud, ' ||
              'historial_asignaciones, gastos_adicionales TO rutafacil_app';
            EXECUTE 'GRANT USAGE, SELECT ON SEQUENCE paradas_solicitud_id_seq, ' ||
              'historial_asignaciones_id_seq, gastos_adicionales_id_seq TO rutafacil_app';
          END IF;
        END $$;
        """,
        """
        CREATE OR REPLACE FUNCTION prevent_liquidated_service_update() RETURNS TRIGGER
        LANGUAGE plpgsql AS $$
        BEGIN
          IF OLD.estado = 'Liquidado' THEN
            RAISE EXCEPTION 'Un servicio liquidado es inmutable';
          END IF;
          RETURN NEW;
        END; $$
        """,
        """
        CREATE OR REPLACE FUNCTION prevent_liquidated_expense_change() RETURNS TRIGGER
        LANGUAGE plpgsql AS $$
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
              SELECT servicio_id INTO target_service_id
              FROM gastos_ruta WHERE id = OLD.gasto_id;
            ELSE
              SELECT servicio_id INTO target_service_id
              FROM gastos_ruta WHERE id = NEW.gasto_id;
            END IF;
          END IF;
          IF EXISTS (
            SELECT 1 FROM servicios
            WHERE id = target_service_id AND estado = 'Liquidado'
          ) THEN
            RAISE EXCEPTION 'No se pueden modificar gastos de un servicio liquidado';
          END IF;
          IF TG_OP = 'DELETE' THEN RETURN OLD; END IF;
          RETURN NEW;
        END; $$
        """,
        "DROP TRIGGER IF EXISTS trg_prevent_liquidated_service_update ON servicios",
        """
        CREATE TRIGGER trg_prevent_liquidated_service_update BEFORE UPDATE ON servicios
        FOR EACH ROW EXECUTE FUNCTION prevent_liquidated_service_update()
        """,
        "DROP TRIGGER IF EXISTS trg_gastos_ruta_liquidated ON gastos_ruta",
        """
        CREATE TRIGGER trg_gastos_ruta_liquidated BEFORE INSERT OR UPDATE OR DELETE ON gastos_ruta
        FOR EACH ROW EXECUTE FUNCTION prevent_liquidated_expense_change()
        """,
        "DROP TRIGGER IF EXISTS trg_gastos_adicionales_liquidated ON gastos_adicionales",
        """
        CREATE TRIGGER trg_gastos_adicionales_liquidated
        BEFORE INSERT OR UPDATE OR DELETE ON gastos_adicionales
        FOR EACH ROW EXECUTE FUNCTION prevent_liquidated_expense_change()
        """,
        "DROP TRIGGER IF EXISTS trg_comprobantes_liquidated ON comprobantes",
        """
        CREATE TRIGGER trg_comprobantes_liquidated BEFORE INSERT OR UPDATE OR DELETE ON comprobantes
        FOR EACH ROW EXECUTE FUNCTION prevent_liquidated_expense_change()
        """,
    ]
    for statement in statements:
        op.execute(statement)


def downgrade():
    # This migration is intentionally additive; preserving operational data takes priority.
    pass
