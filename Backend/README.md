# FinalFinancy — Backend

Backend Django del MVP de FinalFinancy. La base técnica deja el proyecto, la
configuración de Django REST Framework/SimpleJWT y PostgreSQL preparados. Están
implementadas las siete fases del contrato: autenticación y cuenta, categorías
(con registro completo y catálogo predeterminado), metas de ahorro, movimientos
con idempotencia, presupuestos, aportes a metas, y dashboard y reportes. El
frontend ya consume esta API.

La fuente de verdad de la arquitectura, el contrato y las reglas está en
[`docs/backend`](../docs/backend):

- [Diseño de base de datos](../docs/backend/database-design.md)
- [Contrato de API](../docs/backend/api-contract.md)
- [Reglas de negocio](../docs/backend/business-rules.md)
- [Arquitectura del backend](../docs/backend/backend-architecture.md)

## 1. Requisitos

- Python 3.10 o superior. En este equipo se verificó con **Python 3.14.3**.
  La entrada `py -3.12` está registrada pero apunta a una instalación rota; usa
  el intérprete que funcione en tu máquina.
- PostgreSQL 15 o superior.
- Las dependencias fijadas en `requirements.txt`.

## 2. Crear el entorno e instalar dependencias

Desde la raíz del repositorio:

```powershell
cd Backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

Si PowerShell bloquea la activación, ejecuta una vez:

```powershell
Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
```

También puedes usar el intérprete del entorno sin activarlo:

```powershell
.\.venv\Scripts\python.exe manage.py check
```

## 3. Configurar variables de entorno

```powershell
Copy-Item .env.example .env
```

Edita `Backend/.env` con tus datos locales. No se versiona y no debe contener
secretos compartidos. Para generar una clave de Django:

```powershell
python -c "from django.core.management.utils import get_random_secret_key; print(get_random_secret_key())"
```

Variables principales:

| Variable | Uso |
| --- | --- |
| `DJANGO_SECRET_KEY` | Clave de Django. Obligatoria en producción; mínimo 32 caracteres y sin placeholders. |
| `DJANGO_DEBUG` | `true` solo en desarrollo. |
| `DJANGO_ALLOWED_HOSTS` | Hosts permitidos, separados por coma. Obligatoria en producción. |
| `DATABASE_URL` | URL de PostgreSQL. Obligatoria en producción. |
| `DATABASE_CONN_MAX_AGE` | Reutilización de conexiones; por defecto 60 s. |
| `DATABASE_CONN_HEALTH_CHECKS` | `SELECT 1` al reutilizar conexión; por defecto desactivado (ahorra una ida y vuelta por petición). |
| `WEB_CONCURRENCY` / `WEB_THREADS` | Workers e hilos de gunicorn (`gunicorn.conf.py`); por defecto 1 y 6. |
| `CORS_ALLOWED_ORIGINS` | Orígenes exactos del frontend. Obligatoria en producción, sin comodines ni barra final. |
| `CSRF_TRUSTED_ORIGINS` | Orígenes de confianza para CSRF. Obligatoria en producción, sin comodines ni barra final. |
| `CSRF_COOKIE_SAMESITE` | `Lax` o `None`; debe ser compatible con los dominios y HTTPS. |
| `JWT_ACCESS_TOKEN_LIFETIME` | Duración del access token, en minutos. |
| `JWT_REFRESH_TOKEN_LIFETIME` | Duración del refresh token, en días. |
| `JWT_SIGNING_KEY` | Opcional; por defecto usa `DJANGO_SECRET_KEY`. |
| `REFRESH_COOKIE_SECURE` | Debe ser `true` en producción. |
| `REFRESH_COOKIE_SAMESITE` | `Lax` o `None` según el despliegue. |
| `IDEMPOTENCY_TTL_HOURS` | Ventana de idempotencia; por defecto 24 h. |

En producción, `prod.py` detiene el arranque si `DJANGO_SECRET_KEY`,
`DATABASE_URL`, `DJANGO_ALLOWED_HOSTS`, `CORS_ALLOWED_ORIGINS` o
`CSRF_TRUSTED_ORIGINS` faltan o no cumplen el formato anterior. No uses valores
reales en este README ni en `.env.example`.

`DATABASE_URL` debe tener el formato:

```text
postgresql://USUARIO:CLAVE@localhost:5432/finanzaspro
```

## 4. Crear la base de datos PostgreSQL

No guardes credenciales reales en el repositorio. Crea el rol y la base con el
usuario administrador de tu instalación local. Reemplaza los valores entre
ángulos; no los agregues al repositorio:

```powershell
psql -U postgres
```

Dentro de `psql`:

```sql
CREATE ROLE <usuario> LOGIN PASSWORD '<clave>';
CREATE DATABASE finanzaspro OWNER <usuario>;
\q
```

Después configura `DATABASE_URL` en `.env`. Si `psql` no está en el `PATH`,
usa la ruta de instalación de PostgreSQL en tu equipo.

Comprueba la conexión con:

```powershell
python manage.py check --database default
```

## 5. Migraciones y estado actual

El modelo base `users.User` fue definido y se configuró
`AUTH_USER_MODEL = "users.User"` antes de cualquier migración. La migración
inicial de `users` y las migraciones de `common` (idempotencia), `categories`,
`savings`, `movements` y `budgets` están generadas. Las migraciones no se aplican
solas: ejecuta `python manage.py migrate` cuando PostgreSQL esté disponible.

Para aplicarla, cuando PostgreSQL esté disponible, ejecuta:

```powershell
python manage.py migrate
```

La migración de `users` debe aplicarse antes que las de `admin` y
`token_blacklist`, que dependen del usuario configurado.

## 6. Comprobar y ejecutar

```powershell
python manage.py check
python manage.py test --settings=config.settings.test
python manage.py runserver 8000
```

`runserver` comprueba las migraciones y necesita PostgreSQL disponible; si el
servicio de base de datos está detenido, el arranque no completa. La API se
expone bajo `http://localhost:8000/api/v1/` con autenticación (`/auth/*`,
`/users/me/*`), `/categories/`, `/movements/`, `/budgets/`, `/savings-goals/`
(+ `/contributions/`), `/dashboard/summary/` y `/reports/overview/`.
El panel de Django está en `http://localhost:8000/admin/`.

Las pruebas HTTP requieren una base de datos. En este
entorno se ejecutaron con una base SQLite efímera porque PostgreSQL local no
estaba disponible; esa ejecución no sustituye la validación pendiente de la
migración y las constraints en PostgreSQL. Con PostgreSQL disponible, ejecuta:

```powershell
python manage.py test --settings=config.settings.test
```

## 7. Estructura

```text
Backend/
├── manage.py
├── requirements.txt
├── .env.example
├── .gitignore
├── README.md
├── config/
│   ├── urls.py
│   ├── asgi.py
│   ├── wsgi.py
│   └── settings/
│       ├── base.py
│       ├── dev.py
│       ├── prod.py
│       └── test.py
└── apps/
    ├── common/
    ├── users/
    ├── categories/
    ├── movements/
    ├── budgets/
    ├── savings/
    └── analytics/
```

Cada app contiene la estructura para sus futuros `models.py`, `serializers.py`,
`views.py`, `urls.py`, `services.py`, `tests/` y, cuando corresponde,
`selectors.py` y `migrations/`.

## 8. Seguridad y alcance

- SimpleJWT está instalado y configurado como autenticación predeterminada.
- La fase 1 implementa login, refresh rotativo en cookie `HttpOnly`, logout con
  blacklist, CSRF explícito para refresh/logout, perfil y gestión de cuenta.
- El cambio de contraseña invalida los access tokens emitidos anteriormente.
- El login limita intentos por IP y por cuenta normalizada; las claves de cuenta
  almacenan solo un hash SHA-256 del email.
- El access token no se guarda en el JSON de refresh y el refresh token nunca se
  devuelve en el cuerpo JSON. Los endpoints usan `IsAuthenticated` cuando
  corresponde y no exponen datos de otros usuarios.
- En producción, el arranque falla si faltan o son inseguros
  `DJANGO_SECRET_KEY`, `DATABASE_URL`, `DJANGO_ALLOWED_HOSTS`,
  `CORS_ALLOWED_ORIGINS` o `CSRF_TRUSTED_ORIGINS`; también falla con
  `REFRESH_COOKIE_SECURE=false`, `ALLOWED_HOSTS` con comodines u orígenes HTTP.
  Los orígenes deben ser exactos, HTTPS, sin comodines ni barra final.
- Las creaciones financieras (`POST /movements/` y `POST
  /savings-goals/{id}/contributions/`) exigen `Idempotency-Key`; el registro
  se guarda completo en la misma transacción que el movimiento y un reintento
  con la misma clave reproduce la respuesta (`Idempotent-Replay: true`). Los
  registros vencen según `IDEMPOTENCY_TTL_HOURS`; límpialos periódicamente con
  `python manage.py purge_idempotency`.
- Los datos financieros son siempre del usuario autenticado: un recurso ajeno
  responde 404. Totales, presupuestos, progreso de metas y la regla 50/30/20 se
  calculan en el servidor a partir de los movimientos (nada derivado se guarda).
- `.env` está excluido de Git y `.env.example` solo contiene placeholders.
- Si una credencial se expone en Git, eliminar el archivo no basta: debe
  rotarse y, si corresponde, purgarse del historial.
- No se modificó el código del frontend; solo se reforzó su `.gitignore`.
