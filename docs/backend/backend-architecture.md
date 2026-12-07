# Arquitectura del backend — FinalFinancy

> Estado: **arquitectura vigente del MVP; implementada y validada en PostgreSQL**.
> La autenticación, los modelos financieros (categorías, movimientos,
> presupuestos, metas, fondo principal e idempotencia) y los endpoints están
> implementados. La suite del backend (205 pruebas) se ejecutó contra un
> PostgreSQL 15 efímero, incluidas las constraints y transacciones; el frontend
> pasa `lint` y `build`. Las migraciones están generadas y validadas en pruebas;
> su aplicación en Supabase es un paso operativo pendiente.
> Documentos relacionados: [diseño de base de datos](./database-design.md),
> [contrato de API](./api-contract.md) y [reglas de negocio](./business-rules.md).
> Las decisiones de esos documentos son la referencia canónica.

## 1. Estado actual inspeccionado

| Elemento | Estado actual |
| --- | --- |
| `Backend/` | Proyecto Django 5.2 + Django REST Framework existente, con `manage.py`, settings separados (`base`, `dev`, `test`, `prod`), dependencias fijadas y estructura por apps. |
| Modelos implementados | `users.User`, `Category`, `Movement`, `Budget`, `SavingsGoal`, `SavingsFund`, `IdempotencyRecord` y los modelos abstractos `UUIDModel`, `TimeStampedModel` y `BaseModel`. |
| Migraciones | Todas las migraciones iniciales están generadas, más `savings/0002_savingsfund`, `movements/0002_movement_savings_fund`, `movements/0003_remove_movement_movements_type_valid_and_more` (anulación lógica y retiros) y `common/0002_...` (operación de retiro). Se aplicaron y validaron en PostgreSQL 15 efímero; no se aplicaron a Supabase desde este repositorio. |
| `full_name` | La restricción `users_user_full_name_valid` está declarada, incluida en la migración y validada en PostgreSQL de pruebas. |
| Autenticación | Login, refresh rotativo, logout, CSRF explícito, registro, perfil y gestión de cuenta implementados con cookies `HttpOnly` y blacklist. |
| API | `config/urls.py` monta `/api/v1/` y publica los 41 endpoints del contrato: autenticación, perfil, categorías, movimientos, presupuestos, metas, fondo principal (aportes, retiros e historial), dashboard y reportes. |
| Errores | `apps/common/exception_handler.py` está implementado y normaliza los errores; conserva los códigos de contrato declarados por las excepciones. |
| Tests | 205 pruebas del backend ejecutadas con PostgreSQL 15 efímero, incluidas las pruebas de API con `APIClient` y las 43 del fondo principal. Frontend con `npm run lint` y `npm run build` correctos. |
| Frontend | React 19 + Vite 8 + React Router 7, conectado a la API. |
| Módulos UI | Login, Registro, Dashboard, Movimientos, Presupuestos, Ahorro, Reportes y Ajustes. |
| Estado del frontend | Contextos conectados a la API (`MovimientosContext`, `PresupuestosContext`, `AhorroContext`) con una capa de adaptadores. |
| Datos | Sin datos mock para los flujos principales: se consumen los recursos del backend. |
| Comunicación | `src/services/api.js` implementa JWT en memoria, refresh por cookie, CSRF, reintento 401 e `Idempotency-Key`. |
| URL base actual | `http://localhost:8000/api/v1` por defecto (`VITE_API_URL`). |
| Autenticación del frontend | Login/registro reales, access token en memoria y recuperación de sesión con refresh cookie. |
| Documentación existente | `Frontend/docs/documentacion-sprints.md` (sprints del frontend). |
| Ahorro en el frontend | Metas y fondo principal tienen UI separada; el fondo consume aportes y retiros, muestra historial combinado y permite anular solo aportes. |

Integración frontend/backend resultante:

1. El frontend distingue gastos, aportes y retiros de ahorro; la API conserva
   esa semántica: ni `savings_transfer` ni `savings_withdrawal` son gasto, y el
   retiro solo pertenece al fondo principal.
2. El Dashboard consume `available_money` del backend, que resta los aportes
   netos (aportes − retiros) a metas y fondo; no recalcula el disponible a partir
   de una página.
3. Los IDs son UUID en todos los recursos y las claves de React usan string.
4. Los nombres en español se traducen en `services/adapters.js`; el contrato
   mantiene `snake_case` en inglés.
5. La URL base es `/api/v1` mediante `VITE_API_URL`.
6. El refresh token viaja en cookie `HttpOnly` + CSRF; el access token vive solo
   en memoria.
7. Reportes y Dashboard usan meses calendario completos, no el mes truncado a
   hoy.

### 1.1 Clasificación del estado

**Implementado en código**

- Proyecto Django, settings `base`/`dev`/`test`/`prod`, PostgreSQL vía
  `DATABASE_URL`, DRF, SimpleJWT, CORS y configuración de cookies.
- Modelo `User` con email como login, `UserManager`, normalización de email,
  validación y normalización de `full_name`, y constraints declaradas.
- Modelos abstractos `UUIDModel`, `TimeStampedModel` y `BaseModel`; no crean
  tablas por sí mismos.
- Manejador global de excepciones con formato uniforme y códigos de contrato.
- Paginación estándar (`page`/`page_size`, máximo 100) y rutas raíz `/api/v1/`.
- Autenticación completa por JWT en cookie: emisión, rotación, revocación,
  logout, CSRF explícito y vistas de autenticación.
- Endpoints de perfil, cambio de contraseña, desactivación y anonimización.
- Registro completo con categorías predeterminadas y aceptación de términos.
- CRUD de categorías, movimientos, presupuestos y metas; archivado de metas.
- Fondo principal de ahorro: modelo, endpoints de consulta/inicialización,
  aportes, retiros inmutables, anulación lógica de aportes e historial combinado,
  con saldo derivado de `Movement`.
- Aportes a metas y al fondo con `Idempotency-Key`, transacción atómica y
  respuesta reproducible; retiros del fondo con la misma idempotencia y bloqueo
  de fila para impedir sobregiros.
- Anulación lógica (`voided_at`) de movimientos y aportes: la fila se conserva
  para auditoría y deja de participar en todos los cálculos.
- Dashboard y reportes con agregaciones SQL, meses calendario completos y regla
  50/30/20.
- Migraciones de todas las apps, incluidas las migraciones `0002` del fondo y
  las incrementales `movements/0003` y `common/0002` de anulación/retiros.
- Suite de 205 pruebas ejecutada con PostgreSQL 15 efímero, incluidas las
  constraints, transacciones, idempotencia y 43 pruebas del fondo.

**Pendiente de verificación operativa**

- Aplicar las migraciones en PostgreSQL/Supabase y verificar el esquema
  resultante.
- Verificar las variables de producción en Render y los orígenes exactos de
  CORS/CSRF antes del despliegue.
- Repetir la suite contra el PostgreSQL de producción/staging si se requiere una
  validación adicional a la del PostgreSQL efímero.

## 2. Objetivos y no objetivos

### Objetivos

- Backend Django REST Framework modular y mantenible.
- PostgreSQL como única base de datos.
- Autenticación JWT y aislamiento total de datos por usuario.
- Una única fuente de verdad para los movimientos, incluidas las transferencias
  a ahorro.
- Cálculos financieros centralizados y reutilizados por Dashboard, Presupuestos,
  Reportes y Metas.
- Contrato JSON estable y documentado para conectar el frontend.
- Camino de implementación por fases, con tests de las reglas críticas.

### No objetivos de esta arquitectura

- Cambiar el contrato de autenticación JWT/cookies/CSRF ya implementado.
- Añadir una tabla separada para aportes: `Movement` sigue siendo la única fuente
  de verdad.
- Diseñar el despliegue definitivo ni aplicar migraciones a Supabase desde este
  repositorio.
- Implementar funcionalidades fuera del MVP: retiros de metas, cuentas
  bancarias, saldos iniciales, cambio de correo,
  recuperación/verificación de contraseña o correo, exportación de reportes e
  integraciones bancarias externas. Los retiros del fondo principal ya están
  implementados y no se extienden a metas.

## 3. Arquitectura de alto nivel

```mermaid
flowchart LR
    SPA["React SPA<br/>Vite"] -->|HTTPS + JSON<br/>Bearer access + refresh cookie| API["Django REST Framework<br/>/api/v1"]
    API --> AUTH["Autenticación JWT<br/>SimpleJWT"]
    API --> PERM["Permisos y filtrado<br/>por propietario"]
    PERM --> SER["Serializers<br/>validación de forma"]
    SER --> SVC["Servicios de escritura<br/>transaction.atomic"]
    SVC --> IDEMP["Idempotencia<br/>IdempotencyRecord"]
    API --> SEL["Selectores de lectura<br/>agregaciones SQL"]
    SVC --> ORM["Django ORM"]
    SEL --> ORM
    ORM --> PG[("PostgreSQL<br/>NUMERIC, constraints, índices")]
    AUTH --> PG
```

### Capas

1. **HTTP / ViewSet**: recibe la petición, resuelve autenticación, aplica
   permisos, valida parámetros y serializa la respuesta. No contiene cálculos
   financieros.
2. **Serializer**: valida tipos, longitudes, importes y estructura del payload.
   Puede validar relaciones, pero no ejecuta la operación.
3. **Servicio de escritura**: aplica reglas de negocio, verifica propiedad,
   ejecuta transacciones y devuelve el resultado. Las creaciones financieras
   pasan por el servicio de idempotencia.
4. **Selector de lectura**: consultas optimizadas y agregaciones para Dashboard,
   Reportes, presupuestos y metas. Reutiliza las fórmulas de negocio.
5. **Modelo / ORM**: persistencia. Las constraints de PostgreSQL son la última
   línea de defensa.
6. **Base de datos**: integridad referencial, unicidad, índices y tipos decimales.
7. **Idempotencia**: tabla `IdempotencyRecord` y servicio común que arbitra por
   `UNIQUE (user_id, idempotency_key)`, evita duplicados y reproduce la respuesta
   original; no existe una fila de estado intermedio.

## 4. Stack actual

| Componente | Versión / decisión | Estado |
| --- | --- | --- |
| Lenguaje | Python 3.12+ | Instalado y verificado en el entorno local (3.14.3). |
| Framework | Django 5.2 LTS (`5.2.19`) | Instalado y configurado. |
| API | Django REST Framework `3.18.3` | Instalado y configurado. |
| Autenticación | `djangorestframework-simplejwt` `5.5.1` + blacklist | Instalado; settings y endpoints implementados, validados en PostgreSQL de pruebas. |
| Driver PostgreSQL | `psycopg[binary]` `3.3.9` | Instalado. |
| Base de datos | PostgreSQL 15+; Supabase como destino de despliegue | Configurada por `DATABASE_URL`; migraciones generadas y validadas en PostgreSQL 15 efímero; aplicación en Supabase pendiente. |
| CORS | `django-cors-headers` `4.9.0` | Instalado y configurado. |
| Servidor WSGI | Gunicorn `25.1.0` | Instalado para producción. |
| OpenAPI | `drf-spectacular` (opcional) | No instalado. |
| Tests | Runner de Django (`SimpleTestCase`/`TestCase` + `APIClient`) | 205 pruebas ejecutadas con PostgreSQL 15 efímero, incluidas constraints, transacciones, idempotencia y fondo principal. |
| Lint/formato | Ruff (opcional) | No instalado. |

Las dependencias están fijadas en `Backend/requirements.txt`. Las decisiones de
producto y seguridad ya están cerradas en los documentos; las únicas
definiciones abiertas son las de cumplimiento de §14 y no bloquean el desarrollo
del MVP. No se añaden paquetes como parte de esta actualización documental.

## 5. Estructura actual del backend

```text
Backend/
├── manage.py
├── requirements.txt              # dependencias fijadas
├── .env.example                  # variables, sin secretos reales
├── README.md
├── config/
│   ├── __init__.py
│   ├── urls.py                   # rutas raíz y /api/v1
│   ├── asgi.py
│   ├── wsgi.py
│   └── settings/
│       ├── __init__.py
│       ├── base.py               # configuración común
│       ├── dev.py                # DEBUG, CORS local
│       ├── prod.py               # seguridad y HTTPS
│       └── test.py               # base de test aislada
├── apps/
│   ├── __init__.py
│   ├── common/
│   │   ├── models.py             # UUIDModel, TimeStampedModel, BaseModel (abstractos)
│   │   ├── exceptions.py         # errores de dominio implementados
│   │   ├── exception_handler.py  # JSON de error uniforme
│   │   ├── idempotency.py        # replay/conflicto de Idempotency-Key
│   │   ├── pagination.py         # paginación estándar
│   │   ├── permissions.py        # permisos de cuenta activa
│   │   ├── mixins.py             # mixins de listados
│   │   ├── validators.py         # montos, periodos, fechas
│   │   └── tests/
│   ├── users/
│   │   ├── models.py             # User personalizado
│   │   ├── managers.py           # UserManager
│   │   ├── serializers.py        # serializers de auth/perfil
│   │   ├── views.py              # auth, perfil y cuenta
│   │   ├── urls.py               # rutas /auth y /users
│   │   ├── services.py           # registro, contraseña y baja
│   │   ├── tokens.py             # cookies y JWT
│   │   ├── migrations/           # 0001_initial.py
│   │   └── tests/
│   ├── categories/
│   │   ├── models.py             # Category
│   │   ├── serializers.py
│   │   ├── views.py
│   │   ├── urls.py
│   │   ├── services.py
│   │   ├── migrations/           # 0001_initial.py
│   │   └── tests/
│   ├── movements/
│   │   ├── models.py             # Movement (FK de meta/fondo y shape CHECK)
│   │   ├── serializers.py
│   │   ├── views.py
│   │   ├── urls.py
│   │   ├── services.py           # persist_movement y creación/edición
│   │   ├── selectors.py          # listados y totales
│   │   ├── migrations/           # 0001_initial.py, 0002_movement_savings_fund.py y 0003 (anulación/retiros)
│   │   └── tests/
│   ├── budgets/
│   │   ├── models.py             # Budget
│   │   ├── serializers.py
│   │   ├── views.py
│   │   ├── urls.py
│   │   ├── services.py
│   │   ├── selectors.py          # consumo y resumen
│   │   ├── migrations/           # 0001_initial.py
│   │   └── tests/
│   ├── savings/
│   │   ├── models.py             # SavingsGoal y SavingsFund
│   │   ├── serializers.py
│   │   ├── views.py              # metas, aportes y fondo
│   │   ├── urls.py
│   │   ├── services.py           # metas, aportes e inicialización del fondo
│   │   ├── selectors.py          # progreso, resumen y saldo del fondo
│   │   ├── migrations/           # 0001_initial.py y 0002_savingsfund.py
│   │   └── tests/
│   └── analytics/
│       ├── models.py             # sin modelos
│       ├── views.py              # dashboard y reportes (solo lectura)
│       ├── urls.py
│       ├── serializers.py        # forma de salida
│       ├── selectors.py          # agregaciones por rango
│       └── tests/
└── (la documentación oficial vive en /docs/backend, fuera de Backend/)
```

Los módulos implementan la lógica de negocio; no quedan scaffolds de las fases
financieras. Todas las apps financieras tienen migración inicial; las migraciones `0002`
añaden el fondo y las incrementales `movements/0003` y `common/0002` añaden la
anulación lógica, el tipo de retiro y su operación de idempotencia. Las
migraciones se aplicaron en PostgreSQL 15 efímero durante las pruebas; su
aplicación a Supabase sigue el procedimiento operativo.

### 5.1 Responsabilidad de cada app

| App | Responsabilidad | Modelos |
| --- | --- | --- |
| `users` | Usuario, autenticación, perfil, contraseña, términos y baja de cuenta. | `User` |
| `categories` | Catálogo privado, categorías predeterminadas y clasificación 50/30/20. | `Category` |
| `movements` | Registro financiero y persistencia común de ingresos, gastos, aportes y retiros; anulación lógica; la creación de aportes y retiros se orquesta desde `savings`. | `Movement` |
| `budgets` | Límites mensuales y consumo. | `Budget` |
| `savings` | Metas, fondo principal, aportes, retiros y anulación de aportes (orquesta `Movement`). | `SavingsGoal`, `SavingsFund` |
| `analytics` | Dashboard y reportes; sin escritura. | Ninguno |
| `common` | Base abstracta, idempotencia, permisos, paginación, errores y validadores. | `IdempotencyRecord` |

### 5.2 Dependencias y orden entre apps

```text
users                         (User; base de todas las relaciones)
categories                    -> users
savings                       -> users
movements                     -> users, categories, savings
budgets                       -> users, categories
                                 (el consumo de lectura usa movements)
common.IdempotencyRecord      -> users (infraestructura; sin FK a Movement)
analytics                     -> todos los modelos anteriores (solo lectura)
```

La dependencia no es simétrica entre modelos y servicios:

- **Modelos:** `Movement` referencia `Category`, `SavingsGoal` y `SavingsFund`;
  `Budget` referencia `Category`; `SavingsGoal` y `SavingsFund` referencian
  `User`. Por eso `movements` depende de modelos de `categories`/`savings`, y
  `budgets` depende de `categories`. `IdempotencyRecord` depende solo de `User`;
  no tiene FK a `Movement`.
- **Servicios:** `savings.services` llama a `movements.services` para persistir
  los aportes a metas, los aportes al fondo y los retiros. `movements.services`
  **no** importa `savings.services`; el bloqueo del fondo se resuelve dentro del
  propio servicio de movimientos mediante referencia dinámica.
- El ciclo se rompe con referencias por string (`"savings.SavingsGoal"`,
  `"savings.SavingsFund"`, `"categories.Category"`) y con llamadas internas
  dentro del servicio de movimientos. No se importan modelos de `savings` en el
  nivel superior de `movements.models`.
- `analytics` solo importa modelos y selectores; nunca es importado por las apps
  de escritura.

**Secuencia de implementación y migraciones**

| Orden | Modelo / entregable | Dependencia | Migración |
| --- | --- | --- | --- |
| 1 | `User` + modelos base | Ninguna; los bases son abstractos y no crean tablas. | Primera migración de `users`; debe existir antes de cualquier tabla financiera. |
| 2 | `Category` | `User`. | Migración de `categories` posterior a `users`. |
| 3 | `SavingsGoal` | `User`. | `savings/0001_initial.py`. |
| 4 | `SavingsFund` | `User`. | `savings/0002_savingsfund.py`. |
| 5 | `Movement` + `IdempotencyRecord` | `Category`, `SavingsGoal`, `SavingsFund` y `User`; la idempotencia se apoya en `User` y se usa en la misma transacción que `Movement`. | `movements/0001`, `movements/0002_movement_savings_fund`, `movements/0003` (anulación/retiros) y `common/0001`/`0002`. |
| 6 | `Budget` | `Category` para el esquema; `Movement` para calcular consumo. Aunque no tiene FK a `Movement`, se implementa después para probar sus selectores y totales. | `budgets/0001_initial.py`. |
| 7 | Aportes a metas, aportes y retiros del fondo, y anulación de aportes | `Movement`, `SavingsGoal` y `SavingsFund`. No crea una tabla de aportes ni de retiros. | Sin migración adicional: el tipo y la forma están en `movements/0003`. |
| 8 | Analítica, dashboard y reportes | Todos los modelos anteriores. No crea modelos. | Sin migración. |

La autenticación JWT/cookies/CSRF es transversal a todos los recursos y está
implementada y probada. El registro con categorías predeterminadas está
habilitado y crea el catálogo en la misma transacción.

## 6. Servicios y selectores

### 6.1 Servicios de escritura

| Servicio | Operación | Transacción |
| --- | --- | --- |
| `users.services.register_user` | Crea usuario, registra `terms_accepted_at` y crea las categorías predeterminadas del catálogo. | Sí. |
| `users.services.change_password` | Verifica contraseña actual y guarda el hash. | Sí. |
| `users.services.deactivate_account` | Desactiva, revoca refresh tokens y conserva datos. | Sí. |
| `users.services.anonymize_account` | Anonimiza identidad y conserva la fila propietaria y la historia. | Sí. |
| `common.idempotency.run_idempotent` | Reproduce una respuesta confirmada o ejecuta el callback de creación y persiste movimiento + respuesta en la misma transacción. | Sí. |
| `categories.services.create_category` | Valida nombre/tipo y captura duplicados. | Sí. |
| `movements.services.persist_movement` | Servicio común interno: valida forma, resuelve relaciones y persiste el `Movement`; no se expone por HTTP. | Participa en la transacción del llamador. |
| `movements.services.create_income_expense` | Crea `income` o `expense` y rechaza los tipos de ahorro; es el servicio del endpoint `POST /movements/`. | Sí. |
| `movements.services.create_savings_transfer` | Crea un `savings_transfer` con exactamente una meta activa o el fondo, sin categoría; solo lo llama `savings.services`. | Sí. |
| `movements.services.create_savings_withdrawal` | Crea un `savings_withdrawal` del fondo con motivo obligatorio; solo lo llama `savings.services` después de bloquear y validar el saldo. | Participa en la transacción del llamador. |
| `movements.services.update_movement` | Edita campos permitidos sin cambiar el tipo; rechaza retiros y bloquea el fondo al cambiar un aporte. | Sí. |
| `movements.services.delete_movement` | Anula lógicamente (`voided_at`); rechaza retiros y bloquea/valida el fondo al anular un aporte. | Sí. |
| `movements.services.void_fund_transfer` | Anula un aporte al fondo con el fondo bloqueado y rechaza si el saldo quedaría negativo. | Sí. |
| `budgets.services.create_budget` | Valida categoría de gasto, periodo y duplicado. | Sí. |
| `savings.services.create_goal` | Crea meta y valida unicidad activa. | Sí. |
| `savings.services.contribute` | Orquesta el aporte a una meta: valida que no esté archivada y llama a `movements.services.create_savings_transfer`. | Sí. |
| `savings.services.initialize_fund` | Crea el fondo único del usuario de forma idempotente; si hay carrera, relee el confirmado. | Sí. |
| `savings.services.contribute_to_fund` | Inicializa el fondo si hace falta y crea el `savings_transfer` al fondo. | Sí. |
| `savings.services.withdraw_from_fund` | Bloquea la fila del fondo, revalida el saldo y crea el `savings_withdrawal`; impide sobregiros concurrentes. | Sí. |
| `savings.services.void_fund_contribution` | Valida propiedad/tipo y delega la anulación lógica del aporte en `movements.services`. | Sí. |
| `savings.services.archive_goal` | Archiva sin borrar movimientos. | Sí. |

Los servicios reciben siempre `user` como argumento, nunca toman un `user_id` del
payload. Las creaciones financieras reciben además `idempotency_key`; el servicio
de idempotencia verifica la propiedad del registro y que el fingerprint coincida.
Devuelven instancias de modelo o lanzan errores de dominio.

**Estado:** los servicios están implementados y cubiertos por pruebas de API y de
base de datos. `initialize_fund` arbitra la creación concurrente con
`UNIQUE (user_id)` y `contribute_to_fund` garantiza que el fondo exista antes de
crear el movimiento. `withdraw_from_fund` bloquea `SavingsFund` con
`select_for_update()` durante la validación y la inserción; la anulación de un
aporte usa el mismo bloqueo para que no compita con un retiro.

### 6.2 Selectores de lectura

| Selector | Devuelve | Uso |
| --- | --- | --- |
| `movements.selectors.aggregate_totals` / `savings_accumulated` | Ingresos, gastos, aportes brutos, retiros brutos, ahorro neto, balance y disponible; ahorro histórico neto. | Listado, dashboard y reportes. |
| `budgets.selectors.budget_consumption` | Gasto por presupuesto, restante, porcentaje y estado. | Presupuestos. |
| `savings.selectors.goals_queryset` / `goal_summary` | Ahorrado, restante, porcentaje, estado y nº de aportes. | Metas y reportes. |
| `savings.selectors.funds_queryset` / `get_fund` | Saldo, aportes/retiros y sus contadores/fechas del fondo. | Fondo principal. |
| `analytics.selectors.dashboard_summary` | Resumen mensual completo + recientes. | Dashboard. |
| `analytics.selectors.report_overview` | Serie mensual, categorías, evolución y regla 50/30/20. | Reportes. |

**No debe existir más de una implementación de una misma fórmula.** Por ejemplo,
el gasto consumido de un presupuesto se calcula en
`budgets.selectors.budget_consumption` y se reutiliza en el resumen y en los
tests.

### 6.3 Frontera entre serializer, servicio y base de datos

| Nivel | Qué valida |
| --- | --- |
| Serializer | Tipos, campos obligatorios, importes > 0, longitudes, formato de fecha/periodo, UUID válidos. |
| Servicio | Propiedad de categoría/meta/fondo, coherencia de tipo, meta activa, destino único de la transferencia o del retiro, saldo suficiente, inmutabilidad del retiro, duplicados de negocio, reglas de edición y anulación. |
| PostgreSQL | PK, FK, `CHECK` de forma (incluye `savings_withdrawal` solo con fondo), importes, periodos, unicidad, `PROTECT`. |

Las constraints de base de datos no reemplazan la validación de API: la base
protege la integridad aunque otro proceso escriba directamente.

## 7. Flujo de una petición

### 7.1 Escritura (ejemplo: aporte a una meta)

```mermaid
sequenceDiagram
    participant F as Frontend
    participant V as SavingsView
    participant I as common.idempotency
    participant S as savings.services
    participant M as movements.services
    participant DB as PostgreSQL

    F->>V: POST /savings-goals/{id}/contributions/<br/>Idempotency-Key
    V->>V: JWT, permisos, serializer
    V->>I: execute(user, key, operation, fingerprint, callback)
    I->>DB: SELECT IdempotencyRecord
    alt existe y el fingerprint coincide
        I-->>V: response_status + response_body
        V-->>F: respuesta original + Idempotent-Replay
    else no existe
        I->>S: add_contribution(user, goal_id, data)
        S->>DB: SELECT goal FOR UPDATE
        S->>S: valida propietario y no archivada
        S->>M: create_savings_transfer(user, goal, amount, date)
        M->>M: persist_movement(...)
        M->>DB: INSERT Movement(category=NULL, goal=...)
        S->>DB: consulta progreso
        S-->>I: movement + goal
        I->>DB: INSERT IdempotencyRecord(response)
        Note over I,DB: Movement + registro se confirman juntos
        I-->>V: resultado
        V-->>F: 201 JSON
    else existe y el fingerprint difiere
        I-->>V: 409 idempotency_conflict
        V-->>F: error uniforme
    end
    Note over I,DB: Si el INSERT choca con UNIQUE, la transacción perdedora revierte el Movement y consulta el registro confirmado en una transacción nueva.
```

La transacción abarca la creación del movimiento, la consulta de progreso y la
inserción del registro idempotente completo. No existe una fila intermedia.
Si dos peticiones concurrentes usan la misma clave, PostgreSQL serializa el
`INSERT` por `UNIQUE (user_id, idempotency_key)`: una confirma; la otra recibe
`IntegrityError`, sale del bloque atómico y, en una transacción nueva, reproduce
la respuesta confirmada o devuelve `409 idempotency_conflict` si el payload
difiere. Si la primera revirtió, la inserción de la segunda no encuentra
conflicto y la operación se completa. No se promete un 409 de «procesamiento en
curso». El `SELECT ... FOR UPDATE` evita que la meta se
archive entre la validación y la inserción; el archivado compite por la misma
fila. El flujo de `POST /movements/` es equivalente, con callback
`create_income_expense` y sin validación de meta. El flujo de
`POST /savings-fund/contributions/` es análogo: inicializa el fondo si no existe
y crea el `Movement` con `savings_fund`, sin meta ni categoría. El flujo de
`POST /savings-fund/withdrawals/` bloquea primero la fila del fondo, revalida el
saldo contra los movimientos activos, crea el `savings_withdrawal` y confirma el
registro idempotente en la misma transacción. Dos retiros concurrentes se
serializan por ese bloqueo. La anulación de un aporte al fondo usa el mismo
bloqueo y comprueba que el saldo no quede negativo.

### 7.2 Lectura (ejemplo: Dashboard)

1. El ViewSet valida `period` y `recent_limit`.
2. `analytics.selectors.dashboard_summary` ejecuta agregaciones SQL filtradas
   por `user_id` y rango.
3. Se reutilizan totales de movimientos, consumo de presupuestos, progreso de
   metas y regla 50/30/20.
4. El serializer de salida convierte `Decimal` a string con 2 decimales.
5. No se envía el `user_id` en la respuesta.

### 7.3 Mapeo de endpoints a apps

| Endpoint | App |
| --- | --- |
| `/auth/*`, `/users/me/*` | `users` |
| `/categories/*` | `categories` |
| `/movements/*` | `movements` + `common.idempotency`; `POST` solo `income`/`expense` |
| `/budgets/*` | `budgets` |
| `/savings-goals/*`, `/savings-fund/*` | `savings` + `movements` + `common.idempotency`; canales de aportes, retiros, anulación de aportes e historial combinado. |
| `/dashboard/*`, `/reports/*` | `analytics` |

## 8. Configuración Django actual

### 8.1 Settings

| Ajuste | Valor propuesto | Razón |
| --- | --- | --- |
| `AUTH_USER_MODEL` | `users.User` | Usuario con email, definido antes de la primera migración. |
| `DEFAULT_PERMISSION_CLASSES` | `IsAuthenticated` | Todo cerrado por defecto; solo auth es público. |
| `DEFAULT_AUTHENTICATION_CLASSES` | `JWTAuthentication` | API stateless. |
| `DEFAULT_PAGINATION_CLASS` | `PageNumberPagination` | Paginación estándar documentada. |
| `PAGE_SIZE` | `20` | Valor moderado. |
| `PAGE_SIZE_QUERY_PARAM` | `page_size` | Permitir 1–100. |
| `EXCEPTION_HANDLER` | Handler propio | Formato de error uniforme. |
| `TIME_ZONE` | `America/Bogota` | Fecha de negocio y presentación de timestamps. |
| `USE_TZ` | `True` | `timestamptz` en UTC. |
| `USE_I18N` | `True` | Textos y locale. |
| `LANGUAGE_CODE` | `es-co` | Mensajes de validación en español. |
| `ATOMIC_REQUESTS` | `False` | Transacciones explícitas en servicios, no en cada GET. |
| `CONN_MAX_AGE` | `60` | Reutilización de conexiones en producción. |
| `DEFAULT_AUTO_FIELD` | `BigAutoField` (irrelevante) | Todas las PK son UUID explícitas. |
| `SECURE_*` | Activos en `prod.py` | HTTPS/HSTS. |
| `CORS_ALLOWED_ORIGINS` | Lista desde entorno | Solo el frontend autorizado. |
| `CORS_ALLOW_CREDENTIALS` | `True` | Necesario para la cookie de refresh. |
| `CORS_ALLOW_HEADERS` | Incluye `Authorization`, `Content-Type`, `Idempotency-Key`, `X-CSRFToken` | Headers usados por el SPA. |
| `CSRF_TRUSTED_ORIGINS` | Lista desde entorno | Necesario para refresh/logout con cookie. |
| `CSRF_COOKIE_HTTPONLY` | `False` | El SPA debe leer la cookie para `X-CSRFToken`. |
| `CSRF_COOKIE_SECURE` | `True` en producción | HTTPS. |
| `REFRESH_COOKIE_*` | Configuración propia | `HttpOnly`, `Secure`, `SameSite`, `Path` y edad. |
| `IDEMPOTENCY_TTL_HOURS` | `24` | Expiración de claves de idempotencia. |

Los valores comunes ya están aplicados en `config/settings/base.py`; `prod.py`
valida los secretos y orígenes críticos y activa HTTPS/HSTS/cookies seguras. La
emisión y validación de cookies de autenticación está implementada en
`apps/users/tokens.py`; la validación PostgreSQL de la migración sigue pendiente.

### 8.2 JWT

La configuración siguiente está aplicada en `base.py`; las vistas de login,
refresh, logout y CSRF, la cookie `HttpOnly`, la rotación/blacklist y la
validación CSRF explícita están implementadas en `apps/users/`.

```python
SIMPLE_JWT = {
    "ACCESS_TOKEN_LIFETIME": timedelta(minutes=15),
    "REFRESH_TOKEN_LIFETIME": timedelta(days=7),
    "ROTATE_REFRESH_TOKENS": True,
    "BLACKLIST_AFTER_ROTATION": True,
    "UPDATE_LAST_LOGIN": True,
    "CHECK_REVOKE_TOKEN": True,
    "AUTH_HEADER_TYPES": ("Bearer",),
}
```

- `rest_framework_simplejwt.token_blacklist` debe estar en `INSTALLED_APPS`.
- Como el login es por correo, se requiere un `TokenObtainPairSerializer`
  personalizado que resuelva `email` y devuelva también `user`, en lugar del
  login por `username` de SimpleJWT.
- El registro y el login devuelven `user`, `access`, `token_type` y `expires_in`
  en JSON. **No devuelven `refresh` en el cuerpo.**
- El refresh token se entrega en una cookie `HttpOnly` (nombre
  `refresh_token`), `Secure` en producción, con `Path=/api/v1/auth/` y
  `SameSite=Lax` o `None; Secure` según el despliegue. El access token se
  mantiene solo en memoria en el SPA.
- El refresh y el logout leen la cookie y exigen `X-CSRFToken`, validado contra
  la cookie `csrftoken` de Django. Se implementan vistas propias; no se acepta el
  refresh en el cuerpo.
- `GET /auth/csrf/` establece/renueva la cookie CSRF. El SPA la lee (no es
  `HttpOnly`) y envía el header.
- Al rotar, el refresh anterior se agrega a la lista negra. Logout revoca el
  refresh actual y borra la cookie.
- El refresh no se guarda en `localStorage` ni en `sessionStorage`.
- `JWTAuthentication` debe rechazar usuarios con `is_active=False`; así una
  desactivación o anonimización invalida el acceso en la siguiente petición,
  además de la revocación de refresh tokens.

### 8.3 Variables de entorno

Nombres propuestos, sin valores reales:

```text
DJANGO_SECRET_KEY=
DJANGO_DEBUG=false
DJANGO_ALLOWED_HOSTS=localhost,127.0.0.1
DATABASE_URL=postgresql://usuario:clave@localhost:5432/finanzaspro
CORS_ALLOWED_ORIGINS=http://localhost:5173
CSRF_TRUSTED_ORIGINS=http://localhost:5173
JWT_SIGNING_KEY=
REFRESH_COOKIE_SECURE=false
REFRESH_COOKIE_SAMESITE=Lax
CSRF_COOKIE_SAMESITE=Lax
IDEMPOTENCY_TTL_HOURS=24
```

`REFRESH_COOKIE_SECURE` debe ser `true` en producción. Si frontend y API están
en sitios distintos, `REFRESH_COOKIE_SAMESITE=None` exige HTTPS. No se debe
versionar `.env`. Se versiona `.env.example` sin secretos.

En producción, `config/settings/prod.py` exige `DJANGO_SECRET_KEY` (mínimo 32
caracteres y sin placeholders), `DATABASE_URL` con esquema PostgreSQL y host/base
válidos, `DJANGO_ALLOWED_HOSTS`, `CORS_ALLOWED_ORIGINS` y
`CSRF_TRUSTED_ORIGINS`. Los orígenes deben ser exactos: no se admiten comodines,
credenciales, rutas ni barra final. El arranque falla de forma explícita si falta
un valor o no cumple el formato; los valores no se registran en logs.

## 9. Seguridad

### 9.1 Autenticación y sesión

- JWT con access token corto y refresh rotativo.
- Refresh token en cookie `HttpOnly`, `Secure` en producción y `Path`
  restringido; access token solo en memoria. No se usa `localStorage` para el
  refresh.
- CSRF double-submit para refresh/logout: cookie `csrftoken` + header
  `X-CSRFToken`. CORS con credenciales y origen explícito.
- Contraseñas con hashing de Django y validadores (`MinimumLengthValidator`,
  `CommonPasswordValidator`, `NumericPasswordValidator`,
  `UserAttributeSimilarityValidator`).
- Login con mensaje genérico para no revelar existencia de correos; una cuenta
  inactiva responde como credenciales inválidas.
- Throttling por IP y por cuenta normalizada en `/auth/login/` (10/min por IP y
  5/min por cuenta), `/auth/refresh/` (30/min), `/auth/logout/` (30/min) y
  `/auth/csrf/` (60/min); tasas configurables en
  `REST_FRAMEWORK['DEFAULT_THROTTLE_RATES']`. La clave de cuenta almacena solo un
  hash SHA-256 del email normalizado.
- El cambio de contraseña invalida access tokens anteriores mediante
  `CHECK_REVOKE_TOKEN=True` de SimpleJWT, sin añadir campos a `User`.
- No registrar tokens, contraseñas, cookies ni payloads sensibles en logs.
- En producción: HTTPS, HSTS, `DEBUG=False`, `ALLOWED_HOSTS` cerrado, cookies
  `Secure`, `CSRF_TRUSTED_ORIGINS` y CORS con lista explícita.
- La desactivación/anonimización revoca refresh tokens; el access token deja de
  servir porque la autenticación verifica `is_active`.

### 9.2 Autorización por propietario

- Todos los recursos heredan de un mixin que filtra por `request.user`.
- `get_queryset()` nunca devuelve filas de otro usuario.
- Los IDs de otro usuario responden **404**, no 403, para no confirmar su
  existencia.
- El payload nunca contiene `user_id`; si se envía, se ignora o se rechaza.
- Al crear/editar, las relaciones se resuelven con:
  ```python
  get_object_or_404(Category, id=category_id, user=request.user)
  get_object_or_404(SavingsGoal, id=goal_id, user=request.user)
  SavingsFund.objects.get_or_create(user=request.user)
  ```
- El fondo nunca se busca por un ID enviado por el cliente: es siempre el fondo
  del usuario autenticado.
- Se prohíbe usar `Model.objects.get(id=...)` sin el filtro de usuario en
  cualquier vista o servicio de negocio.
- Tests obligatorios de IDOR: usuario A intenta leer, editar, borrar, anular,
  aportar o retirar en recursos de B.

### 9.3 Validación de datos

- Importes con `DecimalField(max_digits=14, decimal_places=2)` y validador
  `> 0`; rechazar `NaN`, `Infinity`, negativos y más de 2 decimales.
- `Category.kind` contra `Movement.movement_type`.
- `Category.kind = expense` para presupuestos.
- Meta del mismo usuario y no archivada; fondo siempre del usuario autenticado.
- Exactamente un destino de ahorro por transferencia (meta o fondo). Un retiro
  exige únicamente el fondo, sin categoría ni meta, con importe ≤ saldo y motivo
  no vacío.
- Periodo `YYYY-MM` válido; rango de reportes `to >= from`; presets mensuales
  calculados como meses calendario completos.
- Descripciones con longitud y `TRIM`; `SavingsGoal.description` máximo 2000.
- UUID válidos en rutas, QuerySets e `Idempotency-Key`.
- Límites de `page_size` y `recent_limit`.
- `accept_terms` obligatorio y `true` en el registro; fecha fijada por el
  servidor.
- Contraseña actual en desactivación/anonimización y confirmación explícita en
  la eliminación.
- Fingerprint de idempotencia y unicidad de la clave por usuario.

### 9.4 Integridad y transacciones

- `transaction.atomic()` en todos los servicios de escritura.
- `select_for_update()` sobre la meta al crear/editar un aporte para evitar
  carreras con el archivado.
- `select_for_update()` sobre `SavingsFund` al crear un retiro, editar o anular
  un aporte: el saldo se valida con la fila bloqueada y no se permiten
  sobregiros concurrentes.
- `select_for_update()` sobre la categoría al crear/editar un presupuesto si se
  quiere evitar que cambie de estado mientras se valida.
- Las constraints únicas de negocio (categoría, presupuesto y meta activa) se
  refuerzan capturando `IntegrityError` y devolviendo `409 duplicate_resource`.
  La unicidad de idempotencia se maneja aparte: replay de la respuesta o
  `409 idempotency_conflict`; nunca se traduce a `duplicate_resource`.
- `ProtectedError` se traduce a `409 resource_in_use`.
- El registro de usuario, términos y categorías predeterminadas va en una sola
  transacción.
- La creación del `Movement`, la serialización de la respuesta y la inserción
  del `IdempotencyRecord` completo van en la misma transacción. Una clave
  concurrente se resuelve por `UNIQUE (user_id, idempotency_key)`: la petición
  perdedora hace rollback —incluido su movimiento—, consulta el registro
  confirmado y reproduce la respuesta, o devuelve `409 idempotency_conflict`.
  No existe un estado intermedio ni una respuesta 409 de «procesamiento en curso».
- Si la primera transacción revierte, su registro y su movimiento desaparecen; el
  `INSERT` de la petición concurrente puede confirmarse sin conflicto. Capturar
  `IntegrityError` fuera del bloque atómico y no reutilizar la transacción rota.
- El archivado de una meta y la conservación de sus movimientos son atómicos.
- La anulación de un movimiento es lógica (`voided_at`), no un `DELETE` SQL; los
  retiros son inmutables y no se borran.
- La desactivación/anonimización y la revocación de tokens son atómicas.
- No se usan contadores desnormalizados. Si en el futuro se añaden, cada
  actualización requerirá bloqueo de fila y una prueba de concurrencia.

### 9.5 Errores consistentes

El `exception_handler` global ya está implementado en
`apps/common/exception_handler.py` y transforma:

- errores de serializers → `validation_error` con `details` por campo;
- `NotFound` → `not_found`;
- `PermissionDenied` → `permission_denied`, salvo que la excepción declare un
  código de contrato como `csrf_failed`;
- `AuthenticationFailed`/token inválido → `authentication_required`,
  `invalid_token` o `invalid_credentials`;
- CSRF inválido en refresh/logout → `403 csrf_failed`;
- contraseña actual incorrecta → `400 reauth_failed`;
- errores de dominio (`DuplicateResource`, `ResourceInUse`, `ArchivedGoal`,
  `InsufficientFunds`, `WithdrawalImmutable`, `FundCorrectionBlocked`) →
  `409 duplicate_resource`, `409 resource_in_use`, `409 archived_goal`,
  `400 insufficient_funds`, `409 withdrawal_immutable` y
  `409 fund_correction_blocked`;
- idempotencia: `400 idempotency_key_required`/`invalid_idempotency_key`,
  `409 idempotency_conflict`;
- excepciones no controladas → `500 server_error` con `request_id`, sin stack
  trace ni mensaje interno en la respuesta.

Los códigos declarados por una excepción (`code=` o `default_code`) tienen
prioridad sobre el mapeo genérico por tipo. El handler está cubierto por pruebas
propias y por los casos de error de los endpoints financieros.

Los endpoints de autenticación también usan este formato, no el `detail` por
defecto de SimpleJWT.

## 10. Estrategia de consultas y rendimiento

1. **Agregar en PostgreSQL**, no en Python: `Sum`, `Count`, `TruncMonth`,
   `Coalesce`, filtros por rango.
2. **Evitar N+1** con `select_related("category", "savings_goal", "savings_fund")`
   en listados y `prefetch_related` solo cuando se necesiten colecciones.
3. **Paginación** en movimientos, presupuestos, metas y aportes.
4. **Totales del listado** calculados sobre el queryset filtrado completo, no
   sobre la página.
5. **Índices** definidos en `database-design.md`.
6. **No cachear** en la primera versión. Si se añade caché, invalidar por
   usuario y por mutaciones de movimientos, presupuestos, metas y fondo.
7. Para reportes grandes, medir `EXPLAIN ANALYZE`; los índices propuestos cubren
   usuario + fecha, usuario + tipo + fecha y usuario + categoría + fecha.
8. Las consultas de lectura no deben cargar todos los movimientos del usuario
   para sumarlos en memoria.
9. La tabla de idempotencia se limpia por `expires_at` con una tarea periódica;
   no se consulta en endpoints de lectura.

## 11. Testing

### 11.1 Estado actual

La suite completa tiene **205 pruebas exitosas**, ejecutadas con PostgreSQL 15
efímero y `DJANGO_SETTINGS_MODULE=config.settings.test`. Cubren:

- autenticación, perfil, cuenta, CSRF, cookies, refresh/blacklist y throttling;
- categorías, movimientos, presupuestos, metas, fondo principal, dashboard y
  reportes;
- constraints de forma, unicidad, `PROTECT`, transacciones e idempotencia;
- **43 pruebas específicas del fondo**: `GET` antes de inicializar, `POST`
  idempotente (`201`/`200`), un fondo por usuario, aportes como
  `savings_transfer` sin categoría ni meta, saldo/historial derivados,
  `available_money` vs `net_balance`, aislamiento de presupuestos y metas,
  idempotencia/replay/conflicto, autenticación, aislamiento por usuario y
  coherencia Dashboard/Reportes;
- **26 pruebas de retiros y anulación**: motivo obligatorio, importe ≤ saldo,
  revalidación de saldo, aislamiento, inmutabilidad de retiros, anulación de
  aportes, bloqueo de correcciones que dejarían saldo negativo, fórmula neta,
  historial combinado, idempotencia y concurrencia con PostgreSQL real.

El frontend pasa `npm run lint` y `npm run build`. Las pruebas no usan SQLite:
PostgreSQL es necesario por las constraints con expresiones regulares POSIX.
`makemigrations --check --dry-run` no detecta cambios pendientes y
`manage.py check` no reporta problemas.

### 11.2 Niveles objetivo

| Nivel | Herramienta | Qué prueba |
| --- | --- | --- |
| Unitario de reglas | `TestCase` / funciones puras | Fórmulas de balance, presupuesto, progreso y 50/30/20. |
| Servicios | `TestCase` con base de test | Validaciones, transacciones, duplicados y propiedad. |
| API | `APIClient` de DRF | Códigos HTTP, contrato JSON, permisos y errores. |
| Base de datos | `IntegrityError` / constraints | Checks de forma, unicidad y `PROTECT`. |
| Regresión financiera | Casos con `Decimal` | Que los aportes no contaminen gastos/presupuestos. |
| Concurrencia | Transacciones controladas | Archivado vs aporte, presupuesto duplicado, misma `Idempotency-Key` en paralelo. |

### 11.3 Casos mínimos

- Registro con y sin `accept_terms`, creación de categorías predeterminadas,
  login, refresh por cookie, logout y cambio de contraseña.
- Refresh/logout sin CSRF devuelven `403`; no se acepta refresh en el cuerpo.
- Usuario A no accede a recursos de B (lectura, edición, borrado, aporte).
- Desactivación y anonimización: tokens revocados, login bloqueado, movimientos
  con propietario y datos históricos conservados.
- Crear ingreso/gasto válidos e inválidos por `POST /movements/`.
- `POST /movements/` rechaza `savings_transfer` con `400`; los aportes solo se
  crean por `POST /savings-goals/{id}/contributions/` o
  `POST /savings-fund/contributions/`.
- La restricción de forma impide transferencia con categoría y exige exactamente
  una meta o el fondo.
- `POST /movements/` y aporte sin `Idempotency-Key` fallan; reintento idéntico
  no duplica y reproduce la respuesta; payload distinto devuelve `409
  idempotency_conflict`.
- Dos peticiones concurrentes con la misma clave producen un solo movimiento;
  una confirma y la otra reproduce la respuesta. Si la ganadora revierte, la
  perdedora puede crear el movimiento; no se prueba ni se espera un 409 de
  «procesamiento en curso».
- Crear aporte no modifica gastos ni presupuestos; sí modifica disponible y el
  progreso de la meta o el saldo del fondo.
- `GET /savings-fund/` antes de inicializar no crea fila; `POST` es idempotente y
  el primer aporte inicializa el fondo.
- El aporte al fondo es `savings_transfer` con `category=NULL`,
  `savings_goal=NULL` y `savings_fund=fondo`; no afecta metas.
- El retiro del fondo es `savings_withdrawal` con `category=NULL`,
  `savings_goal=NULL`, `savings_fund=fondo` y motivo en `description`; reduce
  saldo y ahorro neto, aumenta disponible y no altera gastos, presupuestos,
  `net_balance` ni metas. El backend revalida `0 < amount ≤ saldo` con la fila
  del fondo bloqueada.
- El retiro es inmutable: `PATCH`/`DELETE` responden `409 withdrawal_immutable`;
  su anulación nunca es silenciosa.
- La anulación de un aporte es lógica y no crea un retiro; si dejaría el saldo
  negativo responde `409 fund_correction_blocked`.
- `status` de la meta es de solo lectura y se recalcula al crear, editar, aportar
  o anular; no se acepta `status` en POST/PATCH.
- Editar/anular un aporte recalcula el progreso de la meta o el saldo del fondo.
- Presupuesto duplicado devuelve 409.
- Categoría en uso devuelve 409.
- Meta archivada rechaza aportes.
- Totales del Dashboard y Reportes coinciden con los selectores y con el mismo
  mes completo.
- `current_month` de Reportes termina el último día del mes, no hoy.
- Sin ingresos, la regla 50/30/20 devuelve porcentajes 0 y recomendados 0.
- Una sección por encima del porcentaje recomendado devuelve diferencia
  positiva sin recorte.
- Regla 50/30/20 excluye aportes de necesidades/deseos y los incluye en ahorro.
- Importes serializados con dos decimales.

Estos casos están implementados y cubiertos por la suite. Cualquier cambio futuro
en las fórmulas o en la forma de `Movement` debe actualizar estas pruebas.

## 12. Integración con el frontend

La integración está implementada:

1. `request()` en `Frontend/src/services/api.js` ya soporta:
   - base URL `/api/v1`;
   - `Authorization: Bearer`;
   - `credentials: "include"` para refresh/logout y cookies;
   - lectura de la cookie `csrftoken` y envío de `X-CSRFToken`;
   - refresh automático una vez ante `401`;
   - generación/reutilización de `Idempotency-Key` en creaciones financieras;
   - normalización del error `{error: {...}}`.
2. El adaptador de datos mapea:
   - `full_name` ↔ `name`;
   - `description` ↔ `nombre`/`descripcion`;
   - `amount` string ↔ `valor`/`monto`;
   - `movement_type` ↔ `tipo`;
   - `category` objeto ↔ `categoria` string;
   - `period` ↔ `mes`;
   - `target_amount` ↔ `objetivo`;
   - `saved_amount` ↔ `ahorrado`;
   - `deadline` ↔ `fechaLimite`;
   - `available_money` ↔ `disponible`;
   - estados `in_progress/completed/expired` ↔ `en-progreso/completada/vencida`.
3. Los providers mock se reemplazaron por fetching real manteniendo la interfaz
   de contexto.
4. Autenticación y protección de rutas implementadas. El access token vive en
   memoria; al recargar se recupera con la refresh cookie.
5. El Dashboard consume `available_money`; no lo recalcula como ingresos − gastos.
6. `savings_transfer` y `savings_withdrawal` están integrados en el adaptador,
   los contextos y la UI. Metas y fondo principal tienen componentes y acciones
   separados; el fondo muestra historial combinado, formulario de retiro con
   motivo obligatorio y anulación solo para aportes.
7. La categoría personalizada se crea/reutiliza antes de enviar el movimiento; no
   se acepta una categoría por nombre.
8. `.env` usa `http://localhost:8000/api/v1`.
9. CORS con credenciales y `CSRF_TRUSTED_ORIGINS` se configuran por entorno.
10. Reportes consume los agregados del backend y usa meses calendario completos.

### 12.1 Riesgos de integración y mitigaciones

| Riesgo | Mitigación implementada |
| --- | --- |
| Totales calculados en el cliente | Se consumen los agregados de la API; no se suma solo la página visible. |
| `savings_transfer`/`savings_withdrawal` confundidos con gasto | Tipos propios en el adaptador y la UI; no se reutiliza `gastos`. |
| Retiro eliminable por error | La UI solo muestra anulación en aportes; el backend responde `409 withdrawal_immutable` a `PATCH`/`DELETE`. |
| IDs numéricos vs UUID | Claves de React y comparaciones en string/UUID. |
| Operaciones de contexto síncronas | Convertidas a async con manejo de errores de red. |
| Categoría personalizada | Se crea/reutiliza la categoría primero; no hay endpoint por nombre. |
| Fechas ISO con hora vs `date` | Se envía `YYYY-MM-DD`; no se usa `toISOString()` para la fecha contable. |
| Reporte de mes actual truncado | Presets al último día del mes; el backend no trunca. |
| Refresh en `localStorage` | Cookie `HttpOnly` + CSRF; access token solo en memoria. |
| Doble envío de movimientos | `Idempotency-Key` por acción, reutilizada en reintentos. |
| Fondo y meta mezclados | Endpoints, estado y componentes separados; cada aporte tiene un destino único. |

## 13. Fases de implementación recomendadas

La autenticación es una **condición de entrada**, no un cierre. La implementación
de JWT, refresh token en cookie `HttpOnly`, logout, rotación/blacklist y
protección CSRF comienza en la **fase 1** y se prueba allí, junto con `User` y
los modelos base. No se difiere a la fase 8.

Ningún endpoint financiero protegido de las fases 2–7 se habilita hasta que el
**gate de autenticación de la fase 1** esté operativo y probado: login, refresh
rotativo, logout, validación del access token, cookie `HttpOnly` y CSRF en
refresh/logout. Las fases 2–7 ordenan modelos y dominio; **no autorizan** a
publicar rutas sin autenticación. Cada endpoint protegido debe usar
`IsAuthenticated`, aislamiento por propietario y las pruebas de 401/403/CSRF
correspondientes.

| Fase | Entregable | Estado |
| --- | --- | --- |
| 0 | Línea base: proyecto Django, settings, `User`, modelos base, exception handler | Completada. |
| 1 | `User` + autenticación: JWT, refresh en cookie `HttpOnly`, logout, rotación/blacklist, CSRF, perfil y cuenta | Completada y validada en PostgreSQL 15 efímero. |
| 2 | `Category` + catálogo predeterminado + registro | Completada. |
| 3 | `SavingsGoal` + CRUD y archivado | Completada. |
| 4 | `Movement` + `IdempotencyRecord` + ingresos/gastos | Completada. |
| 5 | `Budget` + consumo mensual | Completada. |
| 6 | Aportes a metas y fondo principal (`SavingsFund`, migraciones `0002`, endpoints de contribuciones), retiros inmutables e anulación lógica de aportes | Completada; aportes y retiros siguen siendo `Movement` sin tabla propia. |
| 7 | Analítica, Dashboard y Reportes | Completada. |
| 8 | Endurecimiento, producción, despliegue e integración del frontend | Frontend integrado, `lint` y `build` correctos. Pendiente: aplicar migraciones en Supabase y verificar la configuración de producción. |

La autenticación se validó con pruebas de API antes de exponer los recursos
financieros. Cada endpoint protegido usa `IsAuthenticated`/`IsActiveAccount` y
aislamiento por propietario. Las fases 6 y 7 no crean una tabla de aportes ni de
retiros; la fase 6 añadió `SavingsFund`, la FK `Movement.savings_fund`, el tipo
`savings_withdrawal` y la anulación lógica `Movement.voided_at`.

## 14. Decisiones pendientes (no bloqueantes)

El diseño del modelo, los endpoints, los cálculos y las decisiones de seguridad
del MVP está cerrado. Quedan dos definiciones de cumplimiento que no impiden
operar el MVP:

1. **Versionado de términos y privacidad.** El MVP registra
   `terms_accepted_at`, pero no la versión aceptada. Si legal exige demostrar la
   versión, se añadirán campos a `User` y al registro. Consecuencia: cambio de
   esquema y del contrato de registro; no afecta la lógica financiera.
2. **Retención legal y purga física.** El MVP desactiva o anonimiza la cuenta y
   conserva la historia bajo la fila anonimizada. Una purga física futura requiere
   un plazo legal y un proceso administrativo transaccional que elimine en orden
   sin dejar movimientos huérfanos. Queda fuera de la API pública del MVP.

No hay decisiones pendientes sobre: moneda (COP), zona horaria
(`America/Bogota`), prefijo (`/api/v1`), refresh en cookie, idempotencia,
categorías predeterminadas, sobreahorro, retiros (fuera del MVP), archivo de
metas, periodos completos, base 50/30/20 sin ingresos ni baja de cuenta.

## 15. Lo que falta

- Aplicar las migraciones en Supabase/PostgreSQL de producción y verificar el
  esquema resultante. No se ejecutó ninguna migración contra Supabase desde este
  repositorio.
- Verificar las variables de producción, CORS/CSRF, cookies `Secure` y HSTS en el
  entorno de despliegue.
- Si se adopta OpenAPI, generarlo y mantenerlo sincronizado con el contrato.
- Las decisiones de cumplimiento de §14 (versionado de términos y retención
  legal) siguen fuera del alcance funcional del MVP.

No quedan módulos financieros pendientes en código: modelos, migraciones,
servicios, selectores, endpoints, pruebas y la integración del frontend están
implementados. Los pendientes anteriores son operativos o de cumplimiento.
