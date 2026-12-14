import os

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.exc import DBAPIError

DATABASE_URL = os.getenv("RLS_TEST_DATABASE_URL")


@pytest.mark.skipif(not DATABASE_URL, reason="Define RLS_TEST_DATABASE_URL para probar RLS real")
def test_postgres_rls_blocks_cross_tenant_vehicle_reads_and_writes():
    engine = create_engine(DATABASE_URL)
    try:
        with engine.connect() as connection:
            role = connection.execute(
                text(
                    "SELECT rolsuper OR rolbypassrls FROM pg_roles WHERE rolname = current_user"
                )
            ).scalar_one()
            if role:
                pytest.skip("La conexión de prueba no puede ser superusuario ni omitir RLS")
            connection.rollback()
            transaction = connection.begin()
            company_a = connection.execute(
                text("INSERT INTO empresas (nombre) VALUES ('RLS test A') RETURNING id")
            ).scalar_one()
            company_b = connection.execute(
                text("INSERT INTO empresas (nombre) VALUES ('RLS test B') RETURNING id")
            ).scalar_one()

            connection.execute(
                text("SELECT set_config('app.empresa_id', :tenant, true)"),
                {"tenant": str(company_b)},
            )
            vehicle_id = connection.execute(
                text(
                    """
                    INSERT INTO vehiculos
                      (empresa_id, placa, tipo, capacidad, rendimiento_km_l)
                    VALUES (:tenant, 'RLS-B-TEST', 'Minibus', 12, 8)
                    RETURNING id
                    """
                ),
                {"tenant": company_b},
            ).scalar_one()
            package_id = connection.execute(
                text(
                    """
                    INSERT INTO paquetes_turisticos
                      (empresa_id, nombre, destino_latitud, destino_longitud)
                    VALUES (:tenant, 'RLS test package', -16.6, -68.2)
                    RETURNING id
                    """
                ),
                {"tenant": company_b},
            ).scalar_one()
            request_id = connection.execute(
                text(
                    """
                    INSERT INTO solicitudes
                      (empresa_id, paquete_id, pasajeros, hotel_nombre,
                       hotel_latitud, hotel_longitud, salida, retorno)
                    VALUES (
                      :tenant, :package_id, 1, 'RLS test hotel',
                      -16.5, -68.1, '2030-01-01T08:00:00Z', '2030-01-01T10:00:00Z'
                    )
                    RETURNING id
                    """
                ),
                {"tenant": company_b, "package_id": package_id},
            ).scalar_one()
            connection.execute(
                text(
                    """
                    INSERT INTO paradas_solicitud
                      (empresa_id, solicitud_id, orden, nombre, latitud, longitud)
                    VALUES (:tenant, :request_id, 1, 'RLS B stop', -16.5, -68.1)
                    """
                ),
                {"tenant": company_b, "request_id": request_id},
            )
            user_id = connection.execute(
                text(
                    """
                    INSERT INTO usuarios (empresa_id, nombre, email, password_hash)
                    VALUES (:tenant, 'RLS B user', 'rls-b-test@example.test', 'unused')
                    RETURNING id
                    """
                ),
                {"tenant": company_b},
            ).scalar_one()
            driver_id = connection.execute(
                text(
                    """
                    INSERT INTO choferes
                      (empresa_id, nombre, licencia_categoria, licencia_vigencia)
                    VALUES (:tenant, 'RLS B driver', 'C', '2035-01-01')
                    RETURNING id
                    """
                ),
                {"tenant": company_b},
            ).scalar_one()
            service_id = connection.execute(
                text(
                    """
                    INSERT INTO servicios
                      (empresa_id, solicitud_id, vehiculo_id, chofer_id, estado)
                    VALUES (:tenant, :request_id, :vehicle_id, :driver_id, 'Liquidado')
                    RETURNING id
                    """
                ),
                {
                    "tenant": company_b,
                    "request_id": request_id,
                    "vehicle_id": vehicle_id,
                    "driver_id": driver_id,
                },
            ).scalar_one()
            with pytest.raises(DBAPIError):
                with connection.begin_nested():
                    connection.execute(
                        text("UPDATE servicios SET motivo = 'changed' WHERE id = :id"),
                        {"id": service_id},
                    )
            with pytest.raises(DBAPIError):
                with connection.begin_nested():
                    connection.execute(
                        text(
                            """
                            INSERT INTO gastos_adicionales
                              (empresa_id, servicio_id, tipo, descripcion, monto, usuario_id)
                            VALUES (:tenant, :service_id, 'Test', 'Closed expense', 1, :user_id)
                            """
                        ),
                        {
                            "tenant": company_b,
                            "service_id": service_id,
                            "user_id": user_id,
                        },
                    )
            connection.execute(
                text("SELECT set_config('app.empresa_id', :tenant, true)"),
                {"tenant": str(company_a)},
            )

            visible = connection.execute(
                text("SELECT count(*) FROM vehiculos WHERE empresa_id = :tenant"),
                {"tenant": company_b},
            ).scalar_one()
            assert visible == 0

            updated = connection.execute(
                text("UPDATE vehiculos SET tipo = 'intrusion' WHERE empresa_id = :tenant"),
                {"tenant": company_b},
            )
            assert updated.rowcount == 0
            visible_stops = connection.execute(
                text("SELECT count(*) FROM paradas_solicitud WHERE empresa_id = :tenant"),
                {"tenant": company_b},
            ).scalar_one()
            assert visible_stops == 0
            protected_tables = connection.execute(
                text(
                    """
                    SELECT relname, relrowsecurity, relforcerowsecurity
                    FROM pg_class
                    WHERE relname IN (
                      'paradas_solicitud', 'historial_asignaciones', 'gastos_adicionales'
                    )
                    """
                )
            ).all()
            assert len(protected_tables) == 3
            assert all(row.relrowsecurity and row.relforcerowsecurity for row in protected_tables)

            with pytest.raises(DBAPIError):
                connection.execute(
                    text(
                        """
                        INSERT INTO vehiculos
                          (empresa_id, placa, tipo, capacidad, rendimiento_km_l)
                        VALUES (:tenant, 'RLS-A-ATTACK', 'Minibus', 12, 8)
                        """
                    ),
                    {"tenant": company_b},
                )
            transaction.rollback()
    finally:
        engine.dispose()
