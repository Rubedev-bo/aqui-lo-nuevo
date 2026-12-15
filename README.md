# RutaFácil

MVP de gestión de transporte turístico construido con Flask, SQLAlchemy, PostgreSQL y una PWA para conductores. Integra OSRM para calcular rutas por carretera.

## Requisitos

- Python 3.12
- Docker Desktop y Docker Compose (recomendado para PostgreSQL)
- Un servidor OSRM con datos de Bolivia accesible en el puerto `5001`

## Ejecutar con Docker

Desde esta carpeta:

```powershell
docker compose up -d db
```

En un volumen PostgreSQL nuevo, Compose carga `schema.sql` automáticamente al inicializar la base. Los scripts de inicialización no vuelven a ejecutarse sobre volúmenes existentes; para actualizar una base existente, aplica `schema.sql` manualmente como propietario:

```powershell
docker compose cp .\schema.sql db:/tmp/schema.sql
docker compose exec db psql -U rutafacil -d rutafacil -f /tmp/schema.sql
```

La base de datos queda disponible en `localhost:5432` y Flask en `http://localhost:5000`.

El esquema crea el rol de ejecución `rutafacil_app`, que no es propietario, superusuario ni tiene `BYPASSRLS`. Flask debe conectarse con ese rol, no con el propietario `rutafacil`, para que PostgreSQL aplique RLS. El rol se crea sin contraseña. Asígnale una antes de iniciar la app:

```powershell
docker compose exec db psql -U rutafacil -d postgres
```

En `psql`, ejecuta `\password rutafacil_app`, escribe una contraseña y sal con `\q`. Configura esa misma clave en `APP_DB_PASSWORD` y `DATABASE_URL` de `.env`. No publiques ni compartas esa clave.

La aplicación rechaza con HTTP 503 las rutas protegidas si detecta una conexión superusuario o con `BYPASSRLS`; `/health` también reporta esa configuración como degradada. No dejes la URL del propietario como `DATABASE_URL` de ejecución.

Después inicia Flask dentro de Docker:

```powershell
docker compose up --build app
```

El contenedor ejecuta Gunicorn con un usuario sin privilegios. En Docker, OSRM apunta por defecto a `http://host.docker.internal:5001`, es decir, a OSRM ejecutándose en la máquina anfitriona. Para cambiarlo, define `DOCKER_OSRM_URL` en `.env`.

Los valores de respaldo de Compose son solo para desarrollo local; define secretos únicos mediante `.env` antes de compartir el entorno o desplegarlo.

## Preparar una demo gratuita en Render

El Blueprint `render.yaml` crea un servicio web Docker y una base PostgreSQL gratuita en la región Ohio. En Render, crea un Blueprint y conecta el repositorio y la rama `main`; no hace falta crear los recursos por separado. El contenedor ejecuta `render_bootstrap.py` al arrancar: aplica `schema.sql`, ejecuta las migraciones con el propietario de la base y después inicia Gunicorn con el rol restringido `rutafacil_app`. El esquema se puede volver a aplicar sin borrar las filas de la base.

Render genera `SECRET_KEY`, `JWT_SECRET_KEY` y la contraseña de `rutafacil_app`; no guardes esos valores en el repositorio. El Blueprint solicita `OSRM_URL`: debe ser la URL base completa de un servidor OSRM accesible públicamente. El valor `rutafacildemo` no es una URL válida. Hasta configurar OSRM, Render comprueba `/login` para permitir que la interfaz arranque, pero `/health`, `/ready` y el cálculo de rutas seguirán reportando que OSRM no está disponible. Ajusta también `NOMINATIM_USER_AGENT` con un identificador de aplicación y un contacto operativo antes de un uso público.

Esta configuración es solo para una demo: los servicios web gratuitos se suspenden tras 15 minutos sin tráfico y tardan alrededor de un minuto en reactivarse; el sistema de archivos es efímero y PostgreSQL gratuito expira a los 30 días. No uses este plan para producción ni guardes datos importantes sin copias de seguridad.

## Ejecutar Flask localmente en Windows

Inicia PostgreSQL y aplica el esquema como se indicó arriba. Después, desde esta carpeta:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
```

Si ya tienes un entorno virtual en la carpeta padre, como en el entorno de desarrollo actual, puedes activarlo en su lugar:

```powershell
..\venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
```

En ese caso no ejecutes `py -3.12 -m venv .venv`; usa el entorno virtual existente.

Edita `.env` y reemplaza los valores de ejemplo de `DATABASE_URL`, `APP_DB_PASSWORD`, `SECRET_KEY` y `JWT_SECRET_KEY`; configura también `OSRM_URL`. `Copy-Item .env.example .env` solo es necesario si aún no tienes `.env`, para no sobrescribir tu configuración. Para Flask ejecutándose directamente en Windows, la URL OSRM local habitual es `http://127.0.0.1:5001`.

Arranca la aplicación:

```powershell
python run.py
```

Abre `http://127.0.0.1:5000/` para iniciar sesión; al autenticarte, se abrirá el módulo correspondiente a tu rol. La PWA del chofer continúa en `http://127.0.0.1:5000/static/index.html`. Usa `/health` para comprobar el estado de Flask y sus dependencias.

## Interfaz web administrativa

La interfaz server-rendered está disponible en:

- `http://127.0.0.1:5000/login`: inicio de sesión con código de empresa.
- `http://127.0.0.1:5000/admin`: resumen, solo para el rol Administrador.
- `http://127.0.0.1:5000/admin/usuarios` y `/admin/configuracion`: usuarios, parámetros y base de agencia.
- `http://127.0.0.1:5000/operaciones/solicitudes`: registro de reservas, comparación Top 3 y sustituciones auditadas.
- `http://127.0.0.1:5000/operaciones/rutas`: planificador visual Leaflet con OSRM, modo de dos tramos o rutas de 2 a 25 puntos.
- `http://127.0.0.1:5000/reportes`: historial, conflictos, eficiencia, importaciones y exportaciones.
- `http://127.0.0.1:5000/flota/vehiculos`, `/flota/choferes` y `/flota/documentos`: gestión de flota y alertas.
- `/` redirige al inicio de sesión. La PWA del chofer permanece disponible en `/static/index.html`; se eliminó el menú temporal `/prueba`.

La sesión web usa JWT en cookies `HttpOnly` y protección CSRF. Las APIs JSON siguen aceptando `Authorization: Bearer`. Ingresa el ID de empresa que te proporcione el administrador; no existe un listado público de empresas.

Bootstrap 5.3.9, Leaflet 1.9.4 y las fuentes Inter/JetBrains Mono 5.3.1 están autoalojados en `app/static/vendor/`, por lo que npm no es necesario para ejecutar la aplicación. El planificador dibuja recorridos con el OSRM local; los mapas base usan mosaicos de OpenStreetMap y requieren conexión a Internet. `package.json` y `package-lock.json` fijan las versiones para actualizar esos recursos de forma reproducible. Las pantallas de administración usan JavaScript para las operaciones API; el login funciona también como formulario HTML tradicional.

El mapa de la base de agencia consulta la geocodificación inversa a través de `/api/admin/geo/reverse`; Flask contacta Nominatim con timeout y un `User-Agent` identificable, sin ampliar `connect-src` del navegador. `NOMINATIM_USER_AGENT` se puede ajustar en `.env`; en despliegues públicos configúralo con un identificador de aplicación y un contacto operativo válido, y respeta las políticas de uso de Nominatim.

## Comprobaciones

Instala las herramientas de desarrollo y ejecuta la suite:

```powershell
python -m pip install -r requirements-dev.txt
python -m pytest -q
python -m pytest --cov=app.services --cov=app.utils --cov-report=term-missing
python -m ruff check app tests
python -m ruff format --check app tests
python -m mypy app
```

Desde la carpeta del proyecto y con el entorno virtual activado, prueba la conexión de Flask a PostgreSQL:

```powershell
python -c "from app import create_app; from app.extensions import db; from sqlalchemy import text; app=create_app(); ctx=app.app_context(); ctx.push(); print(db.session.execute(text('SELECT 1')).scalar()); ctx.pop()"
```

El resultado esperado es `1`.

Prueba OSRM desde la máquina donde se ejecuta Flask:

```powershell
$r = Invoke-RestMethod "http://127.0.0.1:5001/route/v1/driving/-68.1193,-16.5000;-68.15,-16.49?overview=false" -TimeoutSec 5
$r.code
```

El resultado esperado es `Ok`. Las coordenadas se envían en orden longitud,latitud. Las rutas `/health` y `/ready` comprueban PostgreSQL y OSRM; responden `ok` si ambos están disponibles o `degraded` con HTTP 503 si alguno falla.

## API

Los endpoints están agrupados por blueprint:

| Prefijo            | Área                                                           |
| ------------------ | -------------------------------------------------------------- |
| `/api/auth`        | Inicio de sesión, refresh y contexto de empresa                |
| `/api/admin`       | Usuarios, paquetes, parámetros y geocodificación inversa        |
| `/api/flota`       | Vehículos, choferes y documentación                            |
| `/api/operaciones` | Solicitudes, alternativas, asignación, estados y liquidaciones |
| `/api/chofer`      | Servicios, gastos y sincronización                             |
| `/api/reportes`    | Historial, conflictos, eficiencia, exportación y costos        |

La mayoría de estos endpoints requiere un token JWT y roles configurados.

El área aproximada de recojo para La Paz/El Alto no es una delimitación oficial. Sus límites y el margen de advertencia se configuran con `PICKUP_LAT_MIN`, `PICKUP_LAT_MAX`, `PICKUP_LNG_MIN`, `PICKUP_LNG_MAX` y `PICKUP_GEOFENCE_WARNING_DEGREES`. Los puntos fuera del área se rechazan; los cercanos requieren confirmación explícita del operador.

La hoja offline del conductor se guarda en IndexedDB e incluye los puntos, coordenadas y geometría disponible. Los gastos offline generan claves UUID v4; una fotografía JPG/PNG/WebP de hasta 5 MB es obligatoria por encima de Bs 50. Al sincronizar, los kilómetros reales se comparan con los estimados y se advierte si la desviación supera el 10%.

Importación Excel:

- `POST /api/admin/paquetes/importar`: archivo `.xlsx` con columnas `nombre`, `destino_latitud`, `destino_longitud`, `distancia_estimada_km`, `viatico_diario`, `dias`.
- `POST /api/operaciones/solicitudes/importar`: archivo `.xlsx` con columnas `cliente_nombre`, `cliente_telefono`, `hotel_hospedaje_nombre`, `hotel_direccion_texto`, `hotel_latitud`, `hotel_longitud`, `paquete_id`, `fecha_hora_salida`, `fecha_hora_retorno`, `cantidad_pasajeros`; `personas_derecho_viatico` es opcional. Para confirmar recojos cerca del borde, incluye el campo de formulario `confirmar_limite=true`.
- Reportes: descarga CSV en `/api/reportes/export.csv` o Excel en `/api/reportes/export.xlsx`.

Respaldos y restauración están disponibles únicamente por CLI, no por una ruta HTTP pública:

```powershell
flask --app run.py backup-db --output .\rutafacil.dump
flask --app run.py restore-db --input .\rutafacil.dump --confirm-database rutafacil
```

La restauración exige confirmación interactiva, coincidencia exacta del nombre de la base y el cliente `pg_restore`. El respaldo requiere `pg_dump`.

Para verificar RLS en PostgreSQL real, aplica primero el esquema y la migración, configura `RLS_TEST_DATABASE_URL` con una conexión PostgreSQL no superusuario y ejecuta:

```powershell
$env:RLS_TEST_DATABASE_URL = "postgresql+psycopg://rutafacil_app:CLAVE@localhost:5432/rutafacil"
python -m pytest tests\test_postgres_rls.py -q
```

La prueba omite la ejecución si no se configura esa variable y rechaza conexiones que puedan omitir RLS.

## Esquema y datos iniciales

`schema.sql` crea las tablas, políticas RLS, triggers, roles y permisos necesarios en una base nueva. Para bases existentes o para aplicar cambios de esquema de la aplicación, ejecuta la migración aditiva:

Ejecuta la migración con el propietario de esquema PostgreSQL, no con `rutafacil_app`. Define temporalmente su URL y luego quita la variable para que la aplicación vuelva a usar el usuario restringido de `.env`:

```powershell
$env:DATABASE_URL = "postgresql+psycopg://rutafacil:CLAVE_DEL_PROPIETARIO@localhost:5432/rutafacil"
flask --app run.py db upgrade
Remove-Item Env:DATABASE_URL
```

La migración inicial conserva datos existentes, crea tablas faltantes y agrega las nuevas columnas. No revierte datos al hacer downgrade. En una base nueva, `schema.sql` ya crea el esquema completo y la migración es idempotente. Ejecuta `schema.sql` como propietario de la base, nunca como `rutafacil_app`.

Para futuras modificaciones de modelos, genera una revisión y examínala antes de aplicarla:

```powershell
flask --app run.py db migrate -m "descripcion del cambio"
flask --app run.py db upgrade
```

El esquema inserta los roles de sistema, pero no crea una empresa ni un administrador. Para crear ambos de forma interactiva y establecer la base geográfica:

```powershell
flask --app run.py create-admin
```

El comando solicita nombre de empresa, coordenadas de la agencia, nombre y correo del administrador; solicita la contraseña sin mostrarla. Después inicia sesión con `empresa_id` y las credenciales creadas. No hay credenciales de administrador predeterminadas.

El login se realiza con `POST /api/auth/login` y JSON con `empresa_id`, `email` y `password`.

### Cargar datos de demostración

Para poblar una empresa demo sin borrar datos existentes, ejecuta `seed_demo.sql` conectado a la base local con el usuario de aplicación configurado en `DATABASE_URL`:

```powershell
psql -h localhost -U rutafacil_app -d rutafacil -v ON_ERROR_STOP=1 -f .\seed_demo.sql
```

Si tu usuario de aplicación tiene otro nombre, reemplaza `rutafacil_app`. El script es repetible y crea usuarios, flota, solicitudes, servicios, gastos, reportes y registros relacionados en la empresa `RutaFácil Demo`. Al final muestra el `empresa_id` y conteos de verificación.

Credenciales locales de demostración (no usar en producción):

- Administrador: `admin.demo@rutafacil.test`
- Operador: `operador.demo@rutafacil.test`
- Chofer: `chofer.demo@rutafacil.test`
- Contraseña para los tres: `Demo123!`

## Estado y seguridad

Este repositorio es una base para desarrollo e integración, no una instalación lista para producción. Antes de usar datos reales, revisa las reglas locales de compatibilidad de licencia, el proceso de creación inicial de cuentas, los secretos, CORS y la configuración de despliegue. No publiques `.env` ni contraseñas.

La compatibilidad provisional de licencias usa límites de capacidad configurados en el motor (`A`: hasta 7 pasajeros, `B`: hasta 20, `C`: hasta 1000); ajústalos a las categorías legales aplicables antes de asignar servicios reales. Si OSRM no entrega duración, el motor estima el tiempo con `velocidad_promedio_kmh` (40 km/h por defecto). La conducción estimada se distribuye entre las fechas de servicio porque el modelo no registra un itinerario diario; valida esa aproximación antes de usarla como control operativo definitivo.
