-- Demo data for RutaFacil. Safe to run repeatedly; does not delete existing data.
-- Demo login for all three users: Demo123!
BEGIN;

DO $seed$
DECLARE
  v_empresa_id INTEGER;
  v_admin_id INTEGER;
  v_operador_id INTEGER;
  v_chofer_user_id INTEGER;
  v_rol_admin_id INTEGER;
  v_rol_operador_id INTEGER;
  v_rol_chofer_id INTEGER;
  v_vehiculo_a_id INTEGER;
  v_vehiculo_b_id INTEGER;
  v_chofer_a_id INTEGER;
  v_chofer_b_id INTEGER;
  v_paquete_a_id INTEGER;
  v_paquete_b_id INTEGER;
  v_solicitud_a_id INTEGER;
  v_solicitud_b_id INTEGER;
  v_solicitud_c_id INTEGER;
  v_servicio_a_id INTEGER;
  v_servicio_b_id INTEGER;
  v_servicio_c_id INTEGER;
  v_gasto_a_id INTEGER;
  v_gasto_photo_a_id INTEGER;
  v_liquidacion_b_id INTEGER;
  v_existing_estado BOOLEAN;
  v_demo_password_hash TEXT :=
    'scrypt:32768:8:1$G2HOCzXy5PQkfVxu$a30991cc368e7ffe583422261008f47b51ad4bcd53f4853f4e0ce01b43bf6f88623f9d88439b18cec24fb86dd5c6f11a5c164b4d3a79b7355ea4f7c6eee38c40';
BEGIN
  INSERT INTO roles (nombre)
  VALUES ('Administrador'), ('Operador'), ('Chofer')
  ON CONFLICT (nombre) DO NOTHING;

  INSERT INTO empresas (
    nombre, nit, nombre_base_agencia, direccion_base_agencia,
    base_latitud, base_longitud, activo
  )
  VALUES (
    'RutaFácil Demo', 'DEMO-RF-2026-001', 'Agencia Centro',
    'Av. Mariscal Santa Cruz, La Paz', -16.5000, -68.1330, TRUE
  )
  ON CONFLICT (nit) DO UPDATE SET
    nombre = EXCLUDED.nombre,
    nombre_base_agencia = EXCLUDED.nombre_base_agencia,
    direccion_base_agencia = EXCLUDED.direccion_base_agencia,
    base_latitud = EXCLUDED.base_latitud,
    base_longitud = EXCLUDED.base_longitud,
    activo = TRUE
  RETURNING id INTO v_empresa_id;

  PERFORM set_config('app.empresa_id', v_empresa_id::TEXT, TRUE);

  SELECT id INTO v_rol_admin_id FROM roles WHERE nombre = 'Administrador';
  SELECT id INTO v_rol_operador_id FROM roles WHERE nombre = 'Operador';
  SELECT id INTO v_rol_chofer_id FROM roles WHERE nombre = 'Chofer';

  INSERT INTO usuarios (empresa_id, nombre, email, password_hash, activo)
  VALUES (v_empresa_id, 'Administrador Demo', 'admin.demo@rutafacil.test', v_demo_password_hash, TRUE)
  ON CONFLICT (empresa_id, email) DO UPDATE SET
    nombre = EXCLUDED.nombre, password_hash = EXCLUDED.password_hash, activo = TRUE
  RETURNING id INTO v_admin_id;

  INSERT INTO usuarios (empresa_id, nombre, email, password_hash, activo)
  VALUES (v_empresa_id, 'Operador Demo', 'operador.demo@rutafacil.test', v_demo_password_hash, TRUE)
  ON CONFLICT (empresa_id, email) DO UPDATE SET
    nombre = EXCLUDED.nombre, password_hash = EXCLUDED.password_hash, activo = TRUE
  RETURNING id INTO v_operador_id;

  INSERT INTO usuarios (empresa_id, nombre, email, password_hash, activo)
  VALUES (v_empresa_id, 'Chofer Demo', 'chofer.demo@rutafacil.test', v_demo_password_hash, TRUE)
  ON CONFLICT (empresa_id, email) DO UPDATE SET
    nombre = EXCLUDED.nombre, password_hash = EXCLUDED.password_hash, activo = TRUE
  RETURNING id INTO v_chofer_user_id;

  INSERT INTO usuario_roles (usuario_id, rol_id)
  VALUES
    (v_admin_id, v_rol_admin_id),
    (v_operador_id, v_rol_operador_id),
    (v_chofer_user_id, v_rol_chofer_id)
  ON CONFLICT DO NOTHING;

  INSERT INTO vehiculos (
    empresa_id, placa, marca, tipo, capacidad, rendimiento_km_l,
    combustible, operativo, base_latitud, base_longitud
  )
  VALUES (
    v_empresa_id, 'DEMO-001', 'Toyota', 'Van', 7, 9.50,
    'Gasolina', TRUE, -16.5000, -68.1330
  )
  ON CONFLICT (empresa_id, placa) DO UPDATE SET
    marca = EXCLUDED.marca, tipo = EXCLUDED.tipo, capacidad = EXCLUDED.capacidad,
    rendimiento_km_l = EXCLUDED.rendimiento_km_l, combustible = EXCLUDED.combustible,
    operativo = TRUE
  RETURNING id INTO v_vehiculo_a_id;

  INSERT INTO vehiculos (
    empresa_id, placa, marca, tipo, capacidad, rendimiento_km_l,
    combustible, operativo, base_latitud, base_longitud
  )
  VALUES (
    v_empresa_id, 'DEMO-002', 'Hyundai', 'Minibús', 15, 7.20,
    'Diesel', TRUE, -16.5000, -68.1330
  )
  ON CONFLICT (empresa_id, placa) DO UPDATE SET
    marca = EXCLUDED.marca, tipo = EXCLUDED.tipo, capacidad = EXCLUDED.capacidad,
    rendimiento_km_l = EXCLUDED.rendimiento_km_l, combustible = EXCLUDED.combustible,
    operativo = TRUE
  RETURNING id INTO v_vehiculo_b_id;

  SELECT id INTO v_chofer_a_id
  FROM choferes
  WHERE empresa_id = v_empresa_id AND usuario_id = v_chofer_user_id
  ORDER BY id LIMIT 1;
  IF v_chofer_a_id IS NULL THEN
    INSERT INTO choferes (
      empresa_id, usuario_id, nombre, licencia_categoria, licencia_vigencia, activo, carga_reciente
    )
    VALUES (
      v_empresa_id, v_chofer_user_id, 'Chofer Demo', 'A', CURRENT_DATE + 365, TRUE, 2
    )
    RETURNING id INTO v_chofer_a_id;
  END IF;

  SELECT id INTO v_chofer_b_id
  FROM choferes
  WHERE empresa_id = v_empresa_id AND nombre = 'Chofer Alterno Demo'
  ORDER BY id LIMIT 1;
  IF v_chofer_b_id IS NULL THEN
    INSERT INTO choferes (
      empresa_id, nombre, licencia_categoria, licencia_vigencia, activo, carga_reciente
    )
    VALUES (
      v_empresa_id, 'Chofer Alterno Demo', 'B', CURRENT_DATE + 180, TRUE, 1
    )
    RETURNING id INTO v_chofer_b_id;
  END IF;

  IF NOT EXISTS (
    SELECT 1 FROM documentacion_vehiculos
    WHERE empresa_id = v_empresa_id AND vehiculo_id = v_vehiculo_a_id AND tipo = 'SOAT'
  ) THEN
    INSERT INTO documentacion_vehiculos (empresa_id, vehiculo_id, tipo, vence)
    VALUES (v_empresa_id, v_vehiculo_a_id, 'SOAT', CURRENT_DATE + 180);
  END IF;
  IF NOT EXISTS (
    SELECT 1 FROM documentacion_vehiculos
    WHERE empresa_id = v_empresa_id AND vehiculo_id = v_vehiculo_b_id AND tipo = 'Inspección técnica'
  ) THEN
    INSERT INTO documentacion_vehiculos (empresa_id, vehiculo_id, tipo, vence)
    VALUES (v_empresa_id, v_vehiculo_b_id, 'Inspección técnica', CURRENT_DATE - 2);
  END IF;
  IF NOT EXISTS (
    SELECT 1 FROM documentacion_choferes
    WHERE empresa_id = v_empresa_id AND chofer_id = v_chofer_a_id AND tipo = 'Licencia'
  ) THEN
    INSERT INTO documentacion_choferes (empresa_id, chofer_id, tipo, vence)
    VALUES (v_empresa_id, v_chofer_a_id, 'Licencia', CURRENT_DATE + 365);
  END IF;
  IF NOT EXISTS (
    SELECT 1 FROM documentacion_choferes
    WHERE empresa_id = v_empresa_id AND chofer_id = v_chofer_b_id AND tipo = 'Examen médico'
  ) THEN
    INSERT INTO documentacion_choferes (empresa_id, chofer_id, tipo, vence)
    VALUES (v_empresa_id, v_chofer_b_id, 'Examen médico', CURRENT_DATE + 10);
  END IF;

  SELECT id INTO v_paquete_a_id
  FROM paquetes_turisticos
  WHERE empresa_id = v_empresa_id AND nombre = 'Valle de la Luna Demo'
  ORDER BY id LIMIT 1;
  IF v_paquete_a_id IS NULL THEN
    INSERT INTO paquetes_turisticos (
      empresa_id, nombre, destino_latitud, destino_longitud,
      distancia_estimada_km, viatico_diario, dias, activo
    )
    VALUES (v_empresa_id, 'Valle de la Luna Demo', -16.5660, -68.0920, 25, 80, 1, TRUE)
    RETURNING id INTO v_paquete_a_id;
  END IF;

  SELECT id INTO v_paquete_b_id
  FROM paquetes_turisticos
  WHERE empresa_id = v_empresa_id AND nombre = 'Tiwanaku Demo'
  ORDER BY id LIMIT 1;
  IF v_paquete_b_id IS NULL THEN
    INSERT INTO paquetes_turisticos (
      empresa_id, nombre, destino_latitud, destino_longitud,
      distancia_estimada_km, viatico_diario, dias, activo
    )
    VALUES (v_empresa_id, 'Tiwanaku Demo', -16.5544, -68.6733, 150, 120, 1, TRUE)
    RETURNING id INTO v_paquete_b_id;
  END IF;

  SELECT id INTO v_solicitud_a_id
  FROM solicitudes
  WHERE empresa_id = v_empresa_id AND cliente_nombre = 'Cliente Demo Uno'
  ORDER BY id LIMIT 1;
  IF v_solicitud_a_id IS NULL THEN
    INSERT INTO solicitudes (
      empresa_id, paquete_id, cliente_nombre, cliente_telefono, pasajeros,
      personas_derecho_viatico, hotel_nombre, hotel_direccion_texto,
      hotel_latitud, hotel_longitud, salida, retorno, estado
    )
    VALUES (
      v_empresa_id, v_paquete_a_id, 'Cliente Demo Uno', '+59170000001', 4, 2,
      'Hotel Centro Demo', 'Centro, La Paz', -16.5005, -68.1335,
      NOW() + INTERVAL '1 day', NOW() + INTERVAL '1 day 8 hours', 'Asignada'
    )
    RETURNING id INTO v_solicitud_a_id;
  END IF;

  SELECT id INTO v_solicitud_b_id
  FROM solicitudes
  WHERE empresa_id = v_empresa_id AND cliente_nombre = 'Cliente Demo Dos'
  ORDER BY id LIMIT 1;
  IF v_solicitud_b_id IS NULL THEN
    INSERT INTO solicitudes (
      empresa_id, paquete_id, cliente_nombre, cliente_telefono, pasajeros,
      personas_derecho_viatico, hotel_nombre, hotel_direccion_texto,
      hotel_latitud, hotel_longitud, salida, retorno, estado
    )
    VALUES (
      v_empresa_id, v_paquete_b_id, 'Cliente Demo Dos', '+59170000002', 8, 8,
      'Hotel Mirador Demo', 'Sopocachi, La Paz', -16.5150, -68.1250,
      NOW() - INTERVAL '4 days', NOW() - INTERVAL '3 days', 'Completada'
    )
    RETURNING id INTO v_solicitud_b_id;
  END IF;

  SELECT id INTO v_solicitud_c_id
  FROM solicitudes
  WHERE empresa_id = v_empresa_id AND cliente_nombre = 'Cliente Demo Tres'
  ORDER BY id LIMIT 1;
  IF v_solicitud_c_id IS NULL THEN
    INSERT INTO solicitudes (
      empresa_id, paquete_id, cliente_nombre, cliente_telefono, pasajeros,
      personas_derecho_viatico, hotel_nombre, hotel_direccion_texto,
      hotel_latitud, hotel_longitud, salida, retorno, estado
    )
    VALUES (
      v_empresa_id, v_paquete_a_id, 'Cliente Demo Tres', '+59170000003', 3, 0,
      'Hotel Calacoto Demo', 'Calacoto, La Paz', -16.5400, -68.0870,
      NOW() - INTERVAL '2 days', NOW() - INTERVAL '2 days' + INTERVAL '5 hours', 'Completada'
    )
    RETURNING id INTO v_solicitud_c_id;
  END IF;

  IF NOT EXISTS (SELECT 1 FROM paradas_solicitud WHERE empresa_id = v_empresa_id AND solicitud_id = v_solicitud_a_id AND orden = 1) THEN
    INSERT INTO paradas_solicitud (empresa_id, solicitud_id, orden, nombre, direccion, latitud, longitud)
    VALUES (v_empresa_id, v_solicitud_a_id, 1, 'Mirador Demo', 'Zona Sur', -16.5350, -68.0910);
  END IF;
  IF NOT EXISTS (SELECT 1 FROM paradas_solicitud WHERE empresa_id = v_empresa_id AND solicitud_id = v_solicitud_b_id AND orden = 1) THEN
    INSERT INTO paradas_solicitud (empresa_id, solicitud_id, orden, nombre, direccion, latitud, longitud)
    VALUES (v_empresa_id, v_solicitud_b_id, 1, 'Plaza Demo', 'Centro histórico', -16.4950, -68.1330);
  END IF;

  SELECT id INTO v_servicio_a_id FROM servicios WHERE empresa_id = v_empresa_id AND solicitud_id = v_solicitud_a_id;
  IF v_servicio_a_id IS NULL THEN
    INSERT INTO servicios (
      empresa_id, solicitud_id, vehiculo_id, chofer_id, estado,
      distancia_a_km, distancia_b_km, duracion_estimada_min, costo_estimado,
      ruta_geometry, sugerencia_original
    )
    VALUES (
      v_empresa_id, v_solicitud_a_id, v_vehiculo_a_id, v_chofer_a_id, 'En Curso',
      12.5, 8.2, 55, 180,
      '{"type":"LineString","coordinates":[[-68.1330,-16.5000],[-68.0910,-16.5350],[-68.0920,-16.5660]]}'::JSONB,
      '{"demo":true,"ranking":1}'::JSONB
    )
    RETURNING id INTO v_servicio_a_id;
  END IF;

  SELECT id INTO v_servicio_b_id FROM servicios WHERE empresa_id = v_empresa_id AND solicitud_id = v_solicitud_b_id;
  IF v_servicio_b_id IS NULL THEN
    INSERT INTO servicios (
      empresa_id, solicitud_id, vehiculo_id, chofer_id, estado,
      distancia_a_km, distancia_b_km, duracion_estimada_min, costo_estimado,
      ruta_geometry, sugerencia_original, distancia_real_km, combustible_real_litros
    )
    VALUES (
      v_empresa_id, v_solicitud_b_id, v_vehiculo_b_id, v_chofer_b_id, 'Finalizado',
      72, 74, 240, 680,
      '{"type":"LineString","coordinates":[[-68.1330,-16.5000],[-68.6733,-16.5544]]}'::JSONB,
      '{"demo":true,"ranking":2}'::JSONB, 153, 21.3
    )
    RETURNING id INTO v_servicio_b_id;
  END IF;

  SELECT id INTO v_servicio_c_id FROM servicios WHERE empresa_id = v_empresa_id AND solicitud_id = v_solicitud_c_id;
  IF v_servicio_c_id IS NULL THEN
    INSERT INTO servicios (
      empresa_id, solicitud_id, vehiculo_id, chofer_id, estado,
      distancia_a_km, distancia_b_km, duracion_estimada_min, costo_estimado,
      ruta_geometry, sugerencia_original, distancia_real_km, combustible_real_litros
    )
    VALUES (
      v_empresa_id, v_solicitud_c_id, v_vehiculo_a_id, v_chofer_a_id, 'Finalizado',
      11, 9, 48, 145,
      '{"type":"LineString","coordinates":[[-68.1330,-16.5000],[-68.0870,-16.5400]]}'::JSONB,
      '{"demo":true,"ranking":1}'::JSONB, 23, 3.1
    )
    RETURNING id INTO v_servicio_c_id;
  END IF;

  IF NOT EXISTS (SELECT 1 FROM historial_estado_servicio WHERE empresa_id = v_empresa_id AND servicio_id = v_servicio_a_id AND estado_nuevo = 'En Curso') THEN
    INSERT INTO historial_estado_servicio (empresa_id, servicio_id, estado_anterior, estado_nuevo, usuario_id)
    VALUES (v_empresa_id, v_servicio_a_id, 'Confirmado', 'En Curso', v_operador_id);
  END IF;
  IF NOT EXISTS (SELECT 1 FROM historial_estado_servicio WHERE empresa_id = v_empresa_id AND servicio_id = v_servicio_b_id AND estado_nuevo = 'Liquidado') THEN
    INSERT INTO historial_estado_servicio (empresa_id, servicio_id, estado_anterior, estado_nuevo, usuario_id)
    VALUES (v_empresa_id, v_servicio_b_id, 'Finalizado', 'Liquidado', v_admin_id);
  END IF;
  IF NOT EXISTS (SELECT 1 FROM historial_estado_servicio WHERE empresa_id = v_empresa_id AND servicio_id = v_servicio_c_id AND estado_nuevo = 'Liquidado') THEN
    INSERT INTO historial_estado_servicio (empresa_id, servicio_id, estado_anterior, estado_nuevo, usuario_id)
    VALUES (v_empresa_id, v_servicio_c_id, 'Finalizado', 'Liquidado', v_admin_id);
  END IF;

  IF NOT EXISTS (SELECT 1 FROM alternativas_sugeridas WHERE empresa_id = v_empresa_id AND solicitud_id = v_solicitud_a_id AND ranking = 1) THEN
    INSERT INTO alternativas_sugeridas (empresa_id, solicitud_id, vehiculo_id, chofer_id, costo_estimado, ranking)
    VALUES
      (v_empresa_id, v_solicitud_a_id, v_vehiculo_a_id, v_chofer_a_id, 180, 1),
      (v_empresa_id, v_solicitud_a_id, v_vehiculo_b_id, v_chofer_b_id, 235, 2);
  END IF;
  IF NOT EXISTS (SELECT 1 FROM historial_asignaciones WHERE empresa_id = v_empresa_id AND servicio_id = v_servicio_a_id AND motivo_sustitucion = 'Registro de demostración') THEN
    INSERT INTO historial_asignaciones (
      empresa_id, servicio_id, vehiculo_anterior_id, chofer_anterior_id,
      vehiculo_nuevo_id, chofer_nuevo_id, motivo_sustitucion, sugerencia_original, usuario_id
    )
    VALUES (
      v_empresa_id, v_servicio_a_id, v_vehiculo_b_id, v_chofer_b_id,
      v_vehiculo_a_id, v_chofer_a_id, 'Registro de demostración',
      '{"demo":true,"ranking_original":2}'::JSONB, v_operador_id
    );
  END IF;

  INSERT INTO parametros_sistema (empresa_id, clave, valor)
  VALUES
    (v_empresa_id, 'velocidad_promedio_kmh', 40),
    (v_empresa_id, 'margen_disponibilidad_min', 30)
  ON CONFLICT (empresa_id, clave) DO NOTHING;

  IF NOT EXISTS (SELECT 1 FROM precios_combustible WHERE empresa_id = v_empresa_id AND combustible = 'Gasolina' AND vigente_desde = CURRENT_DATE - 30) THEN
    INSERT INTO precios_combustible (empresa_id, combustible, precio, vigente_desde)
    VALUES
      (v_empresa_id, 'Gasolina', 3.74, CURRENT_DATE - 30),
      (v_empresa_id, 'Diesel', 3.72, CURRENT_DATE - 30);
  END IF;

  IF NOT EXISTS (SELECT 1 FROM gastos_ruta WHERE idempotency_key = 'demo-rutafacil-fuel-a-v1') THEN
    INSERT INTO gastos_ruta (
      empresa_id, servicio_id, tipo, monto, fotografia_url,
      fotografia_content_type, fotografia_contenido, sincronizado, idempotency_key
    )
    VALUES (
      v_empresa_id, v_servicio_a_id, 'Combustible', 45.50, NULL,
      NULL, NULL, TRUE, 'demo-rutafacil-fuel-a-v1'
    );
  END IF;

  IF NOT EXISTS (SELECT 1 FROM gastos_ruta WHERE idempotency_key = 'demo-rutafacil-toll-b-v1') THEN
    INSERT INTO gastos_ruta (
      empresa_id, servicio_id, tipo, monto, fotografia_url,
      fotografia_content_type, fotografia_contenido, sincronizado, idempotency_key
    )
    VALUES (
      v_empresa_id, v_servicio_b_id, 'Peajes', 80.00, NULL,
      'image/png',
      decode('89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c4890000000d49444154789c63506878f01f0004c40280734d33980000000049454e44ae426082', 'hex'),
      TRUE, 'demo-rutafacil-toll-b-v1'
    );
  END IF;

  IF NOT EXISTS (SELECT 1 FROM gastos_ruta WHERE idempotency_key = 'demo-rutafacil-photo-a-v1') THEN
    INSERT INTO gastos_ruta (
      empresa_id, servicio_id, tipo, monto, fotografia_url,
      fotografia_content_type, fotografia_contenido, sincronizado, idempotency_key
    )
    VALUES (
      v_empresa_id, v_servicio_a_id, 'Peaje', 12.50, NULL,
      'image/png',
      decode('89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c4890000000d49444154789c63506878f01f0004c40280734d33980000000049454e44ae426082', 'hex'),
      TRUE, 'demo-rutafacil-photo-a-v1'
    );
  END IF;

  SELECT id INTO v_gasto_a_id
  FROM gastos_ruta
  WHERE empresa_id = v_empresa_id AND idempotency_key = 'demo-rutafacil-toll-b-v1';

  SELECT id INTO v_gasto_photo_a_id
  FROM gastos_ruta
  WHERE empresa_id = v_empresa_id AND idempotency_key = 'demo-rutafacil-photo-a-v1';

  IF NOT EXISTS (SELECT 1 FROM comprobantes WHERE empresa_id = v_empresa_id AND gasto_id = v_gasto_a_id) THEN
    INSERT INTO comprobantes (empresa_id, gasto_id, archivo_url, contenido, content_type, nombre_archivo)
    VALUES (
      v_empresa_id, v_gasto_a_id, '/demo/comprobante-demo.png',
      decode('89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c4890000000d49444154789c63506878f01f0004c40280734d33980000000049454e44ae426082',
        'hex'),
      'image/png', 'comprobante-demo.png'
    );
  END IF;
  IF NOT EXISTS (SELECT 1 FROM comprobantes WHERE empresa_id = v_empresa_id AND gasto_id = v_gasto_photo_a_id) THEN
    INSERT INTO comprobantes (empresa_id, gasto_id, archivo_url, contenido, content_type, nombre_archivo)
    VALUES (
      v_empresa_id, v_gasto_photo_a_id, '/demo/comprobante-foto-demo.png',
      decode('89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c4890000000d49444154789c63506878f01f0004c40280734d33980000000049454e44ae426082',
        'hex'),
      'image/png', 'comprobante-foto-demo.png'
    );
  END IF;

  IF NOT EXISTS (SELECT 1 FROM gastos_adicionales WHERE empresa_id = v_empresa_id AND servicio_id = v_servicio_a_id AND descripcion = 'Parqueo de demostración') THEN
    INSERT INTO gastos_adicionales (
      empresa_id, servicio_id, tipo, descripcion, monto, subcontratado, usuario_id
    )
    VALUES (v_empresa_id, v_servicio_a_id, 'Parqueo', 'Parqueo de demostración', 15, FALSE, v_operador_id);
  END IF;

  IF NOT EXISTS (SELECT 1 FROM gastos_adicionales WHERE empresa_id = v_empresa_id AND servicio_id = v_servicio_b_id AND descripcion = 'Apoyo logístico de demostración') THEN
    INSERT INTO gastos_adicionales (
      empresa_id, servicio_id, tipo, descripcion, monto, subcontratado, usuario_id
    )
    VALUES (v_empresa_id, v_servicio_b_id, 'Logística', 'Apoyo logístico de demostración', 40, TRUE, v_operador_id);
  END IF;

  SELECT estado = 'Liquidado' INTO v_existing_estado FROM servicios WHERE id = v_servicio_b_id;
  IF NOT COALESCE(v_existing_estado, FALSE) THEN
    UPDATE servicios SET estado = 'Liquidado' WHERE id = v_servicio_b_id;
  END IF;
  SELECT estado = 'Liquidado' INTO v_existing_estado FROM servicios WHERE id = v_servicio_c_id;
  IF NOT COALESCE(v_existing_estado, FALSE) THEN
    UPDATE servicios SET estado = 'Liquidado' WHERE id = v_servicio_c_id;
  END IF;

  SELECT id INTO v_liquidacion_b_id FROM liquidaciones WHERE empresa_id = v_empresa_id AND servicio_id = v_servicio_b_id;
  IF v_liquidacion_b_id IS NULL THEN
    INSERT INTO liquidaciones (empresa_id, servicio_id, monto_total, cerrado, cerrada_at)
    VALUES (
      v_empresa_id, v_servicio_b_id,
      680 + 80 + 40, TRUE, NOW() - INTERVAL '2 days'
    )
    RETURNING id INTO v_liquidacion_b_id;
  END IF;
  IF NOT EXISTS (SELECT 1 FROM ajustes_liquidacion WHERE empresa_id = v_empresa_id AND liquidacion_id = v_liquidacion_b_id AND motivo = 'Ajuste de ejemplo') THEN
    INSERT INTO ajustes_liquidacion (empresa_id, liquidacion_id, monto, motivo)
    VALUES (v_empresa_id, v_liquidacion_b_id, 10, 'Ajuste de ejemplo');
  END IF;

  IF NOT EXISTS (SELECT 1 FROM auditoria WHERE empresa_id = v_empresa_id AND accion = 'SEED_DEMO' AND entidad = 'empresa') THEN
    INSERT INTO auditoria (empresa_id, usuario_id, accion, entidad, entidad_id, motivo, datos)
    VALUES (
      v_empresa_id, v_admin_id, 'SEED_DEMO', 'empresa', v_empresa_id,
      'Carga de registros de demostración',
      '{"source":"seed_demo.sql","environment":"demo"}'::JSONB
    );
  END IF;

  INSERT INTO eventos_sync (empresa_id, idempotency_key, tipo, payload, procesado)
  VALUES (
    v_empresa_id, 'demo-rutafacil-sync-v1', 'gasto',
    jsonb_build_object('servicio_id', v_servicio_a_id, 'tipo', 'Combustible', 'monto', 45.50),
    TRUE
  )
  ON CONFLICT (idempotency_key) DO NOTHING;

  INSERT INTO tokens_revocados (empresa_id, jti, usuario_id, vence_at)
  VALUES (
    v_empresa_id, '00000000-0000-4000-8000-000000000001',
    v_admin_id, NOW() - INTERVAL '1 day'
  )
  ON CONFLICT (jti) DO NOTHING;

  RAISE NOTICE 'Demo seed listo: empresa_id=%, admin=admin.demo@rutafacil.test, operador=operador.demo@rutafacil.test, chofer=chofer.demo@rutafacil.test',
    v_empresa_id;
END;
$seed$;

COMMIT;

BEGIN;
SELECT set_config(
  'app.empresa_id',
  (SELECT id::TEXT FROM empresas WHERE nit = 'DEMO-RF-2026-001'),
  TRUE
);
SELECT
  e.id AS empresa_id,
  e.nombre AS empresa,
  (SELECT count(*) FROM usuarios u WHERE u.empresa_id = e.id) AS usuarios,
  (SELECT count(*) FROM vehiculos v WHERE v.empresa_id = e.id) AS vehiculos,
  (SELECT count(*) FROM choferes c WHERE c.empresa_id = e.id) AS choferes,
  (SELECT count(*) FROM paquetes_turisticos p WHERE p.empresa_id = e.id) AS paquetes,
  (SELECT count(*) FROM solicitudes s WHERE s.empresa_id = e.id) AS solicitudes,
  (SELECT count(*) FROM servicios s WHERE s.empresa_id = e.id) AS servicios,
  (SELECT count(*) FROM gastos_ruta g WHERE g.empresa_id = e.id) AS gastos_ruta,
  (SELECT count(*) FROM liquidaciones l WHERE l.empresa_id = e.id) AS liquidaciones
FROM empresas e
WHERE e.nit = 'DEMO-RF-2026-001';
COMMIT;
