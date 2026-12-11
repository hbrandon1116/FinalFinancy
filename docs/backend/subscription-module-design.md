# Especificación técnica — Módulo de suscripciones, pagos y administración de usuarios

> **Proyecto:** FinalFinancy / FinanzasPro
> **Fecha:** 2026-12-10
> **Estado:** diseño técnico, sin implementación
> **Alcance:** suscripción mensual de 10.000 COP, pagos manuales por Nequi o efectivo, control de acceso financiero, suspensión administrativa, administración de usuarios, auditoría y operación segura.
> **Restricciones respetadas:** este documento es el único archivo creado/actualizado. No se modificó código existente, no se crearon modelos ni migraciones, no se instalaron dependencias, no se alteró configuración de Render/Vercel, no se ejecutó SQL ni migraciones, no se conectó a Supabase, no se tocaron datos de producción y no se hizo commit, push ni despliegue.

## Fuentes de verdad y método

Se leyeron y contrastaron los cuatro documentos canónicos:

- `docs/backend/database-design.md`
- `docs/backend/api-contract.md`
- `docs/backend/business-rules.md`
- `docs/backend/backend-architecture.md`

También se inspeccionaron, en modo lectura:

- Backend: settings (`base`, `dev`, `test`, `prod`), URLs raíz, `requirements.txt`, `.env.example` y README.
- Apps `users`, `common`, `categories`, `movements`, `budgets`, `savings` y `analytics`.
- Autenticación SimpleJWT instalada, específicamente `JWTAuthentication.get_user`, `Token.for_user` y la configuración `CHECK_REVOKE_TOKEN`.
- Frontend: `App.jsx`, `AuthContext`, `ProtectedRoute`, `MainLayout`, `Sidebar`, `api.js`, `finance.js`, `adapters.js`, Login/Registro, `Ajustes`, `vercel.json` y `package.json`.
- Conteo estático de pruebas: 205 métodos `test_` en `Backend/apps/**/tests`.

**Advertencia:** las afirmaciones sobre la ejecución real de las 205 pruebas, el estado de Supabase, las variables de Render/Vercel, la existencia de usuarios reales y el comportamiento exacto de las cookies en producción **no son verificables desde el repositorio**. Se marcan expresamente en este documento. No se ejecutó la suite porque el encargo exige comprobaciones de solo lectura.

---

## Índice

0. [Resumen ejecutivo](#0-resumen-ejecutivo)
1. [Diagnóstico de la arquitectura actual](#1-diagnóstico-de-la-arquitectura-actual)
2. [Diferencias entre documentación y código](#2-diferencias-entre-documentación-y-código)
3. [Arquitectura propuesta](#3-arquitectura-propuesta)
4. [Modelo de datos](#4-modelo-de-datos)
5. [Máquina de estados](#5-máquina-de-estados)
6. [Reglas de negocio completas](#6-reglas-de-negocio-completas)
7. [Contrato de API](#7-contrato-de-api)
8. [Permisos y seguridad](#8-permisos-y-seguridad)
9. [Diseño de frontend](#9-diseño-de-frontend)
10. [Plan de pruebas](#10-plan-de-pruebas)
11. [Plan de migración y despliegue](#11-plan-de-migración-y-despliegue)
12. [Archivos existentes a modificar, en orden](#12-archivos-existentes-a-modificar-en-orden)
13. [Archivos nuevos](#13-archivos-nuevos)
14. [Dependencias, riesgos y decisiones](#14-dependencias-riesgos-y-decisiones)
15. [Plan de implementación por fases](#15-plan-de-implementación-por-fases)
16. [Trazabilidad, supuestos y glosario](#16-trazabilidad-supuestos-y-glosario)

---

<a id="0-resumen-ejecutivo"></a>
## 0. Resumen ejecutivo

### 0.1 Situación actual

El backend es una aplicación Django 5.2 + DRF + SimpleJWT con PostgreSQL, organizada por apps de dominio y con una separación razonable entre vistas, serializers, servicios y selectores. La autenticación, el perfil, las categorías, los movimientos, los presupuestos, las metas de ahorro, el fondo principal, el dashboard y los reportes ya están implementados. El frontend React/Vite consume la API y protege rutas únicamente por sesión.

La brecha principal es que **no existe ningún concepto de suscripción**. Todos los endpoints financieros usan `IsActiveAccount`, que solo comprueba autenticación, `is_active` y `anonymized_at`. Por tanto:

- Un usuario recién registrado obtiene acceso financiero inmediato, sin pago aprobado.
- No hay estados de pendiente, vencido o suspendido.
- No hay pagos, precios, instrucciones de pago ni aprobación manual.
- No hay módulo de administración de usuarios ni API de auditoría.
- No hay recuperación de contraseña; el login muestra un `alert` de “próximo sprint”.
- `User.is_active` se usa para desactivar/anonymizar cuentas, pero no puede representar una suspensión que deba permitir iniciar sesión.
- La constraint `users_user_terms_required` impide crear usuarios normales sin aceptación de términos, aunque la documentación ya contempla cuentas creadas por administración con `terms_accepted_at = NULL`.
- El frontend redirige al dashboard después del registro y no distingue estados de cuenta.

### 0.2 Solución propuesta

Crear una app Django independiente `apps.subscriptions` que gestione:

- Un plan de precio versionado (`SubscriptionPlan`), con 10.000 COP inicial y cambios auditados.
- Una configuración central de pago (`SubscriptionConfiguration`) con datos de Nequi e instrucciones de efectivo. No se inventan números ni datos: la configuración inicial queda vacía y el administrador debe completarla.
- Una suscripción por usuario (`Subscription`), con cobertura por fechas, ancla de facturación, suspensión independiente de `User.is_active` y estado efectivo calculado.
- Pagos manuales (`SubscriptionPayment`) reportados por el usuario o creados por un administrador, aprobados, rechazados o anulados por administración.
- Extensiones/ajustes manuales de vigencia (`SubscriptionExtension`) auditados.
- Una línea de tiempo (`SubscriptionEvent`) para usuario y administración.
- Una bitácora administrativa genérica (`AdminAuditLog`) para creación/edición de usuarios, resets, roles, precios, suspensiones, pagos y configuración.
- Tokens de activación/restablecimiento de contraseña de un solo uso (`PasswordResetToken`) almacenados exclusivamente como hash.

El acceso financiero se protege con `HasActiveSubscription`, una permission DRF que consulta la base de datos en cada petición. No confía en claims del JWT, no permite bypass por `is_staff` y devuelve códigos distintos para pendiente, vencido, suspendido, cancelado, cambio de contraseña requerido y términos pendientes. Todos los endpoints financieros existentes —categorías, movimientos, presupuestos, metas, fondo, dashboard, reportes y cualquier analítica futura— pasan a usarla.

La administración se expone en `/api/v1/admin/...` con `IsAdminUser` (staff activo) y operaciones sensibles con reautenticación, bloqueo de fila, auditoría e idempotencia. Los pagos de suscripción **nunca** se registran como `Movement` ni afectan dashboard, presupuestos, metas, fondo o reportes personales.

### 0.3 Decisiones de diseño más importantes

| Tema | Decisión / estado |
| --- | --- |
| Precio | `SubscriptionPlan` versionado; 10.000 COP inicial; cambio inmediato para pagos nuevos; pagos pendientes conservan el plan con el que se crearon. |
| Primer acceso | Registro crea `Subscription(status=pending)`; no hay trial ni gracia automática; el acceso se activa con el primer pago aprobado. |
| Cuentas existentes | D-01 aprobada: backfill `pending` para todos; las **dos cuentas declaradas** se inicializan con un pago aprobado de 10.000 COP y cobertura desde la fecha oficial de activación. No hay acceso gratuito para propietario ni administrador. |
| Métodos | Solo `nequi` y `cash`; sin tarjeta, transferencia bancaria ni pasarela. |
| Comprobante | No obligatorio; referencia y nota opcionales; no se almacenan archivos en el MVP. |
| Periodo | Fechas inclusivas; cada pago aprobado acredita un mes calendario; renovación temprana se apila después del periodo actual; renovación tardía empieza en la fecha de aprobación. |
| 29/30/31 | Se conserva un día ancla (1–31) y se ajusta al último día del mes destino; el fin de periodo es el día anterior al siguiente ancla. Una renovación tardía reinicia el ancla al día de aprobación. |
| Suspensión | `Subscription.status=suspended` y campos de suspensión; no cambia `User.is_active`; el usuario puede iniciar sesión y ver el mensaje; el acceso financiero se bloquea en cada petición. |
| Reactivación | Vuelve a `active`, `expired` o `pending` según cobertura; no restaura sesiones revocadas. |
| Contraseñas | Django hash; nunca se devuelven; admin no puede leerlas; reset por token de un solo uso con TTL; contraseña temporal opcional con cambio forzado. |
| Aislamiento | `subscriptions` no importa apps financieras; las apps financieras solo importan la permission. Los pagos no crean `Movement`. |
| Administración | API propia `/api/v1/admin`; auditoría inmutable; roles solo superusuario; Django admin queda como riesgo a restringir. |

### 0.4 Entregables incluidos

Este documento contiene los 16 entregables exigidos: diagnóstico, diferencias doc-código, arquitectura propuesta, diagrama de relaciones, modelos/campos, máquina de estados, reglas de negocio, contrato API, permisos/seguridad, pantallas/flujos, plan de pruebas, migración/despliegue, archivos existentes a modificar, archivos nuevos, dependencias/riesgos y plan por fases.

### 0.5 Decisiones de implementación

La decisión **D-01** (tratamiento de las cuentas existentes) ya está **aprobada** y se detalla en §14.4 y §11.3. Las decisiones **D-02 a D-16** siguen pendientes y bloquean la implementación o el despliegue. Las más bloqueantes:

1. Si se permite edición de correo por administración, dado que la documentación actual dice que el cambio de correo está fuera del MVP.
2. Si el rol administrativo sigue siendo `is_staff` o se crea un flag separado; y si se desactiva Django admin en producción.
3. Si se acepta una corrección de extensión con días negativos o solo extensiones positivas.
4. Si la suspensión revoca sesiones (recomendado: sí, pero el login sigue permitido).
5. Si se añade Redis para throttles compartidos entre workers.
6. Si se requiere correo electrónico real para invitaciones/resets o se mantiene entrega manual del token.
7. Si se expondrán estadísticas financieras del usuario en el panel admin (recomendado: no; solo datos de cuenta/suscripción).

---

<a id="1-diagnóstico-de-la-arquitectura-actual"></a>
## 1. Diagnóstico de la arquitectura actual

### 1.1 Stack y estructura

| Elemento | Estado verificado |
| --- | --- |
| Framework | Django 5.2.19 |
| API | Django REST Framework 3.18.3 |
| Autenticación | SimpleJWT 5.5.1, access 15 min, refresh 7 días, rotación y blacklist |
| Base de datos | PostgreSQL vía `DATABASE_URL`, `psycopg[binary]`, `dj-database-url` |
| Zona horaria | `America/Bogota`, `USE_TZ=True` |
| Moneda | COP; importes `DecimalField(max_digits=14, decimal_places=2)` |
| Apps | `common`, `users`, `categories`, `movements`, `budgets`, `savings`, `analytics` |
| Endpoints | 41 rutas a nivel de método en `/api/v1/` (coincide con el contrato actual) |
| Pruebas | 205 métodos `test_` contados estáticamente; ejecución no realizada en este análisis |
| Frontend | React 19, Vite 8, React Router 7; sin framework de pruebas instalado |
| Despliegue inferido | Backend Render; frontend Vercel con rewrite `/api/*` a `https://finalfinancy.onrender.com/api/*` |

### 1.2 Autenticación y sesión

Fortalezas verificadas:

- `User` personalizado con email como identificador, UUID, email normalizado a minúsculas y constraint `email = lower(email)`.
- Refresh token en cookie `HttpOnly` con `Path=/api/v1/auth/`, no en JSON ni en `localStorage`.
- Access token en memoria en el frontend.
- Rotación de refresh con blacklist y `CHECK_REVOKE_TOKEN=True`.
- `JWTAuthentication.get_user` rechaza usuarios inactivos y compara el claim de revocación con el hash MD5 del hash de contraseña actual; por tanto, cambiar la contraseña invalida access tokens ya emitidos. Esto se verificó en la fuente instalada de SimpleJWT.
- Logout y refresh exigen CSRF explícito; login/registro no.
- Throttles de login por IP y por cuenta; la cuenta se guarda como hash SHA-256 del email normalizado.

Limitaciones relevantes para este módulo:

- `User.is_active=False` impide iniciar sesión (SimpleJWT y `authenticate_user`). Por eso la suspensión de suscripción **no puede** usar `is_active`.
- No existe versión de token ni claim de rol; los permisos se resuelven por base de datos, lo cual es correcto para suspensión, pero exige consultar en cada petición.
- No existe recuperación de contraseña ni tokens de un solo uso.
- No existe `must_change_password` ni forma de forzar cambio tras una contraseña temporal.
- El login devuelve solo `user/access/token_type/expires_in`; no hay estado de suscripción.
- El registro devuelve tokens inmediatamente y crea categorías predeterminadas en la misma transacción; no crea suscripción.
- `UserManager.create_user` rechaza usuarios no staff sin `terms_accepted_at`, lo que bloquea la creación manual de usuarios normales desde administración.

### 1.3 Permisos actuales

`apps/common/permissions.py` define:

```python
class IsActiveAccount(IsAuthenticated):
    def has_permission(self, request, view):
        user = request.user
        return bool(
            super().has_permission(request, view)
            and user.is_active
            and user.anonymized_at is None
        )
```

Uso verificado:

- 16 clases de vista financiera usan `[IsActiveAccount]`:
  - `categories/views.py`: 2.
  - `movements/views.py`: 2.
  - `budgets/views.py`: 2.
  - `savings/views.py`: 8.
  - `analytics/views.py`: 2.
- `users/views.py`: perfil, cambio de contraseña y baja usan `[IsAuthenticated]`.
- Vistas públicas de autenticación usan `AllowAny` y desactivan autenticadores.

Consecuencia: cualquier usuario activo, aunque nunca haya pagado, accede a todos los datos financieros. No hay distinción entre usuario con suscripción y usuario sin ella, ni entre suspendido y activo.

### 1.4 Registro y onboarding actual

`RegisterView`:

1. Valida `full_name`, `email`, `password` y `accept_terms`.
2. `register_user` crea el usuario con `terms_accepted_at=timezone.now()` y crea las categorías predeterminadas dentro de una transacción.
3. Emite refresh/access, guarda refresh en cookie y CSRF en cookie.
4. Devuelve 201 con `user/access/token_type/expires_in`.

El frontend, al recibir la sesión, `PublicOnlyRoute` redirige al dashboard. No existe pantalla de pago pendiente. `Ajustes` es solo un título; no hay gestión de suscripción, seguridad ni pagos.

### 1.5 Idempotencia actual

`IdempotencyRecord` protege creaciones financieras:

- Operaciones permitidas por constraint: `create_income_expense`, `create_savings_transfer`, `create_savings_withdrawal`.
- `run_idempotent` exige `Idempotency-Key` UUID, calcula fingerprint de método+operación+path+body, guarda la respuesta completa en la misma transacción y reproduce la respuesta en reintentos.
- La constraint única `(user, idempotency_key)` arbitra carreras.
- El frontend usa `postIdempotente` para movimientos, aportes y retiros; reintenta con la misma clave ante red/5xx.

Limitaciones:

- No se puede reutilizar para operaciones de suscripción sin ampliar el constraint y las choices.
- Guarda el cuerpo completo de la respuesta; si se usa para crear tokens o contraseñas temporales, almacenaría secretos en la tabla de idempotencia. El diseño debe redactar esos cuerpos.
- No protege operaciones administrativas que no son creaciones financieras.

### 1.6 Manejo de errores

`api_exception_handler` normaliza todos los errores a:

```json
{
  "error": {
    "code": "validation_error",
    "message": "Los datos enviados no son válidos.",
    "details": {},
    "request_id": "req_..."
  }
}
```

Mantiene códigos declarados por excepciones DRF si están en `_MESSAGES`. Los códigos nuevos de suscripción/administración deben añadirse allí; de lo contrario se convertirían en `validation_error` o `server_error`.

### 1.7 Frontend actual

- `api.js`: access token en memoria, refresh cookie, CSRF para refresh/logout, reintento único ante 401, `Idempotency-Key` para creaciones financieras, `listarTodo` paginado.
- `AuthContext`: restaura sesión con refresh y `/users/me/`; no conoce suscripción ni rol.
- `ProtectedRoute`: solo comprueba `usuario`; no comprueba suscripción, `must_change_password`, términos ni rol.
- `PublicOnlyRoute`: con sesión redirige siempre a `/dashboard`.
- `Sidebar`: navegación financiera fija; no hay enlace admin ni indicador de suscripción.
- `LoginForm`: “¿Olvidaste tu contraseña?” muestra un `alert` de funcionalidad futura.
- `Registro`: tras crear la cuenta no hay pantalla de pago.
- `Ajustes`: placeholder.
- `vercel.json`: proxy same-origin `/api/*`; esto reduce problemas de cookies/CORS en producción, pero el backend sigue validando `CSRF_TRUSTED_ORIGINS` y `ALLOWED_HOSTS`.

### 1.8 Operación y deuda técnica

- No hay `CACHES` configurado; DRF usa `LocMemCache` por proceso. Con más de un worker de gunicorn, los throttles no se comparten. El `gunicorn.conf.py` usa por defecto 1 worker y 6 hilos, pero esto es un riesgo al escalar.
- No hay `EMAIL_BACKEND` ni envío de correo; las invitaciones/resets deben entregarse manualmente o añadir un proveedor.
- No hay OpenAPI (`drf-spectacular` u otro) aunque el contrato menciona documentación OpenAPI pública.
- Django admin está instalado en `/admin/`; no hay clases `admin.py` personalizadas ni auditoría de acciones de Django admin. Un superusuario podría modificar datos sin pasar por la API auditada.
- No hay tareas programadas; la expiración lógica puede calcularse en lectura, pero conviene un comando diario para mantener `status` y emitir eventos.
- El README del backend está desactualizado respecto del estado real (ver §2).

### 1.9 Conclusión del diagnóstico

La base financiera y de autenticación es sólida para el MVP actual, pero el control de acceso es binario (activo/inactivo) y no existe dominio de suscripción ni administración. El módulo nuevo debe añadirse como una capa de autorización y un dominio separado, sin reescribir los cálculos financieros ni mezclar pagos de suscripción con `Movement`. La mayor parte del trabajo es de modelo, permisos, estados, API administrativa, auditoría y UX; no de cálculos contables.

---

<a id="2-diferencias-entre-documentación-y-código"></a>
## 2. Diferencias entre documentación y código

La siguiente tabla contrasta afirmaciones de los documentos con el código real. “Verificado” significa inspección directa del repositorio; “no verificado” significa que depende de producción o de ejecución y no puede confirmarse desde aquí.

| # | Documento y sección | Lo que afirma | Realidad en código | Impacto / acción |
| --- | --- | --- | --- | --- |
| D1 | `database-design.md` §4.1 | `terms_accepted_at` puede ser `NULL` solo para cuentas creadas por administración. | La constraint `users_user_terms_required` solo permite `terms_accepted_at IS NOT NULL OR is_staff = true`. `UserManager.create_user` también rechaza no-staff sin términos. Un usuario normal creado por admin sin términos es imposible. | Bloquea la creación manual de usuarios. Se debe añadir un marcador de invitación/creación administrativa y reemplazar la constraint, o fijar términos de forma explícita y documentada. |
| D2 | `backend-architecture.md` §14 | “No hay decisiones pendientes sobre ... retiros (fuera del MVP)”. | Los retiros del fondo están implementados: `Movement.TYPE_SAVINGS_WITHDRAWAL`, endpoints `POST /savings-fund/withdrawals/`, `DELETE` de aportes con bloqueo, 26 pruebas específicas. | Documento contradictorio. Actualizar la frase; no afecta el diseño de suscripciones. |
| D3 | `api-contract.md` §1.2 | La documentación OpenAPI es pública. | No hay ruta OpenAPI, ni `drf-spectacular`, ni generador de esquema en `requirements.txt` o URLs. | La afirmación no es cierta. Si se requiere OpenAPI, añadirlo como trabajo aparte; no bloquear suscripciones. |
| D4 | `Backend/README.md` §6 | Las pruebas HTTP se ejecutaron con SQLite efímero porque PostgreSQL local no estaba disponible. | `config/settings/test.py` configura PostgreSQL; `requirements.txt` no incluye backend SQLite; los docs canónicos afirman PostgreSQL 15 efímero y 205 pruebas. | README obsoleto y contradictorio. No se ejecutó la suite en este análisis; el estado real de ejecución no es verificable. |
| D5 | `Backend/README.md` §5 y lista de endpoints | Habla de “siete fases”, no menciona el fondo principal ni los retiros en la lista de endpoints. | Existen fase 6 (fondo/retiros) y fase 7 (analítica); hay 8 apps y endpoints de fondo/retiros. | README desactualizado. Actualizar junto con la documentación del módulo. |
| D6 | `users/serializers.py` docstring | El endpoint de registro “no está habilitado hasta la fase 2”. | `RegisterView` existe, está registrado en `users/urls.py` y se usa en producción/frontend. | Docstring interno obsoleto; no afecta funcionalidad. |
| D7 | `database-design.md` §4.1 | El cambio de correo queda fuera del MVP. | No hay endpoint de cambio de correo. | La edición de usuario por admin puede requerir cambio de correo; si se implementa, es una capacidad nueva que contradice esta decisión y debe documentarse/aprobarse. |
| D8 | `api-contract.md` §1.4 y `database-design.md` §4.6 | `IdempotencyRecord.operation` solo admite tres operaciones financieras. | La constraint y las choices solo permiten esas tres. | Las operaciones de suscripción requieren migración de constraint y choices; no se puede reutilizar sin ampliar. |
| D9 | `api-contract.md` tabla de errores | No existen códigos para suscripción, administración, reset ni roles. | El handler solo conoce los códigos actuales; los nuevos se degradarían. | Añadir mensajes/códigos al handler y al contrato. |
| D10 | `backend-architecture.md` §13 | Cada endpoint protegido usa `IsAuthenticated`/`IsActiveAccount`. | Es cierto, pero `IsActiveAccount` no conoce suscripción ni suspensión. | La afirmación es correcta y a la vez insuficiente; se requiere `HasActiveSubscription`. |
| D11 | `business-rules.md` §3.2 | Define mes calendario para periodos financieros (`YYYY-MM`). | No existe semántica de suscripción, renovación, ancla ni extensiones. | Reutilizar la zona horaria y el concepto de fecha de negocio, pero definir un algoritmo propio en §6.4. |
| D12 | `database-design.md` cabecera | Migraciones generadas y validadas en PostgreSQL 15 efímero; Supabase pendiente. | Las migraciones existen en el repo. No hay evidencia de aplicación a Supabase; los docs lo declaran pendiente. | Consistente con el repo; el estado real de Supabase no es verificable. |
| D13 | `api-contract.md` §2 | 41 endpoints. | Se contaron 41 rutas a nivel de método en el URLconf actual. | Consistente. El módulo nuevo añadirá endpoints; actualizar el conteo. |
| D14 | `database-design.md` cabecera | 205 pruebas. | Se contaron 205 métodos `test_` estáticamente. | Consistente en número; la ejecución y el resultado no se verificaron. |
| D15 | `Backend/README.md` §8 | “No se modificó el código del frontend; solo se reforzó su `.gitignore`”. | El frontend está integrado y consume la API; hay páginas/contextos/servicios implementados. | Nota histórica obsoleta; no usar como estado actual. |
| D16 | `backend-architecture.md` §15 | Falta aplicar migraciones en Supabase y verificar producción. | No hay script/CI que las aplique; los docs lo confirman. | El despliegue del módulo debe incluir el plan de §11. |
| D17 | `database-design.md` §1.1 | “Modelos y migraciones implementados” para las 7 entidades. | Cierto para las entidades actuales; no existen tablas de suscripción. | El diseño nuevo amplía el esquema; actualizar la tabla de estado. |
| D18 | `api-contract.md` §1.2 | “Logout requiere cookie de refresh válida y CSRF; no exige access token vigente”. | `LogoutView` usa `PublicAuthAPIView`, `AllowAny`, `enforce_csrf` y revoca la cookie; no exige access token. | Consistente. No cambiar. |
| D19 | `database-design.md` §4.1 | `UserResource` no expone `is_staff`/`is_superuser`. | `UserResourceSerializer` no los incluye; las pruebas lo aseguran. | Al añadir `must_change_password`/`is_admin`, actualizar contrato y pruebas sin exponer roles internos completos. |
| D20 | `Backend/README.md` §8 | Las creaciones financieras que exigen idempotencia son `POST /movements/` y aportes a metas. | También los retiros del fondo y los aportes al fondo exigen `Idempotency-Key` (`FundWithdrawalsView`, `FundContributionsView`). | README incompleto; no es un fallo de código. |

### 2.1 Afirmaciones no verificables

- **Estado de Supabase:** no se puede saber si las migraciones actuales están aplicadas, si el esquema coincide o si hay datos reales. Los documentos indican que está pendiente; no se ejecutó nada.
- **Variables de Render/Vercel:** no se inspeccionaron paneles ni secretos. Solo se verificó la configuración del repositorio (`prod.py`, `vercel.json`, `.env.example`).
- **Cookies en producción:** el comportamiento real depende de los dominios, del proxy de Vercel y de `SameSite`/`Secure`. El rewrite sugiere same-origin, pero no se probó en navegador.
- **Ejecución de pruebas:** solo se contaron métodos; no se ejecutó la suite ni se comprobó PostgreSQL 15.
- **Correo:** no hay proveedor configurado en el repositorio; no se puede afirmar que exista un servicio externo.
- **Uso de Django admin:** no hay evidencia de qué usuarios tienen `is_staff`/`is_superuser` en producción.
- **Volumen de datos y tráfico:** no verificable; afecta el plan de migración y los índices.

<a id="3-arquitectura-propuesta"></a>
## 3. Arquitectura propuesta

### 3.1 Vista de alto nivel

```mermaid
flowchart LR
    U[Usuario final<br/>React SPA] -->|HTTPS + Bearer| V[Vercel<br/>rewrite /api/*]
    A[Administrador<br/>React SPA /admin] -->|HTTPS + Bearer| V
    V --> D[Django + DRF<br/>Render]
    D --> AU[Autenticación y cuenta<br/>apps.users]
    D --> SU[Suscripciones y pagos<br/>apps.subscriptions]
    D --> FI[Finanzas personales<br/>categories / movements / budgets / savings / analytics]
    D --> AD[API administrativa<br/>/api/v1/admin]
    D --> PG[(PostgreSQL<br/>Supabase)]
    AD --> AU
    AD --> SU
    FI -->|HasActiveSubscription| SU
    AU -->|usuario, tokens, resets| PG
    SU -->|suscripción, pagos, plan, auditoría| PG
    FI -->|datos financieros existentes| PG
```

**Regla de dependencias:**

- `apps.subscriptions` puede importar `apps.users` y `apps.common`. **No importa** `categories`, `movements`, `budgets`, `savings` ni `analytics`.
- Las apps financieras importan `HasActiveSubscription` desde `apps.subscriptions.permissions`. Es la única dependencia nueva: finanzas → suscripciones.
- La administración de usuarios vive en `apps.users` (nuevas vistas/serializers/servicios) y consume `apps.subscriptions` para mostrar estado; no al revés.
- `apps.common` contiene infraestructura transversal: `AdminAuditLog`, `RequestIDMiddleware`, idempotencia, excepciones y utilidades de fechas/dinero.
- Los pagos de suscripción **no tienen ninguna FK** hacia `Movement`, `Category`, `Budget`, `SavingsGoal` o `SavingsFund`. La separación es deliberada y se prueba como invariante.
- **Ciclo de importación:** `apps.users` necesita crear la suscripción al registrar/crear una cuenta, pero `apps.subscriptions` ya importa `apps.users` por las FK. Para evitar un ciclo de módulos, `users.services`/`admin_services` llaman a `apps.subscriptions.services.subscriptions.create_for_user(...)` con un **import diferido dentro de la función y dentro de la transacción**, no en la cabecera. Se descarta un `post_save` global por ser comportamiento implícito y difícil de auditar. La prueba de registro verifica que usuario, categorías y suscripción se crean o se revierten juntos.

### 3.2 Capas

| Capa | Responsabilidad | Ejemplos nuevos |
| --- | --- | --- |
| URLs | Exponer rutas y namespaces | `apps/subscriptions/urls.py`, `admin_urls.py`; `apps/users/admin_urls.py` |
| Vistas | HTTP, permisos, códigos, cookies | `views_user.py`, `views_admin.py`, `admin_views.py` |
| Serializers | Validación de entrada y forma de salida | `serializers.py`, `admin_serializers.py` |
| Servicios | Transacciones, estados, bloqueos, auditoría | `services/access.py`, `payments.py`, `periods.py`, `admin_services.py` |
| Selectores | Consultas de lectura y agregados | `selectors.py`, `dashboard.py` |
| Modelos | Invariantes de base de datos | `models.py` |
| Permisos | Autorización por estado/rol | `HasActiveSubscription`, `IsAdminUser`, `IsSuperUser` |
| Auditoría | Registro inmutable y redactado | `apps/common/audit.py` |

### 3.3 Flujo de una petición financiera

```mermaid
sequenceDiagram
    participant C as Cliente
    participant J as JWTAuthentication
    participant P as HasActiveSubscription
    participant V as Vista financiera
    participant DB as PostgreSQL
    C->>J: Authorization: Bearer ...
    J->>DB: cargar usuario
    J-->>C: 401 si inactivo/anonimizado/token revocado
    J->>P: request.user
    P->>DB: leer User + Subscription
    alt sin suscripción
        P-->>C: 403 subscription_pending
    else vencida
        P-->>C: 403 subscription_expired
    else suspendida
        P-->>C: 403 subscription_suspended
    else cancelada
        P-->>C: 403 subscription_canceled
    else cambio de contraseña/términos pendiente
        P-->>C: 403 password_change_required / terms_required
    else activa
        P->>V: permitir
        V->>DB: consulta con filtro user=request.user
        V-->>C: 200/201/204
    end
```

La permission **no confía** en `subscription.status` almacenado: compara `coverage_end` con `dates.business_today()` y comprueba `suspended_at`. El campo `status` se mantiene para consultas y administración, pero la seguridad se basa en fechas y flags.

### 3.4 Flujo de aprobación de un pago

```mermaid
sequenceDiagram
    participant AD as Administrador
    participant API as Admin API
    participant TX as Transacción
    participant DB as PostgreSQL
    AD->>API: POST /admin/payments/{id}/approve/
    API->>API: validar IsAdminUser + reautenticación si aplica
    API->>TX: begin
    TX->>DB: SELECT subscription FOR UPDATE
    TX->>DB: SELECT payment FOR UPDATE
    alt payment ya aprobado
        TX-->>API: estado actual (idempotente)
    else payment no pendiente
        TX-->>API: 409 payment_not_pending
    else pendiente
        TX->>TX: calcular periodo (temprano/tardío)
        TX->>DB: payment.status=approved, period_start/end, approved_at/by
        TX->>DB: subscription.coverage_end, anchor, status
        TX->>DB: SubscriptionEvent(payment_approved)
        TX->>DB: AdminAuditLog(payment_approved)
        TX-->>API: commit
    end
    API-->>AD: 200 AdminPaymentResource
```

**Orden de bloqueo global:** `IdempotencyRecord` (si aplica) → `Subscription` → `SubscriptionPayment` → `SubscriptionExtension` → `AdminAuditLog`/`SubscriptionEvent`. Se documenta para evitar deadlocks. Nunca se bloquean filas de apps financieras desde este flujo.

### 3.5 Estructura propuesta de la app

```text
Backend/apps/subscriptions/
├── __init__.py
├── apps.py
├── models.py
├── managers.py                 # Singleton de configuración y querysets
├── selectors.py                # Lecturas, filtros y agregados
├── periods.py                  # Algoritmo de meses/ancla/fechas inclusivas
├── access.py                   # Estado efectivo y motivos de bloqueo
├── permissions.py              # HasActiveSubscription
├── serializers.py              # Recursos de usuario
├── admin_serializers.py        # Recursos y entradas de administración
├── views_user.py               # /subscriptions/me/*
├── views_admin.py              # /admin/subscriptions/*, /admin/payments/*
├── views_config.py             # /admin/subscriptions/config|price|plans
├── views_dashboard.py          # /admin/dashboard/
├── urls.py
├── admin_urls.py
├── throttles.py
├── services/
│   ├── __init__.py
│   ├── subscriptions.py        # alta, suspensión, reactivación, cancelación
│   ├── payments.py             # reporte, creación, aprobación, rechazo, anulación
│   ├── extensions.py           # extensión/ajuste manual
│   ├── configuration.py        # plan vigente y configuración singleton
│   └── expiration.py           # expiración lógica y comando diario
├── management/commands/
│   ├── expire_subscriptions.py
│   ├── reconcile_subscriptions.py
│   └── purge_password_reset_tokens.py
├── migrations/
└── tests/
```

### 3.6 Separación de la administración

| Área | App | Prefijo | Permiso |
| --- | --- | --- | --- |
| Cuenta y autenticación | `users` | `/api/v1/auth/`, `/api/v1/users/me/` | Público o `IsAuthenticated` |
| Suscripción del usuario | `subscriptions` | `/api/v1/subscriptions/` | `IsAuthenticated` + estado |
| Finanzas personales | apps financieras | `/api/v1/categories/`, etc. | `HasActiveSubscription` |
| Administración de usuarios | `users` | `/api/v1/admin/users/` | `IsAdminUser` |
| Administración de suscripciones/pagos | `subscriptions` | `/api/v1/admin/subscriptions/`, `/api/v1/admin/payments/` | `IsAdminUser` |
| Configuración/precio | `subscriptions` | `/api/v1/admin/subscriptions/config/`, `/price/`, `/plans/` | `IsAdminUser` (precio con reautenticación) |
| Dashboard admin | `subscriptions` | `/api/v1/admin/dashboard/` | `IsAdminUser` |
| Auditoría global | `common` | `/api/v1/admin/audit/` | `IsSuperUser` |

No se usa el prefijo `/admin/` para la API porque Django admin ya ocupa esa ruta. La API administrativa vive bajo `/api/v1/admin/`; Django admin queda en `/admin/` y se trata como riesgo separado (§8.12).

### 3.7 Decisiones arquitectónicas

1. **Una suscripción por usuario.** `OneToOneField`. El MVP tiene un solo plan; no se modelan upgrades ni múltiples suscripciones simultáneas.
2. **Pagos como ledger separado.** `SubscriptionPayment` no es un movimiento financiero personal. No aparece en dashboard/reportes del usuario.
3. **Estado efectivo derivado de fechas.** `status` se persiste para filtros y administración; la autorización usa `coverage_end` y `suspended_at`, evitando depender de un job.
4. **Precio versionado.** `SubscriptionPlan` inmutable; un cambio crea otra fila. El pago guarda `plan` y `expected_amount` para auditoría.
5. **Auditoría en dos niveles.** `SubscriptionEvent` es la línea de tiempo funcional; `AdminAuditLog` es la bitácora administrativa transversal. Ambos son inmutables.
6. **Token de reset hasheado.** Se genera en servidor, se muestra una vez y se guarda solo SHA-256. No se puede recuperar.
7. **Sin correo obligatorio.** La entrega del token es manual en el MVP; si se añade correo, se integra en el mismo modelo.

---

<a id="4-modelo-de-datos"></a>
## 4. Modelo de datos

### 4.1 Convenciones

Se mantienen las convenciones existentes:

- PostgreSQL 15+.
- UUID v4 como PK en todas las tablas nuevas.
- `created_at`/`updated_at` donde la entidad es mutable; `created_at` en entidades inmutables.
- Nombres de tablas `app_modelo`; columnas y API en inglés; textos de usuario en español.
- Importes `NUMERIC(14,2)`, nunca `float`; API como string decimal.
- Fechas de negocio `date`; instantes `timestamptz`; zona `America/Bogota`.
- `PROTECT` para referencias históricas; nada financiero se borra en cascada.
- `db_table` explícito y constraints nombradas.

### 4.2 Diagrama entidad-relación

```mermaid
erDiagram
    USER ||--o| SUBSCRIPTION : "posee"
    USER ||--o{ SUBSCRIPTION_PAYMENT : "reporta o crea"
    USER ||--o{ SUBSCRIPTION_EVENT : "actúa"
    USER ||--o{ SUBSCRIPTION_EXTENSION : "autoriza"
    USER ||--o{ PASSWORD_RESET_TOKEN : "recibe"
    USER ||--o{ ADMIN_AUDIT_LOG : "ejecuta"
    SUBSCRIPTION ||--o{ SUBSCRIPTION_PAYMENT : "recibe"
    SUBSCRIPTION ||--o{ SUBSCRIPTION_EVENT : "genera"
    SUBSCRIPTION ||--o{ SUBSCRIPTION_EXTENSION : "ajusta"
    SUBSCRIPTION_PLAN ||--o{ SUBSCRIPTION_PAYMENT : "precio aplicado"
    SUBSCRIPTION_PAYMENT ||--o{ SUBSCRIPTION_EVENT : "origina"
    SUBSCRIPTION_EXTENSION ||--o{ SUBSCRIPTION_EVENT : "origina"
    SUBSCRIPTION_CONFIGURATION ||..|| SUBSCRIPTION : "configura pago"

    USER {
        uuid id PK
        varchar email UK
        varchar password
        varchar full_name
        timestamptz terms_accepted_at
        boolean is_active
        boolean is_staff
        boolean is_superuser
        boolean must_change_password
        timestamptz password_changed_at
        uuid invited_by_id FK
        timestamptz invited_at
    }
    SUBSCRIPTION {
        uuid id PK
        uuid user_id FK "UK"
        varchar status
        date coverage_start
        date coverage_end
        smallint billing_anchor_day
        timestamptz suspended_at
        uuid suspended_by_id FK
        text suspension_reason
        text suspension_message
        timestamptz reactivated_at
        timestamptz canceled_at
    }
    SUBSCRIPTION_PAYMENT {
        uuid id PK
        uuid subscription_id FK
        uuid user_id FK
        uuid plan_id FK
        numeric amount
        numeric expected_amount
        varchar currency
        varchar method
        varchar status
        varchar source
        varchar reference
        varchar note
        date reported_paid_at
        timestamptz approved_at
        date period_start
        date period_end
        smallint anchor_day_after
    }
    SUBSCRIPTION_PLAN {
        uuid id PK
        numeric amount
        varchar currency
        date effective_from
        boolean is_active
        uuid created_by_id FK
    }
    SUBSCRIPTION_EXTENSION {
        uuid id PK
        uuid subscription_id FK
        smallint days_delta
        date previous_start
        date previous_end
        date new_start
        date new_end
        smallint previous_anchor_day
        smallint new_anchor_day
        varchar reason
        uuid created_by_id FK
    }
    SUBSCRIPTION_EVENT {
        uuid id PK
        uuid subscription_id FK
        uuid payment_id FK
        uuid extension_id FK
        uuid actor_id FK
        varchar actor_type
        varchar event_type
        varchar message
        jsonb metadata
    }
    PASSWORD_RESET_TOKEN {
        uuid id PK
        uuid user_id FK
        varchar token_hash UK
        varchar purpose
        timestamptz expires_at
        timestamptz used_at
        timestamptz invalidated_at
        uuid created_by_id FK
    }
    ADMIN_AUDIT_LOG {
        uuid id PK
        uuid actor_id FK
        varchar action
        varchar target_type
        varchar target_id
        jsonb before
        jsonb after
        varchar reason
        varchar request_id
        inet ip_address
    }
```

### 4.3 Modificaciones a `User`

Se añaden cuatro campos y se reemplaza una constraint. No se toca `password`, `is_active`, `is_staff`, `is_superuser`, email ni la lógica de anonimización existente.

| Campo | Tipo | Nulo | Default | Notas |
| --- | --- | --- | --- | --- |
| `must_change_password` | `boolean` | No | `false` | `true` tras contraseña temporal o reset administrativo con contraseña temporal. Bloquea acceso financiero/admin hasta cambiarla. |
| `password_changed_at` | `timestamptz` | Sí | `NULL` | Se fija al cambiar/restablecer contraseña. Auditoría; no se expone a terceros. |
| `invited_by` | `FK users.User` | Sí | `NULL` | Administrador que creó/invitó la cuenta. `on_delete=SET_NULL`, `related_name="invited_users"`. Es auditoría; no se usa solo para la constraint porque podría quedar nulo. |
| `invited_at` | `timestamptz` | Sí | `NULL` | Fecha de invitación/creación administrativa; es el marcador estable que permite `terms_accepted_at=NULL`. |

**Constraint reemplazada:**

```text
CHECK (
  terms_accepted_at IS NOT NULL
  OR is_staff = true
  OR invited_at IS NOT NULL
)
```

Nombre propuesto: `users_user_terms_required_v2`. Se elimina `users_user_terms_required` y se crea la nueva. Las filas existentes siguen cumpliéndola. Un usuario normal solo puede tener `terms_accepted_at=NULL` si fue invitado por un administrador (`invited_at` no nulo); al aceptar términos se fija la fecha y `invited_by`/`invited_at` se conservan para auditoría.

**Constraint adicional propuesta:**

```text
CHECK (
  must_change_password = false
  OR password_changed_at IS NULL
  OR password_changed_at <= now()
)
```

No es imprescindible; se puede omitir para no añadir complejidad. La lógica de servicio es suficiente.

**`UserManager`:**

- `create_user` debe permitir `terms_accepted_at` nulo si `invited_at` está presente (aunque `invited_by` se pierda por `SET_NULL`).
- `create_superuser` no cambia.
- El registro público sigue exigiendo `accept_terms=true` y fija `terms_accepted_at` en servidor.

### 4.4 `Subscription`

Tabla: `subscriptions_subscription`.

| Campo | Tipo | Nulo | Default | Notas |
| --- | --- | --- | --- | --- |
| `id` | `uuid` | No | `uuid4()` | PK. |
| `user` | `OneToOne users.User` | No | — | `on_delete=PROTECT`, `related_name="subscription"`. Una por usuario. |
| `status` | `varchar(10)` | No | `pending` | `pending`, `active`, `expired`, `suspended`, `canceled`. Índice. |
| `coverage_start` | `date` | Sí | `NULL` | Inicio de la cobertura continua actual. Se reinicia en renovación tardía o extensión de vencida. |
| `coverage_end` | `date` | Sí | `NULL` | Último día cubierto, **inclusivo**. `NULL` si nunca hubo pago aprobado. |
| `billing_anchor_day` | `smallint` | Sí | `NULL` | Día ancla 1–31. Se fija en el primer pago, se conserva en renovaciones tempranas y se reinicia en tardías/extensiones. |
| `suspended_at` | `timestamptz` | Sí | `NULL` | Fecha/hora de suspensión vigente. |
| `suspended_by` | `FK users.User` | Sí | `NULL` | Administrador que suspendió. `PROTECT`, `related_name="suspended_subscriptions"`. |
| `suspension_reason` | `text` | Sí | `NULL` | Motivo interno (5–1000 caracteres). No se expone al usuario. |
| `suspension_message` | `text` | Sí | `NULL` | Mensaje visible al usuario (5–500 caracteres). |
| `reactivated_at` | `timestamptz` | Sí | `NULL` | Última reactivación. |
| `canceled_at` | `timestamptz` | Sí | `NULL` | Baja por anonimización/cierre de cuenta. |
| `canceled_reason` | `varchar(255)` | Sí | `NULL` | Motivo de cancelación (solo sistema/admin). |
| `created_at` | `timestamptz` | No | `auto_now_add` | — |
| `updated_at` | `timestamptz` | No | `auto_now` | — |

**Constraints:**

```text
status IN ('pending','active','expired','suspended','canceled')

(coverage_start IS NULL AND coverage_end IS NULL)
OR (coverage_start IS NOT NULL AND coverage_end IS NOT NULL
    AND coverage_end >= coverage_start)

(status <> 'pending' OR (coverage_start IS NULL AND coverage_end IS NULL))
(status NOT IN ('active','expired') OR (coverage_start IS NOT NULL AND coverage_end IS NOT NULL))

billing_anchor_day IS NULL
OR billing_anchor_day BETWEEN 1 AND 31

(status = 'suspended' AND suspended_at IS NOT NULL
 AND suspended_by_id IS NOT NULL
 AND suspension_reason IS NOT NULL AND length(suspension_reason) >= 5
 AND suspension_message IS NOT NULL AND length(suspension_message) >= 5)
OR (status <> 'suspended' AND suspended_at IS NULL
    AND suspension_message IS NULL AND suspension_reason IS NULL
    AND suspended_by_id IS NULL)

(status = 'canceled' AND canceled_at IS NOT NULL)
OR (status <> 'canceled' AND canceled_at IS NULL)
```

No se impone por constraint que `active`/`expired` tengan cobertura, porque una suscripción suspendida puede no tenerla (suspensión antes del primer pago). La lógica de servicio valida:

- `active` y `expired` requieren `coverage_end` no nulo.
- `pending` puede no tener cobertura.
- `suspended` puede o no tener cobertura.
- `canceled` conserva la cobertura histórica.

**Índices:**

- `(user, status)` (aunque `user` ya es único; se usa para filtros).
- `(status, coverage_end)` para listados/dashboard.
- `(coverage_end)` para expiración.
- `(suspended_at)` para suspendidos.

### 4.5 `SubscriptionPlan`

Tabla: `subscriptions_subscriptionplan`.

| Campo | Tipo | Nulo | Default | Notas |
| --- | --- | --- | --- | --- |
| `id` | `uuid` | No | `uuid4()` | PK. |
| `amount` | `numeric(14,2)` | No | — | Precio mensual COP, > 0. |
| `currency` | `varchar(3)` | No | `COP` | Fijo `COP`; constraint. |
| `effective_from` | `date` | No | `business_today()` | Fecha desde la que aplica a pagos nuevos. |
| `is_active` | `boolean` | No | `true` | Solo una fila activa. |
| `notes` | `varchar(255)` | Sí | `NULL` | Motivo/nota del cambio. |
| `created_by` | `FK users.User` | Sí | `NULL` | Administrador que creó el precio. `PROTECT`. |
| `created_at` | `timestamptz` | No | `auto_now_add` | — |

**Constraints:**

- `amount > 0`.
- `currency = 'COP'`.
- `is_active = true` parcial único: `UniqueConstraint(fields=["is_active"], condition=Q(is_active=True), name="subscriptions_one_active_plan")`. En PostgreSQL esto crea un índice único parcial; solo puede existir una fila con `is_active=true`.
- `effective_from` no futura al crear (validación de servicio; no constraint, para permitir migraciones).
- Filas inmutables: no se editan; un cambio crea otra y desactiva la anterior.

### 4.6 `SubscriptionConfiguration`

Tabla: `subscriptions_subscriptionconfiguration`. Singleton.

| Campo | Tipo | Nulo | Default | Notas |
| --- | --- | --- | --- | --- |
| `id` | `smallint` | No | `1` | PK; `CHECK (id = 1)`. |
| `nequi_number` | `varchar(30)` | No | `""` | Número Nequi; vacío hasta que admin configure. |
| `nequi_holder_name` | `varchar(150)` | No | `""` | Titular. |
| `cash_instructions` | `text` | No | `""` | Instrucciones para efectivo (máx. 2000). |
| `general_instructions` | `text` | No | `""` | Instrucciones generales (máx. 2000). |
| `support_contact` | `varchar(254)` | No | `""` | Contacto de soporte visible. |
| `updated_by` | `FK users.User` | Sí | `NULL` | Último administrador. `SET_NULL`. |
| `created_at` | `timestamptz` | No | `auto_now_add` | — |
| `updated_at` | `timestamptz` | No | `auto_now` | — |

**`configured` (propiedad/servicio):** `True` solo si `nequi_number`, `nequi_holder_name` y (`cash_instructions` o `general_instructions`) no están vacíos. Si es `False`, el usuario ve “contacta a administración” y no puede reportar pago; el admin debe completar la configuración. No se inventan datos.

### 4.7 `SubscriptionPayment`

Tabla: `subscriptions_subscriptionpayment`.

| Campo | Tipo | Nulo | Default | Notas |
| --- | --- | --- | --- | --- |
| `id` | `uuid` | No | `uuid4()` | PK. |
| `subscription` | `FK Subscription` | No | — | `PROTECT`, `related_name="payments"`. |
| `user` | `FK users.User` | No | — | Desnormalizado para filtros/administración; el servicio garantiza `user == subscription.user`. `PROTECT`. |
| `plan` | `FK SubscriptionPlan` | No | — | Plan aplicado; `PROTECT`. |
| `amount` | `numeric(14,2)` | No | — | Importe real reportado/registrado, > 0. |
| `expected_amount` | `numeric(14,2)` | No | — | Snapshot de `plan.amount` al crear el pago. |
| `currency` | `varchar(3)` | No | `COP` | Fijo. |
| `method` | `varchar(10)` | No | — | `nequi` o `cash`. |
| `status` | `varchar(10)` | No | `pending` | `pending`, `approved`, `rejected`, `voided`. |
| `source` | `varchar(15)` | No | — | `user_report` o `admin_manual`. |
| `bootstrap_key` | `varchar(64)` | Sí | `NULL` | Marcador interno e inmutable de la inicialización D-01. Solo lo usa el comando de §11.3; `NULL` en pagos normales. No se expone en la API. |
| `reference` | `varchar(100)` | No | `""` | Referencia opcional (p. ej. transacción Nequi). |
| `note` | `varchar(500)` | No | `""` | Nota opcional del usuario/admin. |
| `reported_paid_at` | `date` | Sí | `NULL` | Fecha declarada del pago; no decide la vigencia. |
| `created_by` | `FK users.User` | No | — | Usuario que reportó o admin que registró. `PROTECT`. |
| `approved_at` | `timestamptz` | Sí | `NULL` | Fecha/hora de aprobación. |
| `approved_by` | `FK users.User` | Sí | `NULL` | Admin que aprobó. `PROTECT`. |
| `rejected_at` | `timestamptz` | Sí | `NULL` | — |
| `rejected_by` | `FK users.User` | Sí | `NULL` | Admin que rechazó. `PROTECT`. |
| `rejection_reason` | `varchar(500)` | Sí | `NULL` | Visible al usuario. |
| `voided_at` | `timestamptz` | Sí | `NULL` | — |
| `voided_by` | `FK users.User` | Sí | `NULL` | Admin que anuló. `PROTECT`. |
| `void_reason` | `varchar(500)` | Sí | `NULL` | Visible al usuario. |
| `review_note` | `varchar(500)` | No | `""` | Nota interna de revisión; no se expone al usuario. |
| `amount_override_reason` | `varchar(255)` | No | `""` | Obligatorio si `amount != expected_amount`. |
| `period_start` | `date` | Sí | `NULL` | Primer día cubierto por este pago (solo aprobado/voided). |
| `period_end` | `date` | Sí | `NULL` | Último día cubierto, inclusivo. |
| `anchor_day_after` | `smallint` | Sí | `NULL` | Ancla resultante tras este pago (1–31). |
| `created_at` | `timestamptz` | No | `auto_now_add` | — |
| `updated_at` | `timestamptz` | No | `auto_now` | — |

**Constraints:**

```text
amount > 0
expected_amount > 0
currency = 'COP'
method IN ('nequi','cash')
status IN ('pending','approved','rejected','voided')
source IN ('user_report','admin_manual')
length(reference) <= 100
length(note) <= 500
bootstrap_key IS NULL OR (length(bootstrap_key) <= 64 AND source = 'admin_manual')
bootstrap_key IS NULL OR status IN ('approved','voided')
```

**Coherencia de estado:**

```text
(status = 'pending'
 AND approved_at IS NULL AND approved_by_id IS NULL
 AND rejected_at IS NULL AND rejected_by_id IS NULL
 AND voided_at IS NULL AND voided_by_id IS NULL
 AND period_start IS NULL AND period_end IS NULL)

OR (status = 'approved'
 AND approved_at IS NOT NULL AND approved_by_id IS NOT NULL
 AND rejected_at IS NULL AND voided_at IS NULL
 AND period_start IS NOT NULL AND period_end IS NOT NULL
 AND period_end >= period_start
 AND anchor_day_after BETWEEN 1 AND 31)

OR (status = 'rejected'
 AND rejected_at IS NOT NULL AND rejected_by_id IS NOT NULL
 AND rejection_reason IS NOT NULL AND length(rejection_reason) >= 5
 AND approved_at IS NULL AND voided_at IS NULL
 AND period_start IS NULL AND period_end IS NULL)

OR (status = 'voided'
 AND voided_at IS NOT NULL AND voided_by_id IS NOT NULL
 AND void_reason IS NOT NULL AND length(void_reason) >= 5
 AND approved_at IS NOT NULL AND approved_by_id IS NOT NULL
 AND period_start IS NOT NULL AND period_end IS NOT NULL)
```

**Unicidad:**

- Parcial `(user)` donde `status='pending'`: máximo un pago pendiente por usuario. Nombre: `subscriptions_one_pending_payment_per_user`.
- Parcial global `(method, reference)` para `method='nequi'`, `reference <> ''` y `status IN ('pending','approved')`: evita que la misma transacción Nequi se apruebe dos veces o la reclamen dos usuarios. Nombre: `subscriptions_nequi_reference_uniq`.
- Parcial `(user, method, reference)` para `method='cash'`, `reference <> ''` y `status IN ('pending','approved')`: evita el doble reporte del mismo usuario sin bloquear una referencia de efectivo genérica usada por otra persona. Nombre: `subscriptions_cash_reference_user_uniq`.
- Parcial única `(bootstrap_key)` donde `bootstrap_key IS NOT NULL AND bootstrap_key <> ''`: garantiza un solo pago inicial D-01 por cuenta, incluso si el comando se reintenta o se ejecuta en paralelo. Nombre: `subscriptions_bootstrap_key_uniq`. Si el pago se anula, la clave se conserva y no se reutiliza.
- `UniqueConstraint(fields=["subscription", "period_start"], condition=Q(status="approved"), name="subscriptions_payment_period_start_uniq")` y el equivalente para `period_end`. Son parciales sobre `approved`: un pago `voided` conserva su periodo histórico pero no bloquea el pago de reemplazo que cubra el mismo periodo.
- La no superposición exacta de periodos se garantiza en servicio (y se prueba). Una constraint de exclusión PostgreSQL requeriría `btree_gist`; se deja como mejora opcional, no como requisito del MVP.

**Índices:**

- `(user, status)`.
- `(subscription, created_at)`.
- `(status, created_at)` para cola de pendientes.
- `(approved_at)` para dashboard.
- `(method, reference)`.
- `(period_end)`.
- Índice único parcial de `bootstrap_key` (lo crea la constraint `subscriptions_bootstrap_key_uniq`).

`bootstrap_key` es un detalle interno de operación: no se devuelve en `PaymentResource` ni `AdminPaymentResource`, no se acepta como campo de entrada y no se usa para decisiones de acceso. Su formato reservado es `d01:<UUID del usuario>`.

### 4.8 `SubscriptionExtension`

Tabla: `subscriptions_subscriptionextension`. Registra ajustes manuales de vigencia, positivos o negativos.

| Campo | Tipo | Nulo | Default | Notas |
| --- | --- | --- | --- | --- |
| `id` | `uuid` | No | `uuid4()` | PK. |
| `subscription` | `FK Subscription` | No | — | `PROTECT`, `related_name="extensions"`. |
| `days_delta` | `smallint` | No | — | Positivo extiende; negativo acorta. Rango -365..365, distinto de 0. |
| `previous_start` | `date` | No | — | `coverage_start` antes del ajuste; permite revertir con precisión al anular un pago posterior. |
| `previous_end` | `date` | No | — | `coverage_end` antes del ajuste. |
| `new_start` | `date` | No | — | `coverage_start` después del ajuste (hoy si se extiende una vencida). |
| `new_end` | `date` | No | — | `coverage_end` después del ajuste. |
| `previous_anchor_day` | `smallint` | No | — | Ancla anterior (1–31). |
| `new_anchor_day` | `smallint` | No | — | Ancla nueva (1–31). |
| `reason` | `varchar(500)` | No | — | Obligatorio, 5–500. |
| `created_by` | `FK users.User` | No | — | Admin que autorizó. `PROTECT`. |
| `created_at` | `timestamptz` | No | `auto_now_add` | — |

**Constraints:**

```text
days_delta BETWEEN -365 AND 365 AND days_delta <> 0
(previous_anchor_day BETWEEN 1 AND 31)
(new_anchor_day BETWEEN 1 AND 31)
(new_start <= new_end)
(previous_start <= previous_end)
(days_delta > 0 AND new_end > previous_end)
OR (days_delta < 0 AND new_end < previous_end)
length(reason) >= 5
```

**Reglas de servicio:**

- Solo sobre suscripciones con al menos un pago aprobado (`coverage_end` no nulo).
- No sobre `canceled`.
- Si la **cobertura está vencida** (`coverage_end < today`), sin importar que el `status` sea `expired` o `suspended`, solo se permite `days_delta > 0`: `previous_start = coverage_start`, `new_start = today`, `new_end = today + days_delta - 1`.
- Si la **cobertura está vigente** (`coverage_end >= today`) y el `status` es `active` o `suspended`, `previous_start = new_start = coverage_start` y `new_end = coverage_end + days_delta`; para negativos, `new_end >= today` y `new_end >= coverage_start`.
- `new_anchor_day = new_end.day` (se reinicia el ancla al día del nuevo fin).
- `previous_start/end` y `new_start/end` se guardan para que la anulación del pago posterior pueda revertir la cobertura sin reconstruir todo el historial.
- Si la suscripción está suspendida, el estado sigue `suspended`; el ajuste solo cambia la cobertura.
- Si estaba `expired` y el ajuste es positivo, pasa a `active` (salvo suspendida); evento y auditoría.
- Inmutable; no se edita ni borra. Para corregir, se registra otro ajuste con signo contrario y motivo; ambos quedan auditados.

### 4.9 `SubscriptionEvent`

Tabla: `subscriptions_subscriptionevent`. Línea de tiempo funcional, inmutable.

| Campo | Tipo | Nulo | Default | Notas |
| --- | --- | --- | --- | --- |
| `id` | `uuid` | No | `uuid4()` | PK. |
| `subscription` | `FK Subscription` | No | — | `PROTECT`, `related_name="events"`. |
| `payment` | `FK SubscriptionPayment` | Sí | `NULL` | `PROTECT`, `related_name="events"`. |
| `extension` | `FK SubscriptionExtension` | Sí | `NULL` | `PROTECT`, `related_name="events"`. |
| `actor` | `FK users.User` | Sí | `NULL` | Admin/usuario; `NULL` para sistema. `PROTECT`. |
| `actor_type` | `varchar(10)` | No | `system` | `system`, `admin`, `user`. |
| `event_type` | `varchar(40)` | No | — | Ver lista abajo. |
| `message` | `varchar(500)` | No | — | Mensaje visible al usuario; sin datos internos. |
| `metadata` | `jsonb` | No | `{}` | Fechas/importes/estados; nunca secretos. |
| `created_at` | `timestamptz` | No | `auto_now_add` | — |

**Eventos permitidos:**

- `subscription_created`
- `payment_reported`
- `payment_approved`
- `payment_rejected`
- `payment_voided`
- `subscription_activated`
- `subscription_renewed`
- `subscription_expired`
- `subscription_suspended`
- `subscription_reactivated`
- `subscription_extended`
- `subscription_canceled`
- `subscription_migrated`
- `suspension_message_updated`

**Índices:** `(subscription, created_at)`, `(event_type, created_at)`, `(payment)`, `(extension)`.

**Inmutabilidad:** no hay endpoints de edición/borrado. Un trigger o permiso de base de datos es opcional; la API no expone mutaciones.

### 4.10 `PasswordResetToken`

Tabla: `users_passwordresettoken` (pertenece a `users`, no a `subscriptions`, porque es seguridad de cuenta).

| Campo | Tipo | Nulo | Default | Notas |
| --- | --- | --- | --- | --- |
| `id` | `uuid` | No | `uuid4()` | PK. |
| `user` | `FK users.User` | No | — | `CASCADE` (la fila de usuario no se borra físicamente; si algún día se purga, el token no debe sobrevivir). `related_name="password_reset_tokens"`. |
| `token_hash` | `varchar(64)` | No | — | SHA-256 hex del token; único. Nunca se guarda el token plano. |
| `purpose` | `varchar(20)` | No | — | `invitation` o `password_reset`. |
| `expires_at` | `timestamptz` | No | — | TTL 24 h por defecto, configurable. |
| `used_at` | `timestamptz` | Sí | `NULL` | Marcado al consumir. |
| `invalidated_at` | `timestamptz` | Sí | `NULL` | Marcado al emitir otro, cambiar contraseña o desactivar cuenta. |
| `created_by` | `FK users.User` | Sí | `NULL` | Admin que lo emitió; `SET_NULL`. |
| `created_at` | `timestamptz` | No | `auto_now_add` | — |

**Constraints:**

- `expires_at > created_at`.
- `used_at IS NULL OR invalidated_at IS NULL` (no ambos; un token consumido no se invalida a la vez).
- Parcial único `(user)` donde `used_at IS NULL AND invalidated_at IS NULL`: solo un token activo por usuario.
- `length(token_hash) = 64`.

**Índices:** `(user, created_at)`, `(expires_at)`, `(token_hash)` único.

**Regla de invalidación:** solo se marca `invalidated_at` en tokens activos (`used_at IS NULL`). Un token ya usado no se invalida, para respetar la constraint y conservar la trazabilidad.

### 4.11 `AdminAuditLog`

Tabla: `common_adminauditlog`. Bitácora transversal, inmutable.

| Campo | Tipo | Nulo | Default | Notas |
| --- | --- | --- | --- | --- |
| `id` | `uuid` | No | `uuid4()` | PK. |
| `actor` | `FK users.User` | Sí | `NULL` | Admin que ejecutó; `SET_NULL` para conservar el registro si el actor se desactiva/anonimiza. |
| `action` | `varchar(40)` | No | — | Ver lista. |
| `target_type` | `varchar(20)` | No | — | `user`, `subscription`, `payment`, `plan`, `config`, `role`. |
| `target_id` | `varchar(64)` | No | — | UUID del objetivo o `"singleton"`. |
| `reason` | `varchar(500)` | No | `""` | Motivo obligatorio en operaciones sensibles. |
| `before` | `jsonb` | Sí | `NULL` | Estado anterior redactado. |
| `after` | `jsonb` | Sí | `NULL` | Estado posterior redactado. |
| `request_id` | `varchar(64)` | No | `""` | Correlación con logs. |
| `ip_address` | `inet` | Sí | `NULL` | IP del actor; minimización de datos. |
| `user_agent` | `varchar(512)` | No | `""` | Agente; opcional. |
| `created_at` | `timestamptz` | No | `auto_now_add` | — |

**Acciones:**

`user_created`, `user_updated`, `user_deactivated`, `user_reactivated`, `role_changed`, `password_reset_issued`, `password_reset_completed`, `password_changed`, `terms_accepted`, `subscription_suspended`, `subscription_reactivated`, `subscription_extended`, `subscription_canceled`, `payment_recorded`, `payment_approved`, `payment_rejected`, `payment_voided`, `bootstrap_payment_registered`, `price_changed`, `instructions_changed`, `admin_reauth_failed` (opcional).

**Redacción obligatoria:** nunca guardar `password`, `password_hash`, tokens planos, `token_hash`, `access`, `refresh`, cabeceras `Authorization` ni cuerpos completos de request. `before/after` solo con campos de negocio permitidos.

**Índices:** `(actor, created_at)`, `(action, created_at)`, `(target_type, target_id, created_at)`.

### 4.12 Invariantes de datos

1. `Subscription` es única por usuario (`OneToOne`).
2. Todo usuario, incluido staff/superusuario, debe tener `Subscription`; el registro y la creación admin la crean en la misma transacción. El rol administrativo no sustituye la suscripción para el uso de funcionalidades financieras personales.
3. Solo un `SubscriptionPlan` activo.
4. Solo un pago `pending` por usuario.
5. `SubscriptionPayment.user == SubscriptionPayment.subscription.user`.
6. Un pago aprobado tiene periodo y ancla; uno pendiente/rechazado no.
7. Los periodos aprobados de una suscripción no se solapan; los pagos tempranos se apilan.
8. `Subscription.coverage_start/end` coinciden con la cobertura vigente derivada de pagos + extensiones; un comando de reconciliación lo verifica.
9. `SubscriptionExtension` no puede dejar `coverage_end` antes de `coverage_start` ni antes de hoy si acorta una suscripción activa.
10. `SubscriptionPayment` no tiene relación con `Movement`; aprobar un pago no altera ningún agregado financiero.
11. `PasswordResetToken` solo se guarda hasheado; un token usado/invalidado no se reutiliza.
12. `AdminAuditLog` y `SubscriptionEvent` son append-only.
13. Suspender no cambia `User.is_active`; desactivar una cuenta no suspende automáticamente la suscripción.
14. Anonimizar una cuenta marca la suscripción como `canceled` y conserva pagos/eventos.
15. El acceso financiero nunca se concede por `is_staff`, `is_superuser`, frontend, claim JWT ni estado cacheado.
16. La inicialización D-01 crea exactamente un pago aprobado por cada una de las dos cuentas existentes, identificado por `bootstrap_key`; no crea ni modifica usuarios ni sus datos personales.
17. Un pago con `bootstrap_key` no se duplica; si se anula, la clave se conserva y un reintento del bootstrap no crea otro pago.

<a id="5-máquina-de-estados"></a>
## 5. Máquina de estados

### 5.1 Estados de suscripción

```mermaid
stateDiagram-v2
    [*] --> pending: registro o creación admin
    pending --> active: primer pago aprobado
    pending --> suspended: suspensión admin
    pending --> canceled: anonimización de cuenta

    active --> active: pago temprano / extensión
    active --> suspended: suspensión admin
    active --> expired: today > coverage_end
    active --> canceled: anonimización de cuenta

    expired --> active: pago aprobado o extensión positiva
    expired --> suspended: suspensión admin
    expired --> canceled: anonimización de cuenta

    suspended --> pending: reactivación sin cobertura
    suspended --> active: reactivación con cobertura vigente
    suspended --> expired: reactivación con cobertura vencida
    suspended --> canceled: anonimización de cuenta

    canceled --> [*]
```

**Nota:** si un pago se aprueba mientras la suscripción está suspendida, la cobertura se actualiza pero el estado **sigue** `suspended`; la reactivación decidirá `active` o `expired` según la cobertura.

### 5.2 Transiciones

| # | Desde | Evento | Guarda | Hacia | Efectos |
| --- | --- | --- | --- | --- | --- |
| T1 | — | Registro público | Email único, términos aceptados | `pending` | Crea `Subscription`, evento `subscription_created`, auditoría. |
| T2 | — | Creación admin | Admin autenticado, email único | `pending` | Crea usuario invitado/temporal + suscripción, evento, auditoría. |
| T3 | `pending` | Aprobar primer pago | Pago `pending`, importe válido, no suspendida/cancelada | `active` | Calcula cobertura desde fecha de aprobación; evento `payment_approved` + `subscription_activated`. |
| T4 | `active` | Aprobar pago temprano | Cobertura vigente | `active` | Apila periodo después de `coverage_end`; extiende `coverage_end`; evento `subscription_renewed`. |
| T5 | `expired` | Aprobar pago tardío | Cobertura vencida | `active` | Reinicia `coverage_start` en fecha de aprobación; nuevo periodo; evento `subscription_renewed`. |
| T6 | `active` | Venció la cobertura | `today > coverage_end` | `expired` | Job/actualización perezosa; evento `subscription_expired`. |
| T7 | `expired` | Extensión positiva | Pago aprobado previo, admin | `active` | Cobertura desde hoy; evento `subscription_extended`. |
| T8 | `active` | Extensión positiva/negativa | Admin, nuevo fin válido | `active` | Ajusta `coverage_end`; evento `subscription_extended`. |
| T9 | `active`/`expired`/`pending` | Suspender | Admin, motivo y mensaje | `suspended` | No cambia cobertura ni `is_active`; evento + auditoría. |
| T10 | `suspended` | Reactivar | Admin | `active` si cobertura vigente; `expired` si venció; `pending` si nunca hubo cobertura | Limpia campos de suspensión; evento + auditoría; no restaura sesiones. |
| T11 | Cualquiera | Anonimizar cuenta | Usuario solicita baja | `canceled` | `canceled_at`; limpia campos de suspensión; evento; conserva pagos; no hay más acceso. |
| T12 | `canceled` | Cualquier mutación | — | — | 409 `subscription_canceled`; no reactivable. |
| T13 | `suspended` | Aprobar pago | Admin | `suspended` | Actualiza cobertura; no cambia estado; evento `payment_approved`. |
| T14 | `suspended` | Extensión | Admin | `suspended` | Ajusta cobertura; no cambia estado; evento. |

**D-01:** la inicialización de las dos cuentas existentes produce el mismo estado y eventos que T3 (`pending → active`), con una excepción controlada: el pago se crea ya aprobado en la misma transacción y `period_start` es la fecha oficial de activación. No crea un estado nuevo ni una excepción de acceso: el usuario sigue necesitando su pago aprobado.

### 5.3 Estado efectivo de acceso

El estado mostrado al usuario y el estado de autorización se calculan así, en orden de prioridad:

| Prioridad | Condición | `access_state` | HTTP en endpoints financieros |
| --- | --- | --- | --- |
| 1 | Usuario no autenticado / token inválido | — | 401 `authentication_required` / `invalid_token` |
| 2 | `User.is_active = False` o `anonymized_at` no nulo | — | 401 (SimpleJWT rechaza) |
| 3 | `User.must_change_password = True` | `password_change_required` | 403 `password_change_required` |
| 4 | `User.terms_accepted_at IS NULL` | `terms_required` | 403 `terms_required` |
| 5 | Sin `Subscription` | `pending` | 403 `subscription_pending` |
| 6 | `Subscription.status = canceled` | `canceled` | 403 `subscription_canceled` |
| 7 | `Subscription.suspended_at` no nulo | `suspended` | 403 `subscription_suspended` |
| 8 | `coverage_end IS NULL` | `pending` | 403 `subscription_pending` |
| 9 | `today > coverage_end` | `expired` | 403 `subscription_expired` |
| 10 | Resto | `active` | Permitido |

`today = apps.common.dates.business_today()` (America/Bogota). No se usa la fecha UTC.

**Regla de no confianza:** `access_state` se calcula en el backend en cada petición. El frontend solo lo usa para UX. Un token de acceso todavía válido después de una suspensión sigue siendo criptográficamente válido, pero la permission consulta `suspended_at` y devuelve 403. Un cambio de contraseña invalida el token por `CHECK_REVOKE_TOKEN`; una desactivación lo invalida porque SimpleJWT rechaza usuarios inactivos.

### 5.4 Estados de pago

```mermaid
stateDiagram-v2
    [*] --> pending: reporte de usuario o registro admin
    pending --> approved: aprobación admin
    pending --> rejected: rechazo admin con motivo
    approved --> voided: anulación admin con motivo
    rejected --> [*]
    voided --> [*]
```

- `pending`: no afecta cobertura; puede ser reportado por el usuario (máx. uno) o creado por admin.
- `approved`: afecta cobertura; no se edita; para corregir se anula.
- `rejected`: no afecta cobertura; el usuario puede volver a reportar.
- `voided`: conserva periodo histórico para auditoría, pero deja de contar; solo se permite anular el pago aprobado más reciente y si no hay extensiones posteriores.
- No existe `deleted`; no se borran filas.

### 5.5 Estados de token de reset

| Estado | Condición | Transición |
| --- | --- | --- |
| Activo | `used_at IS NULL AND invalidated_at IS NULL AND expires_at > now()` | Puede consumirse. |
| Usado | `used_at` no nulo | No reutilizable. |
| Invalidado | `invalidated_at` no nulo | No reutilizable. |
| Vencido | `expires_at <= now()` | No reutilizable; se puede marcar invalidado en limpieza. |

Un nuevo reset invalida el token activo anterior del mismo usuario. Un cambio de contraseña invalida todos los tokens activos. Una desactivación/anonimización también.

### 5.6 Independencia de `User.is_active`

| Situación | `is_active` | Suscripción | Login | Acceso financiero | Acceso admin |
| --- | --- | --- | --- | --- | --- |
| Usuario normal activo | `true` | `active` | Sí | Sí | No |
| Usuario pendiente | `true` | `pending` | Sí | No | No |
| Usuario vencido | `true` | `expired` | Sí | No | No |
| Usuario suspendido | `true` | `suspended` | **Sí** | No | No |
| Cuenta desactivada | `false` | Cualquiera | No | No | No |
| Cuenta anonimizada | `false` | `canceled` | No | No | No |
| Admin activo | `true` | Cualquiera/no aplica | Sí | Solo si su propia suscripción está activa | Sí |
| Admin con contraseña temporal | `true` | Cualquiera | Sí | No | No hasta cambiarla |

La suspensión **nunca** escribe `is_active=False`. La desactivación de cuenta **nunca** se usa como suscripción.

---

<a id="6-reglas-de-negocio-completas"></a>
## 6. Reglas de negocio completas

Se numeran para trazabilidad con pruebas y con el contrato. “Debe” indica obligación del backend.

### 6.1 Precio, moneda y configuración

- **BR-SUB-001.** El precio mensual inicial es **10.000 COP**. Se almacena en `SubscriptionPlan.amount` como `10000.00`; la moneda es COP y no se permite otra.
- **BR-SUB-002.** El precio es configurable centralmente por administración. Un cambio crea un nuevo `SubscriptionPlan` activo, desactiva el anterior y audita `before/after` con motivo. No se edita el plan histórico.
- **BR-SUB-003.** El cambio de precio aplica solo a pagos creados después del cambio. Los pagos pendientes conservan su `plan` y `expected_amount`; se aprueban al precio original.
- **BR-SUB-004.** El precio debe ser mayor que cero, máximo 999.999.999.999,99 por el `DecimalField(14,2)`, con dos decimales. Se rechazan `float`, notación científica y más de dos decimales.
- **BR-SUB-005.** La configuración de pago (Nequi, efectivo, instrucciones, soporte) es un singleton. Si está incompleta, `configured=false`; no se permite reportar pagos y la UI indica contactar a administración. No se inventan números ni datos.
- **BR-SUB-006.** Los métodos permitidos son exclusivamente `nequi` y `cash`. Cualquier otro valor produce 400 `validation_error`/`invalid_payment_method`.
- **BR-SUB-007.** No se almacenan comprobantes ni archivos en el MVP. `reference` y `note` son opcionales. No se exige receipt para aprobar.

### 6.2 Registro, onboarding y primer acceso

- **BR-SUB-008.** El registro público crea usuario, categorías predeterminadas y `Subscription(status=pending)` en una única transacción. Si falla cualquier paso, no se crea nada.
- **BR-SUB-009.** El registro devuelve tokens para que el usuario pueda iniciar sesión y ver la pantalla de pago, pero **no** concede acceso financiero.
- **BR-SUB-010.** No existe trial, periodo de gracia automático ni acceso provisional. El primer acceso financiero ocurre cuando un pago es aprobado por administración.
- **BR-SUB-011.** Un usuario pendiente puede: iniciar sesión, ver/editar su perfil, cambiar contraseña, aceptar términos, ver su suscripción, ver sus pagos, reportar un pago (si la configuración está completa y no tiene otro pendiente) y cerrar sesión.
- **BR-SUB-012.** Un usuario pendiente no puede acceder a categorías, movimientos, presupuestos, metas, fondo, dashboard, reportes ni analítica.
- **BR-SUB-013.** La creación manual por administración crea una suscripción `pending`. El usuario debe completar activación/contraseña/términos según el modo elegido.
- **BR-SUB-014.** Los usuarios staff no reciben bypass de suscripción en endpoints financieros. Si un staff usa la app financiera, necesita su propia suscripción activa.

### 6.3 Pagos manuales

- **BR-SUB-015.** El usuario reporta un pago con método, referencia opcional y nota opcional. El importe lo fija el servidor desde el plan activo; el usuario **no** puede enviar `amount`, `status`, `plan`, `user` ni fechas de cobertura.
- **BR-SUB-016.** Un usuario puede tener como máximo un pago `pending`. Si ya existe, un nuevo reporte devuelve 409 `pending_payment_exists`.
- **BR-SUB-017.** El administrador puede crear un pago manual (`source=admin_manual`) para una suscripción. Si el importe difiere de `expected_amount`, debe indicar `amount_override_reason` (mínimo 5 caracteres) y queda auditado. El override es para corregir diferencias/redondeos, **no** para prorratear: si se aprueba un importe parcial, el admin está concediendo un mes completo bajo su responsabilidad y queda registrado.
- **BR-SUB-018.** Un pago pendiente puede aprobarse o rechazarse. La aprobación calcula la cobertura; el rechazo exige motivo visible (5–500) y no altera la cobertura.
- **BR-SUB-019.** La aprobación es atómica: bloquea pago y suscripción, valida estado, calcula periodo, actualiza pago/suscripción, crea evento y auditoría en una transacción.
- **BR-SUB-020.** Aprobar un pago ya aprobado es idempotente: devuelve 200 con el estado actual, sin duplicar cobertura ni eventos. Rechazar un pago ya rechazado es idempotente. Anular un pago ya anulado es idempotente.
- **BR-SUB-021.** No se puede aprobar un pago `rejected`/`voided`; no se puede rechazar un pago `approved`/`voided`; no se puede anular un pago `pending`/`rejected`. Código 409 `payment_not_pending` o `invalid_payment_transition`.
- **BR-SUB-022.** Un pago aprobado no se edita. Para corregir importe, método, referencia o periodo se anula y se crea un pago nuevo. La anulación conserva el periodo histórico y el evento.
- **BR-SUB-023.** Solo se puede anular el pago aprobado más reciente de la suscripción. Si hay una extensión posterior a ese pago, la anulación se bloquea con 409 `payment_followed_by_extension` para no corromper la cobertura.
- **BR-SUB-024.** Al anular el último pago, la cobertura se recalcula desde los pagos aprobados restantes. Si no queda ninguno, la suscripción vuelve a `pending` (salvo suspensión/cancelación), con `coverage_*=NULL` y `billing_anchor_day=NULL`. No se borra nada.
- **BR-SUB-025.** La referencia Nequi no vacía es única globalmente entre pagos `pending` y `approved`; la referencia de efectivo es única por usuario. Duplicado => 409 `duplicate_payment_reference`. Si es un falso positivo, el admin puede registrar sin referencia y dejar la original en la nota interna, auditado.
- **BR-SUB-026.** El pago no crea `Movement`, no toca categorías, no entra en presupuestos, no altera metas/fondo y no aparece en dashboard/reportes. Es un ledger separado.
- **BR-SUB-027.** No hay devolución automática ni prorrateo. Anular un pago es una corrección administrativa, no un reembolso; el dinero se gestiona fuera del sistema.
- **BR-SUB-028.** Los pagos y eventos se conservan aunque la cuenta se anonimice; la suscripción pasa a `canceled`.

### 6.4 Periodos, renovaciones y fechas 29/30/31

Notación:

- `today` = fecha de negocio en America/Bogota.
- `coverage_start` = inicio de la cobertura continua actual.
- `coverage_end` = último día cubierto (inclusivo).
- `anchor` = día ancla 1–31.
- `period_end(start, anchor)` = día anterior a la fecha ancla del mes siguiente, ajustando el ancla al último día del mes si no existe.

```text
def last_day(year, month):
    return calendar.monthrange(year, month)[1]

def anchor_date(year, month, anchor):
    return date(year, month, min(anchor, last_day(year, month)))

def period_end(start, anchor):
    if start.month == 12:
        y, m = start.year + 1, 1
    else:
        y, m = start.year, start.month + 1
    return anchor_date(y, m, anchor) - timedelta(days=1)
```

La función **no** usa “30 días”; usa el calendario y el ancla. `anchor` se conserva entre renovaciones tempranas y se reinicia en tardías/extensiones según §6.4.

Algoritmo de aprobación:

```text
aprobacion = fecha local de approved_at
si coverage_end IS NULL:                      # primer pago
    start = aprobacion
    anchor = aprobacion.day
si aprobacion <= coverage_end:                # temprano o el mismo día de vencimiento
    start = coverage_end + 1 día
    anchor = billing_anchor_day o start.day
si aprobacion > coverage_end:                 # tardío
    start = aprobacion
    anchor = aprobacion.day

nuevo_end = period_end(start, anchor)
si es primer pago o tardío:
    coverage_start = start
coverage_end = nuevo_end
billing_anchor_day = anchor
```

- **BR-SUB-029.** Cada pago aprobado acredita exactamente un mes calendario. No se acreditan 30 días fijos.
- **BR-SUB-030.** Renovación temprana: si el pago se aprueba antes o el mismo día de `coverage_end`, el nuevo periodo empieza **el día siguiente** a `coverage_end`. Los días restantes no se pierden ni se solapan.
- **BR-SUB-031.** Renovación tardía: si el pago se aprueba después de `coverage_end`, el nuevo periodo empieza en la **fecha de aprobación**. No se concede cobertura retroactiva por los días del hueco.
- **BR-SUB-032.** Varios pagos tempranos se apilan en orden de aprobación. Cada uno empieza después del anterior y extiende `coverage_end`; no se solapan.
- **BR-SUB-033.** El fin de periodo es inclusivo. El acceso se pierde cuando `today > coverage_end`; es decir, el día siguiente al último día cubierto a las 00:00 de Bogotá. No hay horas extra ni gracia.
- **BR-SUB-034.** El ancla se conserva en renovaciones tempranas para no acortar meses sucesivos. Ejemplo: primer pago 31 de enero → cobertura 31 ene–27 feb (ancla 31); renovación temprana → 28 feb–30 mar; siguiente → 31 mar–29 abr.
- **BR-SUB-035.** Si el mes destino no tiene el día ancla, se usa el último día del mes. El fin es el día anterior a esa fecha. Ejemplos:
  - 31 ene → 27 feb (año no bisiesto) o 28 feb (bisiesto).
  - 30 ene → 27 feb (no bisiesto) o 28 feb (bisiesto).
  - 29 ene → 27 feb (no bisiesto) o 28 feb (bisiesto).
  - 31 mar → 29 abr.
  - 30 abr → 29 may (ancla 30; el siguiente periodo empieza el 30 may).
- **BR-SUB-036.** Una renovación tardía reinicia el ancla al día de aprobación. Ejemplo: venció 14 feb; se aprueba 20 mar → cobertura 20 mar–19 abr (ancla 20).
- **BR-SUB-037.** La fecha de `reported_paid_at` no decide la vigencia; solo la fecha de aprobación. Un pago reportado antes y aprobado después sigue la regla de tardío/temprano según aprobación.
- **BR-SUB-038.** Si un pago se aprueba mientras la suscripción está suspendida, la cobertura se calcula igual; el estado sigue `suspended` y la reactivación decidirá `active`/`expired`.
- **BR-SUB-039.** Si un pago se aprueba sobre una suscripción `canceled`, se rechaza 409 `subscription_canceled`.
- **BR-SUB-040.** Los pagos no se pueden aprobar con periodo que se solape con otro pago aprobado. El servicio lo verifica y las constraints de `period_start`/`period_end` actúan como respaldo.

**Ejemplos completos:**

| Caso | Aprobación | Cobertura | Explicación |
| --- | --- | --- | --- |
| Primer pago | 2026-01-15 | 2026-01-15 → 2026-02-14 | Ancla 15; fin día anterior al 15 de febrero. |
| Temprano | 2026-01-20 (cubierto hasta 02-14) | 2026-02-15 → 2026-03-14 | No se pierden los días 15–14 ya pagados. |
| Tardío | 2026-03-20 (venció 02-14) | 2026-03-20 → 2026-04-19 | Empieza en aprobación; no retroactivo. |
| 31 de enero | 2026-01-31 | 2026-01-31 → 2026-02-27 | Ancla 31; febrero 2026 tiene 28 días. |
| 31 de enero bisiesto | 2028-01-31 | 2028-01-31 → 2028-02-28 | Febrero 2028 tiene 29 días. |
| Renovación tras 31 ene | 2026-02-10 | 2026-02-28 → 2026-03-30 | Se conserva ancla 31; siguiente ancla 31 mar. |
| 30 de abril | 2026-04-30 | 2026-04-30 → 2026-05-29 | Ancla 30; el siguiente periodo empieza el 30 de mayo. |
| 29 de febrero bisiesto | 2028-02-29 | 2028-02-29 → 2028-03-28 | Ancla 29; siguiente 29 mar. |

### 6.5 Extensiones y ajustes manuales

- **BR-SUB-041.** Solo un administrador puede extender o ajustar la vigencia. No existe gracia automática.
- **BR-SUB-042.** La extensión requiere un motivo (5–500) y queda en `SubscriptionExtension`, `SubscriptionEvent` y `AdminAuditLog`.
- **BR-SUB-043.** `days_delta` permite 1–365 para extender y -365..-1 para corregir/acortar. No se permite 0.
- **BR-SUB-044.** No se puede extender una suscripción sin ningún pago aprobado (`coverage_end IS NULL`): 409 `first_payment_required`. Esto preserva la regla de primer acceso pagado.
- **BR-SUB-045.** Extensión de una suscripción activa: `new_end = coverage_end + days_delta`; `coverage_start` no cambia; `anchor = new_end.day`.
- **BR-SUB-046.** Extensión con cobertura vencida (aunque el `status` sea `expired` o `suspended`): solo positiva; `coverage_start = today`; `new_end = today + days_delta - 1`; `anchor = new_end.day`; si no está suspendida, pasa a `active`.
- **BR-SUB-047.** Extensión de una suspendida: ajusta cobertura, no cambia `suspended`; al reactivar se recalcula `active`/`expired`. Si su cobertura ya estaba vencida, aplica la regla de extensión vencida (solo positiva, inicio hoy).
- **BR-SUB-048.** Un ajuste negativo no puede dejar `coverage_end < today` si la suscripción está activa, ni menor que `coverage_start`. Si se quiere quitar todo el acceso, se usa suspensión o anulación del pago, no un fin negativo.
- **BR-SUB-049.** Las extensiones no se editan ni borran; una corrección se hace con otro ajuste de signo contrario y motivo, ambos auditados.
- **BR-SUB-050.** Anular un pago aprobado se bloquea si existe una extensión posterior a ese pago; primero debe corregirse/ajustarse la extensión con otro ajuste y luego anular, o usar soporte. Esto evita coberturas incoherentes.

### 6.6 Suspensión y reactivación

- **BR-SUB-051.** La suspensión es una decisión administrativa independiente de la expiración y de `User.is_active`.
- **BR-SUB-052.** Suspender exige `reason` interno (5–1000) y `user_message` visible (5–500). El mensaje no debe contener notas internas.
- **BR-SUB-053.** Suspender no cambia `coverage_start`, `coverage_end` ni `is_active`. No concede ni quita días.
- **BR-SUB-054.** Un usuario suspendido puede iniciar sesión y acceder a `/users/me/`, `/users/me/password/`, `/users/me/accept-terms/`, `/subscriptions/me/`, sus pagos/eventos y logout. No puede acceder a endpoints financieros.
- **BR-SUB-055.** Un token de acceso todavía vigente no otorga acceso financiero: `HasActiveSubscription` consulta `suspended_at` en cada petición y devuelve 403 `subscription_suspended`.
- **BR-SUB-056.** Al suspender se revocan los refresh tokens (defensa en profundidad) y se registra evento/auditoría. El login sigue permitido; el usuario puede volver a iniciar sesión y ver el mensaje.
- **BR-SUB-057.** La reactivación limpia `suspended_at`, `suspended_by`, `suspension_reason` y `suspension_message`, fija `reactivated_at` y decide el estado:
  - `pending` si no hay cobertura;
  - `expired` si `today > coverage_end`;
  - `active` si hay cobertura vigente.
- **BR-SUB-058.** Reactivar no cambia `is_active`; si la cuenta está desactivada, el usuario sigue sin poder iniciar sesión. La respuesta admin incluye `account_active` para evitar ambigüedad.
- **BR-SUB-059.** No se puede suspender una suscripción `canceled` (409 `subscription_canceled`). No se puede suspender a un staff (409 `cannot_suspend_staff`) para evitar bloqueos operativos.
- **BR-SUB-060.** Suspender una suscripción ya suspendida es idempotente: devuelve 200; si cambia el mensaje/motivo, se actualiza y se audita `suspension_message_updated`. Reactivar una no suspendida devuelve 200 con el estado actual.

### 6.7 Expiración

- **BR-SUB-061.** La expiración es automática por fechas: ocurre cuando `today > coverage_end` en America/Bogota. No requiere job para la seguridad; la permission lo evalúa.
- **BR-SUB-062.** No hay días de gracia automáticos. Un job diario `expire_subscriptions` actualiza `status` a `expired` y crea el evento `subscription_expired`; es idempotente (no duplica eventos si ya está expirada).
- **BR-SUB-063.** Si la suscripción está suspendida y la cobertura vence, el estado sigue `suspended`; al reactivar se convierte en `expired`.
- **BR-SUB-064.** Un usuario vencido puede iniciar sesión, ver su estado, reportar un nuevo pago y ver su historial; no accede a datos financieros.
- **BR-SUB-065.** Un pago aprobado después del vencimiento reactiva el acceso con cobertura desde la fecha de aprobación (regla tardía). No se recuperan días del hueco.
- **BR-SUB-066.** La UI muestra `coverage_end` como último día cubierto y `days_remaining = (coverage_end - today).days + 1` si hay cobertura; 0 si venció. Para suspendida, se muestra la cobertura pero el acceso está bloqueado.

### 6.8 Administración de usuarios

- **BR-SUB-067.** La creación manual de usuarios es exclusiva de administración. El usuario puede crearse con invitación (token) o contraseña temporal; en ambos casos la suscripción nace `pending`.
- **BR-SUB-068.** Si se usa invitación: el usuario no tiene contraseña usable; se genera un token de un solo uso, se guarda su hash y se muestra una sola vez al admin. El usuario establece contraseña y acepta términos en `/auth/password-reset/confirm/`.
- **BR-SUB-069.** Si se usa contraseña temporal: el servidor la genera (nunca el admin la elige), se devuelve una sola vez, `must_change_password=true` y se revocan sesiones. El usuario debe cambiarla antes de acceder a finanzas o administración.
- **BR-SUB-070.** El administrador nunca puede leer una contraseña existente ni el hash. No hay endpoint que devuelva `password`. Los serializers excluyen el campo y la auditoría lo redacta.
- **BR-SUB-071.** El reset administrativo invalida tokens de reset anteriores, revoca refresh tokens y deja la contraseña anterior inutilizable si se emite token (se usa `set_unusable_password`) o la reemplaza si es temporal.
- **BR-SUB-072.** El token de reset es de un solo uso, expira (24 h por defecto), se guarda hasheado y se invalida al cambiar la contraseña, al emitir otro, al desactivar o anonimizar la cuenta.
- **BR-SUB-073.** La edición de usuario por admin permite `full_name` y, si se aprueba la decisión pendiente, `email`; no permite cambiar contraseña, `is_active`, `is_staff` ni `is_superuser` en el mismo endpoint. Los roles se cambian en un endpoint separado y solo por superusuario.
- **BR-SUB-074.** El cambio de rol no puede dejar el sistema sin superusuario; un admin no puede quitarse a sí mismo el último rol de superusuario. Todo cambio se audita y revoca sesiones.
- **BR-SUB-075.** Desactivar una cuenta (`is_active=false`) es distinto de suspender: impide login, revoca refresh y tokens de reset, y no modifica la suscripción. Reactivar la cuenta restaura el login; el acceso financiero depende de la suscripción.
- **BR-SUB-076.** El admin no puede desactivarse a sí mismo ni desactivar al último superusuario. Tampoco puede desactivar/anonimizar datos financieros; no hay endpoint para borrar movimientos.
- **BR-SUB-077.** La baja voluntaria de cuenta (existente) anonimiza y desactiva; el servicio de suscripciones marca `canceled` y conserva pagos/eventos. No se eliminan datos financieros.

### 6.9 Seguridad, auditoría y privacidad

- **BR-SUB-078.** Toda operación administrativa sensible se ejecuta en transacción atómica y deja exactamente una entrada de auditoría por objetivo si y solo si la transacción confirma; los reintentos no duplican entradas. La inicialización D-01 es una sola transacción con una entrada por cuenta (`bootstrap_payment_registered`).
- **BR-SUB-079.** Las operaciones aditivas (crear pago, extender, cambiar precio, crear usuario, emitir reset) requieren `Idempotency-Key`; las transiciones de estado son naturalmente idempotentes (aprobar/aprobar, suspender/suspender, etc.).
- **BR-SUB-080.** La auditoría nunca almacena contraseñas, tokens planos, hashes de token, access/refresh tokens ni cabeceras de autorización.
- **BR-SUB-081.** Los mensajes de error de login/reset no revelan si un correo existe. Los 404 de recursos de otro usuario no revelan existencia.
- **BR-SUB-082.** El frontend no es autoridad: aunque oculte botones o rutas, el backend valida rol, estado, propiedad e importes en cada petición.
- **BR-SUB-083.** Los pagos de suscripción son datos financieros del negocio, separados de las finanzas personales del usuario; el admin ve solo lo necesario para gestionar la suscripción, no los movimientos personales.
- **BR-SUB-084.** La retención de auditoría y tokens se define con criterio legal/operativo; los tokens vencidos pueden purgarse, los pagos/eventos/auditoría no se borran desde la API.

### 6.10 Casos límite y decisiones explícitas

| Caso | Comportamiento |
| --- | --- |
| Usuario paga antes del vencimiento | Se apila después del fin actual; no se pierde nada. |
| Usuario paga el mismo día del vencimiento | Se considera temprano; nuevo periodo empieza al día siguiente. |
| Usuario paga después del vencimiento | Nuevo periodo empieza en la fecha de aprobación; sin retroactivos. |
| Pago reportado antes, aprobado después del vencimiento | Manda la fecha de aprobación (tardío). |
| Varios pagos pendientes | Permitido solo uno por usuario; admin debe resolverlo. |
| Pago duplicado con la misma referencia | 409; no se aprueba dos veces. |
| Pago con importe distinto | Usuario no puede; admin solo con motivo de override. |
| Precio cambia mientras hay pago pendiente | El pago mantiene el precio anterior; el nuevo precio aplica a pagos nuevos. |
| Suspensión con cobertura vigente | Acceso bloqueado; cobertura intacta; reactivación vuelve a activo. |
| Suspensión con cobertura vencida | Acceso bloqueado; reactivación vuelve a vencido. |
| Suspensión antes del primer pago | Estado suspendido; reactivación vuelve a pendiente. |
| Extensión de vencida | Cobertura desde hoy; no se cobran días pasados. |
| Extensión negativa | Solo si no deja el fin antes de hoy/inicio; se audita. |
| Anular el último pago | Recalcula cobertura; puede volver a pendiente/vencido. |
| Anular un pago no reciente | 409; solo el más reciente. |
| Anular pago con extensión posterior | 409; evita corrupción. |
| Cuenta desactivada con suscripción activa | No puede login; suscripción intacta; al reactivar cuenta vuelve según cobertura. |
| Cuenta anonimizada | Suscripción cancelada; pagos conservados; sin login. |
| Staff sin suscripción | No accede a finanzas, sí a `/admin` si es staff. |
| Admin con contraseña temporal | No accede a `/admin` hasta cambiarla. |
| Token de reset usado dos veces | 400 `invalid_or_expired_token`. |
| Token de reset tras cambio de contraseña | Inválido. |
| Token de reset tras nueva emisión | El anterior se invalida. |
| Fecha 31 en mes de 30 días | Se ajusta al último día; fin el día anterior al ancla. |
| Año bisiesto | Febrero 29 se respeta; el ancla se ajusta. |
| Zona horaria | Todo se decide en America/Bogota, no UTC. |

### 6.11 Inicialización de las cuentas existentes (D-01)

- **BR-SUB-085.** La política aprobada para usuarios existentes es la opción A: el backfill crea `Subscription(status=pending)` para **todos** los usuarios existentes, incluidos staff y superusuarios. Ninguno recibe acceso financiero mientras no tenga un pago aprobado; no existe `legacy-active` ni gracia automática.
- **BR-SUB-086.** La única excepción es la inicialización explícita de las **dos cuentas existentes declaradas por el propietario** (propietario y amigo). Se ejecuta una sola vez, mediante el comando de §11.3, con un manifiesto cerrado que contiene UUID, email, método real (`nequi` o `cash`), referencia/nota opcionales. No se crean cuentas, no se modifican UUID, email, nombre, contraseña, `is_active`, `date_joined` ni ningún dato personal.
- **BR-SUB-087.** Cada una de las dos cuentas recibe exactamente un `SubscriptionPayment(status=approved, source=admin_manual)` por **10.000,00 COP**, con `bootstrap_key="d01:<user_uuid>"`, `created_by`/`approved_by` iguales al superusuario ejecutor, método tomado del manifiesto y referencia/nota opcionales. El pago no crea `Movement` ni afecta finanzas personales; se audita con `bootstrap_payment_registered`.
- **BR-SUB-088.** El primer periodo empieza en la **fecha oficial de activación** del módulo, en America/Bogota. Se calcula con el mismo algoritmo de §6.4: ancla = día de activación, `period_end = period_end(activation_date, activation_date.day)`. Si el día no existe en el mes siguiente, se ajusta al último día y el fin es el día anterior. No se usa “30 días”.
- **BR-SUB-089.** El bootstrap es atómico para las dos cuentas: una sola transacción, bloqueo de las dos `Subscription` en orden de UUID y cualquier fallo revierte ambos pagos, ambas suscripciones, eventos y auditoría. La constraint `subscriptions_bootstrap_key_uniq` y la transacción garantizan que reintentos o ejecuciones concurrentes no dupliquen pagos.
- **BR-SUB-090.** El propietario y cualquier administrador siguen sujetos a `HasActiveSubscription` para las funcionalidades financieras personales. El permiso administrativo (`IsAdminUser`/`IsSuperUser`) solo habilita el panel `/api/v1/admin/`; no es un bypass de suscripción. La inicialización no concede acceso gratuito por rol.
- **BR-SUB-091.** Después de la activación se verifica que ambas cuentas pueden iniciar sesión y acceder a sus finanzas, que cada una tiene un solo pago inicial aprobado, que la cobertura y la auditoría son correctas y que el conteo de usuarios y los datos personales no cambiaron. Si falta el pago real de una de las dos, no se ejecuta el bootstrap y ambas permanecen `pending`.

<a id="7-contrato-de-api"></a>
## 7. Contrato de API

### 7.1 Convenciones

- **Base:** `/api/v1/`.
- **Formato:** JSON UTF-8; `Content-Type: application/json`.
- **Autenticación:** `Authorization: Bearer <access>` salvo endpoints públicos.
- **Fechas de negocio:** `YYYY-MM-DD`; instantes ISO-8601 con offset (`2026-12-10T15:04:05-05:00`).
- **Dinero:** string decimal con dos decimales (`"10000.00"`), nunca número flotante.
- **UUID:** string en minúsculas.
- **Paginación:** `page` (1..N), `page_size` (1..100, default 20); respuesta `{count, next, previous, results}`.
- **Ordenamiento:** `ordering` con whitelist por endpoint; prefijo `-` para descendente.
- **Búsqueda:** `search` sobre campos declarados; nunca SQL libre.
- **Idempotencia:** header `Idempotency-Key` UUID v4 en operaciones aditivas indicadas.
- **Reautenticación admin:** header `X-Reauth-Token` en operaciones sensibles indicadas.
- **Errores:** sobre existente `{"error": {"code", "message", "details", "request_id"}}`. Los `details` de validación usan `{campo: [mensajes]}`.
- **No exposición:** ningún recurso devuelve `password`, `password_hash`, tokens de acceso/refresh ajenos, `token_hash`, cabeceras ni secretos internos.
- **Propiedad:** todo recurso de usuario se filtra por `request.user`; un UUID ajeno responde 404, no 403, para no revelar existencia.

### 7.2 Matriz de acceso por grupo

| Grupo | Endpoints | Permiso | Estados permitidos |
| --- | --- | --- | --- |
| Público | Registro, login, refresh, logout, CSRF, solicitud/confirmación de reset | `AllowAny` + CSRF/throttle según endpoint | — |
| Cuenta autenticada | `/users/me/`, cambio de contraseña, aceptar términos, baja | `IsAuthenticated` | Cualquier cuenta activa, incluida pendiente/vencida/suspendida |
| Suscripción propia | `/subscriptions/me/`, pagos propios, eventos propios | `IsAuthenticated` | Cualquier cuenta activa; reportar pago solo `pending`/`active`/`expired` |
| Finanzas privadas | Categorías, movimientos, presupuestos, metas, fondo, dashboard, reportes | `HasActiveSubscription` | Solo `access_state=active` |
| Administración | `/admin/...` | `IsAdminUser` (+ `IsSuperUser` donde se indique) | Staff activo con reautenticación vigente en operaciones sensibles |
| Finanzas de un admin | Mismos endpoints financieros | `HasActiveSubscription` | Solo si su propia suscripción está activa; `is_staff` no exime |

**Endpoints financieros que pasan a `HasActiveSubscription` (todos los métodos):**

| App | Rutas |
| --- | --- |
| `categories` | `GET/POST /categories/`, `GET/PATCH/DELETE /categories/{id}/` |
| `movements` | `GET/POST /movements/`, `GET/PATCH/DELETE /movements/{id}/` |
| `budgets` | `GET/POST /budgets/`, `GET/PATCH/DELETE /budgets/{id}/` |
| `savings` | `GET/POST /savings-goals/`, `GET/PATCH/DELETE /savings-goals/{id}/`, `GET/POST /savings-goals/{id}/contributions/`, `GET /savings-fund/`, `GET/POST /savings-fund/contributions/`, `GET/DELETE /savings-fund/contributions/{id}/`, `GET /savings-fund/movements/`, `GET/POST /savings-fund/withdrawals/` |
| `analytics` | `GET /dashboard/summary/`, `GET /reports/overview/` |

Cualquier endpoint financiero futuro (nuevos reportes, exportaciones, analítica, presupuestos compartidos, etc.) **debe** declarar `HasActiveSubscription` desde su creación. Se añadirá una prueba que recorra el URLconf y falle si una ruta bajo estos prefijos no tiene la permission.

### 7.3 Recursos de salida

#### `AccessResource`

```json
{
  "state": "active",
  "subscription_status": "active",
  "coverage_start": "2026-12-01",
  "coverage_end": "2026-12-31",
  "days_remaining": 22,
  "server_date": "2026-12-10",
  "must_change_password": false,
  "terms_required": false,
  "is_admin": false,
  "message": null
}
```

`state` ∈ `pending`, `active`, `expired`, `suspended`, `canceled`, `password_change_required`, `terms_required`.
`message` es un texto seguro para UI; nunca incluye `suspension_reason` interno.

#### `SubscriptionResource` (usuario)

```json
{
  "id": "uuid",
  "status": "active",
  "access_state": "active",
  "coverage_start": "2026-12-01",
  "coverage_end": "2026-12-31",
  "days_remaining": 22,
  "billing_anchor_day": 1,
  "plan": {"id": "uuid", "amount": "10000.00", "currency": "COP"},
  "suspended": false,
  "suspension_message": null,
  "suspended_since": null,
  "pending_payment": null,
  "can_report_payment": true,
  "payment_configuration": {
    "configured": true,
    "nequi_number": "3001234567",
    "nequi_holder_name": "Titular",
    "cash_instructions": "…",
    "general_instructions": "…",
    "support_contact": "…"
  },
  "server_date": "2026-12-10"
}
```

- `can_report_payment=false` si está suspendida, cancelada, hay un pago pendiente, la configuración está incompleta, o el usuario tiene cambio de contraseña/términos pendientes.
- `suspension_message` se muestra; `suspension_reason` nunca.
- `coverage_end` es inclusivo.

#### `PaymentResource` (usuario)

```json
{
  "id": "uuid",
  "status": "pending",
  "method": "nequi",
  "amount": "10000.00",
  "expected_amount": "10000.00",
  "currency": "COP",
  "reference": "M123",
  "note": "Pago de diciembre",
  "reported_paid_at": "2026-12-09",
  "created_at": "2026-12-09T18:00:00-05:00",
  "approved_at": null,
  "period_start": null,
  "period_end": null,
  "rejection_reason": null,
  "void_reason": null,
  "plan": {"id": "uuid", "amount": "10000.00", "currency": "COP"}
}
```

#### `AdminUserResource`

```json
{
  "id": "uuid",
  "email": "usuario@example.com",
  "full_name": "Nombre Apellido",
  "is_active": true,
  "role": "user",
  "must_change_password": false,
  "terms_accepted": true,
  "invited_at": null,
  "date_joined": "2026-11-01T10:00:00-05:00",
  "subscription": {
    "id": "uuid",
    "status": "active",
    "coverage_end": "2026-12-31",
    "days_remaining": 22,
    "suspended": false
  },
  "payments_count": 3,
  "last_payment": {"id": "uuid", "status": "approved", "amount": "10000.00", "approved_at": "2026-12-01T09:00:00-05:00"},
  "last_login": null
}
```

No incluye movimientos, presupuestos, metas, fondo, dashboard ni reportes personales. `last_login` depende de que se actualice en login; si no existe, `null` (no inventar).

#### `AdminPaymentResource`

Incluye todos los campos de `PaymentResource` más:

```json
{
  "source": "user_report",
  "review_note": "",
  "amount_override_reason": "",
  "user": {"id": "uuid", "email": "usuario@example.com", "full_name": "Nombre"},
  "subscription": {"id": "uuid", "status": "active", "coverage_end": "2026-12-31"},
  "created_by": {"id": "uuid", "email": "admin@example.com"},
  "approved_by": null,
  "rejected_by": null,
  "voided_by": null
}
```

#### `AdminSubscriptionResource`

Incluye `SubscriptionResource` sin datos de pago personales más:

```json
{
  "user": {"id": "uuid", "email": "usuario@example.com", "full_name": "Nombre", "is_active": true},
  "suspension_reason": "Motivo interno",
  "suspended_by": {"id": "uuid", "email": "admin@example.com"},
  "reactivated_at": null,
  "canceled_at": null,
  "payments_summary": {"pending": 0, "approved": 2, "rejected": 0, "voided": 0},
  "extensions_count": 1,
  "last_event_at": "2026-12-01T09:00:00-05:00"
}
```

#### `AdminAuditResource`

```json
{
  "id": "uuid",
  "actor": {"id": "uuid", "email": "admin@example.com"} ,
  "action": "payment_approved",
  "target_type": "payment",
  "target_id": "uuid",
  "reason": "Pago verificado en Nequi",
  "before": {"status": "pending"},
  "after": {"status": "approved", "period_start": "2026-12-01", "period_end": "2026-12-31"},
  "request_id": "req_…",
  "ip_address": "190.0.0.1",
  "created_at": "2026-12-01T09:00:00-05:00"
}
```

`before/after` se redactan; no contienen contraseñas, tokens ni datos financieros personales.

#### `AdminDashboardResource`

```json
{
  "generated_at": "2026-12-10T10:00:00-05:00",
  "timezone": "America/Bogota",
  "currency": "COP",
  "users": {"total": 120, "active_accounts": 118, "new_this_month": 7},
  "subscriptions": {
    "active": 80,
    "pending": 20,
    "expired": 15,
    "suspended": 3,
    "canceled": 2,
    "expiring_in_7_days": 9
  },
  "payments": {
    "pending_count": 4,
    "approved_this_month_count": 60,
    "revenue_this_month": "600000.00",
    "revenue_total": "2450000.00",
    "rejected_this_month": 2
  },
  "configuration": {"configured": true, "active_plan_amount": "10000.00"},
  "recent": {
    "pending_payments": [],
    "expiring_subscriptions": [],
    "recent_events": []
  }
}
```

> Ejemplo ilustrativo con cifras ficticias; no representa el inventario D-01 (2 cuentas) ni datos de producción. Las cifras reales se calculan de la base de datos.

**Definiciones exactas (no hay cifras inventadas):**

- `users.total`: usuarios con `anonymized_at IS NULL`; los anonimizados no se cuentan (se documenta en la UI).
- `users.active_accounts`: `is_active=true` y `anonymized_at IS NULL`.
- `users.new_this_month`: `date_joined` dentro del mes calendario actual en Bogotá (Django lo expone en `User`; no existe `created_at` en el modelo actual).
- `subscriptions.active`: estado efectivo `active` (cobertura vigente, sin suspensión); no depende solo de `status`, para no mostrar datos obsoletos si el job aún no corrió.
- `subscriptions.pending`: estado efectivo `pending` (sin cobertura y sin suspensión).
- `subscriptions.expired`: estado efectivo `expired` (cobertura vencida y sin suspensión).
- `subscriptions.suspended`: `suspended_at IS NOT NULL` (independiente de cobertura).
- `subscriptions.canceled`: `status=canceled`.
- `expiring_in_7_days`: `coverage_end BETWEEN today AND today+6` y no suspendidas/canceladas.
- `payments.pending_count`: pagos `pending`.
- `payments.approved_this_month_count`: pagos con `status=approved` y `approved_at` en el mes actual.
- `revenue_this_month`: `SUM(amount)` de pagos `approved` con `approved_at` en el mes actual; excluye `voided`; moneda COP.
- `revenue_total`: `SUM(amount)` de todos los pagos `approved`; excluye `voided`.
- Las métricas de ingresos usan la **fecha de aprobación** (criterio de caja), no el periodo cubierto.
- `configuration.configured`: misma regla de §4.6.
- `recent.*`: máximo 5 elementos, orden descendente; sin datos personales financieros.
- Si no hay datos: ceros y listas vacías; nunca valores simulados.

### 7.4 Autenticación y cuenta

#### `POST /api/v1/auth/register/` (modificado)

- **Permiso:** público; throttle de registro.
- **Entrada:** `full_name` (2–150), `email` (254, normalizado), `password` (validadores existentes), `accept_terms=true`.
- **Efecto transaccional:** crea `User`, categorías predeterminadas y `Subscription(status=pending)`; evento `subscription_created`; auditoría `user_created` con actor nulo/sistema.
- **Respuesta 201:**

```json
{
  "user": {"...": "UserResource"},
  "access": "jwt…",
  "token_type": "Bearer",
  "expires_in": 900,
  "access_state": {"state": "pending", "...": "..."},
  "subscription": {"id": "uuid", "status": "pending", "coverage_end": null}
}
```

**Compatibilidad:** `access` sigue siendo el token JWT, como en el contrato actual. El estado se añade en `access_state` para no romper clientes. No se renombra el token en esta versión.

- **Errores:** 400 `validation_error` (email inválido, contraseña débil, términos no aceptados), 409 `duplicate_resource` (c?digo existente para email duplicado en registro), 429 `rate_limited`.
- **Invariante:** si falla la creación de la suscripción, se revierte todo.

#### `POST /api/v1/auth/login/` (modificado)

- **Permiso:** público; throttles IP + cuenta.
- **Entrada:** `email`, `password`.
- **Respuesta 200:** igual que registro (token + `access_state` + `subscription` resumida). No incluye datos financieros.
- **Errores:** 401 `invalid_credentials` genérico para email inexistente, contraseña incorrecta, cuenta inactiva o anonimizada (comportamiento existente verificado en `authenticate_user`); 429 `rate_limited`. No se distingue el motivo para evitar enumeración.
- **Nota:** un usuario suspendido inicia sesión con 200 y `access_state.state=suspended`; no se bloquea el login.

#### `POST /api/v1/auth/refresh/` (modificado)

- **Permiso:** cookie de refresh válida + CSRF.
- **Respuesta 200:** `{access, token_type, expires_in, access_state}`. No se devuelve el refresh.
- **Errores:** 401 `invalid_token` (cookie borrada), 403 `csrf_failed`, 429.
- **Motivo:** al recargar la SPA, el frontend conoce el estado sin una llamada extra; `/users/me/` sigue siendo la fuente completa.

#### `POST /api/v1/auth/logout/`

- **Permiso:** cookie + CSRF; sin access.
- **Respuesta 204**; cookie borrada. Sin cambios.

#### `GET /api/v1/auth/csrf/`

- **Permiso:** público; 204 y cookie CSRF. Sin cambios.

#### `POST /api/v1/auth/password-reset/request/` (nuevo)

- **Permiso:** público; throttle por IP y por hash de email.
- **Entrada:** `email`.
- **Respuesta 202 siempre:** `{"message": "Si el correo existe, recibirás instrucciones para restablecer la contraseña."}`.
- **Efecto:** si el usuario existe, está activo y no anonimizado, y hay backend de correo configurado, crea token y envía enlace. Si no hay correo configurado, **no** crea un token inutilizable: responde genérico y el usuario debe contactar a administración, que emite el reset desde el panel. No se registra el email en logs ni se revela la existencia.
- **Errores:** 400 `validation_error`; 429 `rate_limited`.

> **Decisión pendiente:** si se desea que la solicitud pública genere un token visible para el administrador (para entrega manual), se necesita un modelo `PasswordResetRequest` o un estado “pendiente de entrega”. No se incluye por defecto para no almacenar secretos recuperables.

#### `POST /api/v1/auth/password-reset/confirm/` (nuevo)

- **Permiso:** público; throttle por IP y token.
- **Entrada:** `token` (string 32–128), `new_password` (validadores), `accept_terms` (bool, requerido si `terms_accepted_at IS NULL`).
- **Validaciones:** hash SHA-256 del token existe, no usado, no invalidado, no vencido; usuario activo y no anonimizado; contraseña distinta de la anterior (recomendado); términos aceptados si aplica.
- **Efecto transaccional:** `set_password`, `must_change_password=false`, `password_changed_at=now`, `terms_accepted_at=now` si aplica, marca token `used_at`, invalida todos los demás tokens activos, revoca refresh tokens, auditoría `password_reset_completed` (actor usuario) y `terms_accepted` si aplica.
- **Respuesta 200:** `{"message": "Contraseña actualizada. Inicia sesión.", "access_state": {"state": "pending|active|…"}}`. **No** emite tokens; obliga a login.
- **Errores:** 400 `invalid_or_expired_token`; 400 `validation_error` con detalles de contraseña débil o reutilizada; 400 `terms_acceptance_required`; 429.
- **Seguridad:** no se distingue token inexistente de vencido/usado.

#### `POST /api/v1/auth/reauth/` (nuevo)

- **Permiso:** `IsAuthenticated` + `IsAdminUser`.
- **Entrada:** `password`.
- **Respuesta 200:** `{"reauth_token": "…", "expires_in": 600}`.
- **Efecto:** valida contraseña; emite token firmado (Django `signing`, salt dedicado) con `uid`, huella del hash de contraseña y `exp`. No se almacena. Cambiar contraseña invalida el token porque cambia la huella.
- **Errores:** 400 `reauth_failed` (contrase?a incorrecta), 403 `admin_required`, 429 `rate_limited`.
- **Uso:** header `X-Reauth-Token` en operaciones sensibles. Un token vencido produce 403 `reauthentication_required`; el frontend pide contraseña y reintenta una vez.

### 7.5 Cuenta del usuario

#### `GET /api/v1/users/me/` (modificado)

- **Permiso:** `IsAuthenticated`.
- **Respuesta 200:** `UserResource` actual + `access_state` + `is_admin` (booleano derivado de `is_staff`, no de claims) + `must_change_password`.
- **Estados:** disponible para pendiente, vencido y suspendido; es la vía para mostrar el estado.

#### `PATCH /api/v1/users/me/` (modificado)

- **Permiso:** `IsAuthenticated`.
- **Entrada:** `full_name` (2–150). El email no se cambia en el MVP.
- **Respuesta 200:** `UserResource`.
- **Errores:** 400 `validation_error`.
- **Restricción:** no permite cambiar `email`, `password`, `is_active`, `is_staff`, `is_superuser`, `terms_accepted_at` ni campos de suscripción.

#### `POST /api/v1/users/me/accept-terms/` (nuevo)

- **Permiso:** `IsAuthenticated`.
- **Entrada:** `accept_terms=true`.
- **Efecto:** fija `terms_accepted_at` si es nulo; auditoría `terms_accepted`; no cambia otros datos.
- **Respuesta 200:** `UserResource` con `access_state`.
- **Errores:** 400 `terms_acceptance_required` si falta; 409 `terms_already_accepted` (idempotente, devolver 200 es aceptable).

#### `POST /api/v1/users/me/password/` (modificado)

- **Permiso:** `IsAuthenticated`.
- **Entrada:** `current_password`, `new_password` (el contrato actual puede variar; se mantiene el serializer existente).
- **Efecto:** cambia contraseña, fija `must_change_password=false`, `password_changed_at`, invalida tokens de reset activos, revoca refresh tokens y todos los access tokens quedan inválidos por `CHECK_REVOKE_TOKEN`.
- **Respuesta 204**; cookie de refresh borrada.
- **Errores:** 400 `reauth_failed` (contrase?a actual incorrecta); 400 `validation_error` con detalles de contrase?a d?bil o igual a la anterior.
- **Nota:** debe permitirse aunque la suscripción esté suspendida/vencida, porque es una acción de cuenta.

#### `POST /api/v1/users/me/deactivate/` (modificado)

- **Permiso:** `IsAuthenticated`; reautenticación con contraseña actual (patrón existente).
- **Efecto:** anonimiza/desactiva la cuenta, revoca refresh y tokens de reset, y marca la suscripción `canceled` conservando pagos/eventos. No borra datos financieros.
- **Respuesta 204**; cookie borrada.
- **Errores:** 400 `reauth_failed`; 403 si ya anonimizado (el login ya no lo permite).

### 7.6 Suscripción del usuario

#### `GET /api/v1/subscriptions/me/`

- **Permiso:** `IsAuthenticated`.
- **Respuesta 200:** `SubscriptionResource`. Si no existe (dato legado), devuelve 200 con `status=pending`, `coverage_end=null` y `needs_migration=true`; no crea datos en un GET (evitar efectos secundarios). El comando de reconciliación debe crearla.
- **Estados:** todos, incluida suspendida y cancelada (cancelada solo si la cuenta sigue activa; en la práctica no ocurre).

#### `GET /api/v1/subscriptions/me/payments/`

- **Permiso:** `IsAuthenticated`.
- **Filtros:** `status`, `method`, `ordering=-created_at` (whitelist), paginación.
- **Respuesta 200:** lista paginada de `PaymentResource` del usuario autenticado. No permite ver pagos de otros.

#### `POST /api/v1/subscriptions/me/payments/`

- **Permiso:** `IsAuthenticated`; **no** exige suscripción activa.
- **Estados permitidos:** `pending`, `active`, `expired`. **No** `suspended` ni `canceled`.
- **Requisitos de cuenta:** `must_change_password=false` (si no, 403 `password_change_required`) y términos aceptados (si no, 403 `terms_required`). Un usuario con contraseña temporal debe cambiarla y aceptar términos antes de reportar.
- **Entrada:**

```json
{
  "method": "nequi",
  "reference": "M123456",
  "note": "Pago de diciembre",
  "reported_paid_at": "2026-12-09"
}
```

- **Validaciones:**
  - `method` ∈ `nequi`, `cash` (obligatorio).
  - `reference` ≤100, opcional; si viene vacía se normaliza a `""`.
  - `note` ≤500, opcional.
  - `reported_paid_at` opcional, no futura (máx. hoy) y no anterior a 90 días; no decide vigencia.
  - `amount`, `plan`, `status`, `user`, `period_*` son **ignorados/rechazados** si se envían (400 `read_only_field`).
  - Configuración `configured=true`; si no, 409 `payment_configuration_incomplete`.
  - Sin pago `pending` previo; si existe, 409 `pending_payment_exists`.
  - Suscripción no cancelada; si no, 409 `subscription_canceled`.
  - Suspensión: 403 `subscription_suspended` (el usuario debe contactar administración; un pago no levanta la suspensión).
- **Efecto:** crea `SubscriptionPayment(status=pending, source=user_report, plan=active plan, expected_amount=plan.amount, amount=plan.amount)`, evento `payment_reported`, auditoría `payment_recorded` (actor usuario). No modifica cobertura.
- **Idempotencia:** `Idempotency-Key` obligatorio; operación `report_subscription_payment`.
- **Respuesta 201:** `PaymentResource`.
- **Errores:** 400 `validation_error`/`invalid_payment_method`/`read_only_field`; 403 `subscription_suspended`; 409 `pending_payment_exists`, `payment_configuration_incomplete`, `subscription_canceled`, `duplicate_payment_reference`; 429 `rate_limited`.

#### `GET /api/v1/subscriptions/me/payments/{id}/`

- **Permiso:** `IsAuthenticated`; solo el propietario.
- **Respuesta 200:** `PaymentResource`; 404 `payment_not_found` si no existe o es de otro usuario.

#### `GET /api/v1/subscriptions/me/events/`

- **Permiso:** `IsAuthenticated`.
- **Respuesta 200:** lista paginada de eventos seguros:

```json
{
  "id": "uuid",
  "event_type": "payment_approved",
  "message": "Tu pago fue aprobado. Cobertura hasta 2026-12-31.",
  "created_at": "2026-12-01T09:00:00-05:00"
}
```

No incluye `metadata` interna, actor admin, notas internas ni IDs de otros usuarios. El usuario ve solo sus eventos.

### 7.7 Administración — dashboard

#### `GET /api/v1/admin/dashboard/`

- **Permiso:** `IsAdminUser`.
- **Query opcional:** `date_from`, `date_to` (máx. 366 días) solo para métricas de pagos; los conteos de suscripción son “hoy”. Por defecto, mes actual en Bogotá.
- **Respuesta 200:** `AdminDashboardResource` con definiciones de §7.3.
- **Errores:** 400 `validation_error` (fechas inválidas o rango excesivo); 403 `admin_required`.
- **Regla:** los números se calculan con consultas agregadas reales; el frontend no suma ni inventa. Si una consulta falla, se devuelve 500 con `server_error`; no se muestran ceros silenciosos.

### 7.8 Administración — usuarios

#### `GET /api/v1/admin/users/`

- **Permiso:** `IsAdminUser`.
- **Query:** `search` (email/nombre), `is_active` (bool), `role` (`user|admin|superuser`), `subscription_status` (`pending|active|expired|suspended|canceled`), `expiring_in_days` (1–90), `has_pending_payment` (bool), `ordering` (`date_joined`, `email`, `full_name`, `subscription__coverage_end`), `page`, `page_size`.
- **Respuesta 200:** lista paginada de `AdminUserResource`.
- **Errores:** 400 `validation_error` (filtro no permitido); 403.
- **Privacidad:** no incluye movimientos ni agregados financieros personales.

#### `POST /api/v1/admin/users/`

- **Permiso:** `IsAdminUser` + `X-Reauth-Token`.
- **Entrada:**

```json
{
  "full_name": "Nombre Apellido",
  "email": "usuario@example.com",
  "credential_mode": "invitation",
  "note": "Cliente creado por teléfono"
}
```

`credential_mode` ∈ `invitation`, `temporary_password`.
- **Validaciones:** email único normalizado; `full_name` 2–150; `note` ≤500; rol inicial siempre `user`; no se puede crear staff/superuser por este endpoint (se usa role después, solo superusuario).
- **Efecto transaccional:** crea usuario con `invited_by=request.user`, `invited_at=now`, `terms_accepted_at=NULL`, `is_active=true`; crea `Subscription(pending)`; crea token de invitación (hash) o contraseña temporal; evento `subscription_created`; auditoría `user_created` y `password_reset_issued` si aplica.
- **Respuesta 201:**

```json
{
  "user": {"...": "AdminUserResource"},
  "subscription": {"id": "uuid", "status": "pending"},
  "credential": {
    "mode": "invitation",
    "token": "texto-plano-una-sola-vez",
    "expires_at": "2026-12-11T10:00:00-05:00"
  }
}
```

Para `temporary_password`, en lugar de `token` se devuelve `temporary_password` y `must_change_password=true`.
- **Idempotencia:** `Idempotency-Key` obligatorio; operación `admin_create_user`. En un reintento, se devuelve el usuario/suscripción y `credential=null` con `credential_delivered=false`; **nunca** se regenera ni se recupera el secreto. Si se perdió, el admin emite un reset nuevo.
- **Errores:** 400 `validation_error`; 409 `email_already_exists`; 403 `reauthentication_required`; 429.
- **Nota de constraint:** la nueva constraint `terms_accepted_at IS NOT NULL OR is_staff OR invited_at IS NOT NULL` permite este flujo. Sin ella, el endpoint falla en base de datos.

#### `GET /api/v1/admin/users/{id}/`

- **Permiso:** `IsAdminUser`.
- **Respuesta 200:** `AdminUserResource` + `subscription` detallada + `recent_payments` (últimos 5, sin notas internas) + `last_events` (últimos 5).
- **Errores:** 404 `user_not_found`; 403.
- **No incluye:** movimientos, presupuestos, metas, fondo, dashboard ni reportes del usuario.

#### `PATCH /api/v1/admin/users/{id}/`

- **Permiso:** `IsAdminUser` + `X-Reauth-Token`.
- **Entrada:** `full_name` (2–150). `email` queda **deshabilitado por defecto** (ver D7); si el propietario aprueba la decisión, se permite con `reason` y validación de unicidad, revocación de sesiones y auditoría reforzada.
- **Validación:** si el objetivo es staff/superuser, solo un superusuario puede editar la cuenta.
- **Respuesta 200:** `AdminUserResource`.
- **Errores:** 400 `validation_error`; 409 `email_already_exists`; 403 `reauthentication_required`; 404.
- **No permite:** `password`, `is_active`, `is_staff`, `is_superuser`, `terms_accepted_at`, `subscription.*`.

#### `POST /api/v1/admin/users/{id}/deactivate/`

- **Permiso:** `IsAdminUser` + `X-Reauth-Token`.
- **Entrada:** `reason` (5–500).
- **Validaciones:** no auto-desactivarse; no desactivar al último superusuario; no desactivar una cuenta ya anonimizada; si el objetivo es staff/superuser, el solicitante debe ser superusuario.
- **Efecto:** `is_active=false`, `deactivated_at=now`, revoca refresh y tokens de reset, auditoría `user_deactivated`. **No** cambia la suscripción; no borra datos ni anonimiza.
- **Respuesta 200:** `AdminUserResource`.
- **Idempotencia:** si ya está inactiva, 200 sin duplicar auditoría.
- **Errores:** 409 `cannot_modify_self`, `last_superuser`; 403; 404.

#### `POST /api/v1/admin/users/{id}/reactivate/`

- **Permiso:** `IsAdminUser` + `X-Reauth-Token`.
- **Entrada:** `reason` (5–500).
- **Efecto:** `is_active=true`, `deactivated_at=NULL`; no concede acceso financiero; el estado efectivo depende de la suscripción. Auditoría `user_reactivated`.
- **Validación:** si el objetivo es staff/superuser, el solicitante debe ser superusuario; no se reactiva una cuenta anonimizada (`user_anonymized`). La baja voluntaria es permanente y cancela la suscripción.
- **Respuesta 200:** `AdminUserResource`.
- **Idempotencia:** si ya está activa, 200.

#### `POST /api/v1/admin/users/{id}/reset-password/`

- **Permiso:** `IsAdminUser` + `X-Reauth-Token`.
- **Entrada:** `mode` (`reset_link`|`temporary_password`), `reason` (5–500).
- **Validaciones:** no resetear una cuenta anonimizada; no resetear la propia cuenta por este endpoint (`cannot_reset_self`; usar cambio de contraseña propio); si el objetivo es staff/superuser, el solicitante debe ser superusuario.
- **Efecto:**
  - `reset_link`: `set_unusable_password()`, `must_change_password=true`, invalida tokens de reset activos, crea token de un solo uso (TTL 24 h) y revoca refresh.
  - `temporary_password`: genera contraseña fuerte con `secrets`, `set_password`, `must_change_password=true`, invalida tokens y revoca refresh.
  - Auditoría `password_reset_issued`; nunca guarda el secreto.
- **Respuesta 200:**

```json
{
  "user_id": "uuid",
  "mode": "reset_link",
  "expires_at": "2026-12-11T10:00:00-05:00",
  "credential": {"token": "texto-plano-una-sola-vez"}
}
```

  Para temporal: `{"temporary_password": "…"}`.
- **Idempotencia:** `Idempotency-Key`; reintento devuelve `credential=null` y `credential_delivered=false`; no se puede recuperar. Si se perdió, emitir otro reset (invalida el anterior).
- **Errores:** 400 `validation_error`; 403 `reauthentication_required`/`cannot_reset_self`; 404; 409 `user_anonymized`.

#### `PATCH /api/v1/admin/users/{id}/role/`

- **Permiso:** `IsSuperUser` + `X-Reauth-Token`.
- **Entrada:** `role` ∈ `user`, `admin`, `superuser`; `reason` (5–500).
- **Validaciones:** no modificar el propio rol (`cannot_modify_self`); no degradar al último superusuario (`last_superuser`); no promover a superuser sin confirmación explícita (el rol lo es).
- **Efecto:** actualiza `is_staff`/`is_superuser`; revoca refresh tokens; auditoría `role_changed` con `before/after`; no toca la suscripción.
- **Respuesta 200:** `AdminUserResource`.
- **Errores:** 403 `superuser_required`/`reauthentication_required`; 409.

#### `GET /api/v1/admin/users/{id}/audit/`

- **Permiso:** `IsAdminUser`.
- **Query:** `action`, `date_from`, `date_to`, paginación.
- **Respuesta 200:** lista paginada de `AdminAuditResource` cuyo `target_type=user` y `target_id=id`, más eventos de suscripción del usuario (mezclados cronológicamente o en dos bloques; se propone `results` de auditoría y `subscription_events` separados).
- **Restricción:** la auditoría de cuentas staff/superuser solo la ve un superusuario.
- **Errores:** 404; 403.

#### `GET /api/v1/admin/users/{id}/subscription/`

- **Permiso:** `IsAdminUser`.
- **Respuesta 200:** `AdminSubscriptionResource`.
- **Atajo:** equivale a `/admin/subscriptions/{subscription_id}/`.

#### `GET /api/v1/admin/users/{id}/payments/`

- **Permiso:** `IsAdminUser`.
- **Respuesta 200:** pagos del usuario, paginados, con `AdminPaymentResource` **sin** datos financieros personales.
- **Uso:** historial de suscripción, no historial de movimientos.

### 7.9 Administración — suscripciones

#### `GET /api/v1/admin/subscriptions/`

- **Permiso:** `IsAdminUser`.
- **Query:** `search` (email/nombre), `status`, `expiring_in_days`, `suspended` (bool), `has_pending_payment` (bool), `ordering` (`coverage_end`, `created_at`, `user__email`), paginación.
- **Respuesta 200:** lista paginada de `AdminSubscriptionResource`.

#### `GET /api/v1/admin/subscriptions/{id}/`

- **Permiso:** `IsAdminUser`.
- **Respuesta 200:** `AdminSubscriptionResource` + últimos pagos, extensiones y eventos.
- **Errores:** 404 `subscription_not_found`.

#### `POST /api/v1/admin/subscriptions/{id}/suspend/`

- **Permiso:** `IsAdminUser` + `X-Reauth-Token`.
- **Entrada:** `reason` (5–1000, interno), `user_message` (5–500, visible).
- **Validaciones:** suscripción no cancelada; usuario objetivo no staff (`cannot_suspend_staff`); mensaje sin datos internos.
- **Efecto:** `status=suspended`, `suspended_at=now`, `suspended_by`, `suspension_reason`, `suspension_message`; no cambia cobertura ni `User.is_active`; revoca refresh tokens; evento y auditoría.
- **Idempotencia:** si ya está suspendida, actualiza mensaje/motivo y audita `suspension_message_updated`; 200.
- **Respuesta 200:** `AdminSubscriptionResource`.
- **Errores:** 409 `subscription_canceled`/`cannot_suspend_staff`; 403; 404.

#### `POST /api/v1/admin/subscriptions/{id}/reactivate/`

- **Permiso:** `IsAdminUser` + `X-Reauth-Token`.
- **Entrada:** `reason` (5–500).
- **Efecto:** limpia campos de suspensión, fija `reactivated_at`; estado resultante `active` si `coverage_end >= today`, `expired` si `coverage_end < today`, `pending` si no hay cobertura. No cambia `is_active`; no restaura sesiones.
- **Idempotencia:** si no está suspendida, 200 con estado actual.
- **Respuesta 200:** `AdminSubscriptionResource`.
- **Errores:** 409 `subscription_canceled`; 403; 404.

#### `POST /api/v1/admin/subscriptions/{id}/extend/`

- **Permiso:** `IsAdminUser` + `X-Reauth-Token`.
- **Entrada:** `days_delta` (entero, -365..365, ≠0), `reason` (5–500).
- **Validaciones:** no cancelada; `coverage_end` no nulo (`first_payment_required`); si `expired`, solo positivo; si `active/suspended`, el nuevo fin no puede quedar antes de hoy ni antes de `coverage_start` (`extension_would_end_coverage`).
- **Efecto:** crea `SubscriptionExtension` con `previous_start/end`, `new_start/end`, `previous/new_anchor`, evento `subscription_extended`, auditoría `subscription_extended`; actualiza `Subscription.coverage_start/end/billing_anchor_day/status`.
- **Idempotencia:** `Idempotency-Key`; operación `admin_extend_subscription`; reintento devuelve el mismo resultado sin duplicar extensión.
- **Respuesta 200:** `AdminSubscriptionResource` + `extension`.
- **Errores:** 400 `invalid_extension_range`; 409 `first_payment_required`, `extension_would_end_coverage`, `subscription_canceled`; 403; 404.

#### `GET /api/v1/admin/subscriptions/{id}/events/`

- **Permiso:** `IsAdminUser`.
- **Respuesta 200:** lista paginada; cada elemento:

```json
{
  "id": "uuid",
  "event_type": "payment_approved",
  "message": "Pago aprobado; cobertura hasta 2026-12-31.",
  "actor": {"id": "uuid", "email": "admin@example.com"},
  "actor_type": "admin",
  "payment_id": "uuid",
  "extension_id": null,
  "metadata": {"period_start": "2026-12-01", "period_end": "2026-12-31"},
  "created_at": "2026-12-01T09:00:00-05:00"
}
```

Solo administración; no se expone al usuario.

### 7.10 Administración — pagos

#### `GET /api/v1/admin/payments/`

- **Permiso:** `IsAdminUser`.
- **Query:** `status`, `method`, `source`, `search` (email/nombre/referencia), `date_from`, `date_to` (sobre `created_at`), `ordering` (`created_at`, `approved_at`, `amount`), paginación.
- **Respuesta 200:** lista paginada de `AdminPaymentResource`.
- **Regla:** por defecto `ordering=-created_at`; la cola de pendientes usa `status=pending&ordering=created_at`.

#### `GET /api/v1/admin/payments/{id}/`

- **Permiso:** `IsAdminUser`.
- **Respuesta 200:** `AdminPaymentResource` + `events` + `audit` del pago.
- **Errores:** 404 `payment_not_found`.

#### `POST /api/v1/admin/payments/`

- **Permiso:** `IsAdminUser` + `X-Reauth-Token`.
- **Entrada:**

```json
{
  "user_id": "uuid",
  "method": "cash",
  "amount": "10000.00",
  "reference": "",
  "note": "Pago recibido en efectivo",
  "reported_paid_at": "2026-12-09",
  "amount_override_reason": "",
  "review_note": "Verificado por el administrador"
}
```

- **Validaciones:** usuario existe, activo/no anonimizado, con suscripción no cancelada; no puede tener otro pago `pending`; `method` válido; `amount` opcional (default `expected_amount`); si difiere, `amount_override_reason` obligatorio (5–255); `reference` única si no vacía; `reported_paid_at` no futura.
- **Efecto:** crea pago `pending` con `source=admin_manual`, `plan` activo, `expected_amount` snapshot; evento `payment_reported`; auditoría `payment_recorded` con actor admin. **No** aprueba automáticamente.
- **Idempotencia:** `Idempotency-Key`; operación `admin_create_payment`.
- **Respuesta 201:** `AdminPaymentResource`.
- **Errores:** 400 `validation_error`/`amount_mismatch`; 409 `pending_payment_exists`/`duplicate_payment_reference`/`subscription_canceled`; 403; 404 `user_not_found`.

#### `POST /api/v1/admin/payments/{id}/approve/`

- **Permiso:** `IsAdminUser` + `X-Reauth-Token`.
- **Entrada:** `review_note` (≤500, opcional).
- **Efecto transaccional:**
  1. `SELECT ... FOR UPDATE` de la suscripción y luego del pago (orden fijo; la suscripción es el padre).
  2. Si ya `approved`: devolver 200 con estado actual, sin efectos (idempotente).
  3. Si no `pending`: 409 `payment_not_pending`.
  4. Si suscripción `canceled`: 409 `subscription_canceled`.
  5. Calcular periodo con §6.4 usando `approved_at=now`.
  6. Verificar no solapamiento con pagos aprobados.
  7. Actualizar pago (`approved`, `approved_at/by`, `period_*`, `anchor_day_after`, `review_note`).
  8. Actualizar suscripción (`coverage_*`, `billing_anchor_day`; `status=active` salvo `suspended`; si suspendida, sigue suspendida).
  9. Crear `SubscriptionEvent(payment_approved)` y, si aplica, `subscription_activated`/`subscription_renewed`.
  10. Crear `AdminAuditLog(payment_approved)` con antes/después.
- **Respuesta 200:** `AdminPaymentResource` + `subscription`.
- **Errores:** 409 `payment_not_pending`, `subscription_canceled`, `payment_period_overlap`; 403; 404.
- **Atomicidad:** todo o nada; si falla el evento/auditoría, no se commitea el pago.

#### `POST /api/v1/admin/payments/{id}/reject/`

- **Permiso:** `IsAdminUser` + `X-Reauth-Token`.
- **Entrada:** `reason` (5–500, visible), `review_note` (≤500, opcional).
- **Efecto:** si ya `rejected`, 200 idempotente; si no `pending`, 409; actualiza `rejected_at/by/rejection_reason`, evento `payment_rejected`, auditoría `payment_rejected`. No toca cobertura.
- **Respuesta 200:** `AdminPaymentResource`.
- **Errores:** 409 `payment_not_pending`; 403; 404.

#### `POST /api/v1/admin/payments/{id}/void/`

- **Permiso:** `IsAdminUser` + `X-Reauth-Token`.
- **Entrada:** `reason` (5–500, visible).
- **Validaciones:** pago `approved` (si ya `voided`, 200 idempotente); debe ser el pago aprobado más reciente de la suscripción; no debe existir una extensión creada después de ese pago (`payment_followed_by_extension`); no debe haber otro pago aprobado posterior.
- **Efecto transaccional:** marca `voided_at/by/void_reason`; recalcula la cobertura desde la fuente de cobertura anterior (pago o extensión) usando `previous_start/end` de la extensión cuando corresponda; actualiza suscripción; evento `payment_voided`; auditoría `payment_voided`. Si no queda cobertura, `coverage_* = NULL`, `billing_anchor_day = NULL` y `status=pending` (salvo suspendida, que sigue suspendida).
- **Respuesta 200:** `AdminPaymentResource` + `subscription`.
- **Errores:** 409 `payment_not_approved`, `payment_not_latest`, `payment_followed_by_extension`, `subscription_canceled`; 403; 404.
- **Nota:** no es un reembolso; el dinero se gestiona fuera del sistema. No se borra el pago.

#### Inicialización D-01 (sin endpoint HTTP)

La inicialización de las dos cuentas existentes **no** se expone como endpoint público ni administrativo, para que no pueda repetirse desde la UI ni por un token de admin comprometido. Se ejecuta con el comando de gestión de §11.3, con manifiesto cerrado, `--actor-email` de un superusuario y `--apply` explícito. El panel admin solo muestra el resultado (pagos, eventos y auditoría) una vez creado.

### 7.11 Administración — configuración y precio

#### `GET /api/v1/admin/subscriptions/config/`

- **Permiso:** `IsAdminUser`.
- **Respuesta 200:**

```json
{
  "configured": true,
  "nequi_number": "3001234567",
  "nequi_holder_name": "Titular",
  "cash_instructions": "…",
  "general_instructions": "…",
  "support_contact": "…",
  "active_plan": {"id": "uuid", "amount": "10000.00", "currency": "COP", "effective_from": "2026-12-01"},
  "updated_by": {"id": "uuid", "email": "admin@example.com"},
  "updated_at": "2026-12-01T09:00:00-05:00"
}
```

#### `PATCH /api/v1/admin/subscriptions/config/`

- **Permiso:** `IsAdminUser` + `X-Reauth-Token`.
- **Entrada parcial:** `nequi_number` (0–30; si no vacío, 7–30 y solo dígitos/espacios/`+`/`-`), `nequi_holder_name` (0–150), `cash_instructions` (0–2000), `general_instructions` (0–2000), `support_contact` (0–254, email o texto).
- **Efecto:** actualiza singleton; auditoría `instructions_changed` con `before/after`; no cambia precio ni suscripciones. Si los valores enviados son idénticos a los actuales, responde 200 sin crear una auditoría nueva (no-op idempotente).
- **Respuesta 200:** igual que GET.
- **Errores:** 400 `validation_error`; 403.
- **Nota:** si la configuración queda incompleta, `configured=false` y los usuarios no pueden reportar pagos; es un estado válido pero la UI admin muestra advertencia.

#### `GET /api/v1/admin/subscriptions/plans/`

- **Permiso:** `IsAdminUser`.
- **Respuesta 200:** historial de planes, más reciente primero, con `is_active`, `created_by`, `created_at`.

#### `POST /api/v1/admin/subscriptions/plans/`

- **Permiso:** `IsAdminUser` + `X-Reauth-Token`.
- **Entrada:** `amount` (string decimal, >0, ≤999999999999.99, dos decimales), `notes` (≤255), `effective_from` (opcional, default hoy; no futura).
- **Validaciones:** no puede ser igual al precio activo (`price_unchanged`); no puede haber otro plan activo; no se edita historial.
- **Efecto transaccional:** desactiva plan activo, crea nuevo activo, auditoría `price_changed` con motivo; no modifica pagos existentes.
- **Idempotencia:** `Idempotency-Key`; operación `admin_change_price`.
- **Respuesta 201:** plan creado + `previous_plan`.
- **Errores:** 400 `validation_error`/`invalid_amount`; 409 `price_unchanged`; 403.

### 7.12 Administración — auditoría global

#### `GET /api/v1/admin/audit/`

- **Permiso:** `IsSuperUser` (más restrictivo que el resto; evita que un admin vea deliberaciones de roles).
- **Query:** `actor` (id/email), `action`, `target_type`, `target_id`, `date_from`, `date_to`, `ordering=-created_at`, paginación.
- **Respuesta 200:** lista paginada de `AdminAuditResource`.
- **Errores:** 400; 403 `superuser_required`.
- **Inmutabilidad:** no hay POST/PATCH/DELETE.

### 7.13 Códigos de error nuevos

Se añaden a `apps/common/exceptions.py` y al contrato. Todos usan el sobre existente.

| Código | HTTP | Significado |
| --- | --- | --- |
| `subscription_pending` | 403 | Sin pago aprobado / sin cobertura. |
| `subscription_expired` | 403 | Cobertura vencida. |
| `subscription_suspended` | 403 | Suspensión administrativa vigente. |
| `subscription_canceled` | 403/409 | Suscripción cancelada; no admite la operación. |
| `password_change_required` | 403 | Contraseña temporal pendiente de cambio. |
| `terms_required` | 403 | Términos pendientes de aceptación. |
| `admin_required` | 403 | No es staff activo. |
| `superuser_required` | 403 | Requiere superusuario. |
| `reauthentication_required` | 403 | Falta/expiró `X-Reauth-Token`. |
| `invalid_or_expired_token` | 400 | Token de reset inválido, usado o vencido. |
| `terms_acceptance_required` | 400 | Falta aceptar términos. |
| `pending_payment_exists` | 409 | Ya hay un pago pendiente. |
| `duplicate_payment_reference` | 409 | Referencia ya usada. |
| `payment_configuration_incomplete` | 409 | Configuración Nequi/efectivo incompleta. |
| `payment_not_found` | 404 | Pago inexistente o ajeno. |
| `payment_not_pending` | 409 | Transición inválida. |
| `payment_not_approved` | 409 | Solo se anula un pago aprobado. |
| `payment_not_latest` | 409 | Solo se anula el pago aprobado más reciente. |
| `payment_followed_by_extension` | 409 | Hay extensión posterior; no se puede anular sin corregir. |
| `payment_period_overlap` | 409 | Periodo solapado. |
| `subscription_not_found` | 404 | Suscripción inexistente. |
| `first_payment_required` | 409 | Extensión sin pago aprobado previo. |
| `invalid_extension_range` | 400 | `days_delta` fuera de rango o cero. |
| `extension_would_end_coverage` | 409 | Ajuste negativo dejaría cobertura inválida. |
| `cannot_suspend_staff` | 409 | No se suspende a staff/superusuario. |
| `cannot_modify_self` | 409 | Operación destructiva sobre la propia cuenta/rol. |
| `cannot_reset_self` | 409 | Reset administrativo sobre la propia cuenta. |
| `last_superuser` | 409 | Dejaría el sistema sin superusuario. |
| `user_not_found` | 404 | Usuario inexistente. |
| `user_anonymized` | 409 | Cuenta anonimizada; no admite la operación. |
| `email_already_exists` | 409 | Correo ya registrado en endpoints admin (en registro se mantiene `duplicate_resource`). |
| `reauth_failed` | 400 | Contrase?a actual/reauth incorrecta (c?digo existente en `ReauthenticationFailed`). |
| `price_unchanged` | 409 | El precio nuevo es igual al activo. |
| `invalid_amount` | 400 | Importe inválido. |
| `amount_mismatch` | 400 | Importe distinto sin motivo de override. |
| `read_only_field` | 400 | Intento de enviar campo de solo lectura. |
| `idempotency_key_required` | 400 | Falta `Idempotency-Key` en una operación que lo exige. |
| `idempotency_conflict` | 409 | Misma clave con cuerpo distinto. |
| `concurrency_conflict` | 409 | Conflicto de bloqueo/serialización; el cliente puede reintentar. |
| `rate_limited` | 429 | Throttle excedido (código DRF se mantiene). |

### 7.14 Idempotencia por endpoint

| Operación | Header | `IdempotencyRecord.operation` | Respuesta con secreto |
| --- | --- | --- | --- |
| Reportar pago | Obligatorio | `report_subscription_payment` | No |
| Admin crea pago | Obligatorio | `admin_create_payment` | No |
| Admin extiende | Obligatorio | `admin_extend_subscription` | No |
| Admin crea usuario | Obligatorio | `admin_create_user` | Sí, redactada en replay |
| Admin reset | Obligatorio | `admin_reset_password` | Sí, redactada en replay |
| Admin cambia precio | Obligatorio | `admin_change_price` | No |
| Aprobar/rechazar/anular pago | No (transición idempotente) | — | No |
| Suspender/reactivar | No (transición idempotente) | — | No |
| Desactivar/reactivar cuenta | No (transición idempotente) | — | No |
| Cambiar rol | No (validación de estado) | — | No |

**Regla de secretos:** para `admin_create_user` y `admin_reset_password`, el cuerpo almacenado en idempotencia se redacta (`credential`/`temporary_password` eliminados y reemplazados por `null`); el reintento devuelve 200 con `credential=null` y `credential_delivered=false`. No se puede recuperar un secreto; se emite uno nuevo si es necesario. Esto evita que la tabla de idempotencia se convierta en un almacén de contraseñas/tokens.

### 7.15 Códigos HTTP y semántica

| Código | Uso |
| --- | --- |
| 200 | Lectura, actualización, transición idempotente. |
| 201 | Creación de usuario, pago, plan, recurso. |
| 202 | Solicitud de reset (respuesta genérica). |
| 204 | Logout, cambio de contraseña, baja, CSRF. |
| 400 | Validación, token inválido, importe inválido. |
| 401 | No autenticado, credenciales inválidas, token revocado. |
| 403 | Sin permiso, suscripción inactiva, suspensión, reauth, CSRF. |
| 404 | Recurso inexistente o no propiedad. |
| 409 | Conflicto de estado/unicidad/concurrencia. |
| 429 | Throttle. |
| 500 | Error interno; nunca con detalles de SQL/secretos. |

<a id="8-permisos-y-seguridad"></a>
## 8. Permisos y seguridad

### 8.1 Principios

1. **Denegar por defecto:** todo endpoint nuevo nace privado; solo se marca público de forma explícita.
2. **El backend es la única autoridad:** el frontend puede ocultar rutas, pero nunca concede acceso.
3. **Mínimo privilegio:** un administrador de suscripciones no necesita ver movimientos personales; un superusuario no necesita saltarse la suscripción para usar finanzas.
4. **Estado actual, no claims:** la autorización consulta la base de datos en cada petición; no confía en `is_staff`, `subscription_status` ni fechas incluidas en el JWT.
5. **Separación de dominios:** los pagos de suscripción no son movimientos financieros personales y no comparten tablas ni agregados.
6. **Todo lo sensible se audita:** operaciones administrativas, pagos, extensiones, roles, resets y configuración.
7. **Los secretos no se almacenan en claro ni se devuelven dos veces:** contraseñas, tokens de reset y credenciales temporales.

### 8.2 Autorización financiera: `HasActiveSubscription`

#### Implementación propuesta

```python
# apps/subscriptions/permissions.py
from rest_framework.permissions import BasePermission

from .access import evaluate_access, raise_access_denied


class HasActiveSubscription(BasePermission):
    message = "Se requiere una suscripción activa."

    def has_permission(self, request, view):
        user = request.user
        if not user or not user.is_authenticated:
            return False
        state = evaluate_access(user)          # consulta User + Subscription
        if state.state != "active":
            raise_access_denied(state)          # excepción DRF con código propio
        return True
```

`evaluate_access(user)`:

1. Rechaza `is_active=False` o `anonymized_at` no nulo (SimpleJWT ya lo hace, pero se repite como defensa).
2. Rechaza `must_change_password=True` con `password_change_required`.
3. Rechaza `terms_accepted_at IS NULL` con `terms_required`.
4. Obtiene `user.subscription` con `select_related("user")`; si no existe, `pending`.
5. Rechaza `status=canceled` con `subscription_canceled`.
6. Rechaza `suspended_at` no nulo con `subscription_suspended` (aunque `status` esté desactualizado).
7. Rechaza `coverage_end IS NULL` con `subscription_pending`.
8. Rechaza `today > coverage_end` con `subscription_expired`.
9. Devuelve `active`.

**Por qué no un claim:** un access token de 15 minutos con `subscription=active` seguiría funcionando tras una suspensión. Consultar la base de datos permite bloqueo inmediato. El coste es una consulta indexada por request; se puede optimizar con `select_related` y una sola query, pero **no** se cachea el estado en memoria del proceso.

#### Tratamiento de staff

- `IsAdminUser` solo se usa en `/api/v1/admin/...`; no sustituye a `HasActiveSubscription`.
- Un staff que use `/movements/` necesita su propia suscripción activa. Esto evita una puerta trasera y protege datos personales.
- Un staff no puede suspender a otro staff (`cannot_suspend_staff`) para no bloquear la operación.
- El panel admin no expone movimientos, presupuestos, metas, fondo ni reportes del usuario; solo datos de cuenta y suscripción.

**Definición de los permisos admin del proyecto:**

```text
IsAdminUser  = autenticado + is_active + anonymized_at IS NULL
               + is_staff + must_change_password = false
IsSuperUser  = IsAdminUser + is_superuser
```

No se usa directamente `rest_framework.permissions.IsAdminUser`, porque no comprueba `anonymized_at` ni el cambio de contraseña forzado. Si el admin tiene contraseña temporal, los endpoints admin devuelven 403 `password_change_required`; debe cambiarla primero. `IsSuperUser` se aplica a roles y auditoría global.

#### Objetos y propiedad

- Todos los querysets financieros siguen usando `OwnedQuerysetMixin`/filtros por `request.user`.
- Los endpoints admin usan `get_object_or_404` sobre el queryset global y validan el rol; nunca aceptan `user_id` del cliente para decidir el propietario de un recurso personal.
- Un UUID de otro usuario devuelve 404, no 403.
- No se acepta `user` en el body de endpoints de usuario; se ignora/rechaza con `read_only_field`.

#### Prueba de regresión de permisos

Se añadirá una prueba que recorra `URLPattern` y verifique que toda vista bajo:

- `categories/`, `movements/`, `budgets/`, `savings-goals/`, `savings-fund/`, `dashboard/`, `reports/`

tiene `HasActiveSubscription` y **no** `AllowAny` ni solo `IsAuthenticated`. Falla el test si se añade una ruta financiera sin protección.

### 8.3 Invalidación de sesiones y tokens

| Evento | Refresh tokens | Access tokens existentes | Efecto en acceso |
| --- | --- | --- | --- |
| Cambio de contraseña propio | Se revocan todos | Se invalidan por `CHECK_REVOKE_TOKEN` (claim de hash de contraseña) | El usuario debe iniciar sesión de nuevo. |
| Reset administrativo con token | Se revocan todos | Se invalidan si se cambia el hash; con `set_unusable_password` no hay login | El usuario debe consumir el token. |
| Contraseña temporal | Se revocan todos | Se invalidan por cambio de hash | Debe cambiar contraseña; `must_change_password` bloquea finanzas/admin. |
| Suspensión | Se revocan todos | Siguen siendo válidos criptográficamente, pero `HasActiveSubscription` devuelve 403 | Bloqueo inmediato en cada request. |
| Reactivación | No se emiten sesiones nuevas | Los access antiguos siguen bloqueados por la comprobación de estado; el usuario inicia sesión | Acceso según cobertura. |
| Desactivación de cuenta | Se revocan todos | SimpleJWT rechaza `is_active=False` | Sin login. |
| Anonimización | Se revocan todos | SimpleJWT rechaza; suscripción cancelada | Sin login. |
| Cambio de rol | Se revocan todos | Los permisos se leen de BD; el rol antiguo no persiste en el token | El usuario debe iniciar sesión si aún puede. |
| Logout | Se revoca el refresh presentado | El access sigue válido hasta 15 min, pero el cliente lo descarta | Riesgo residual aceptado; se puede acortar `ACCESS_TOKEN_LIFETIME`. |

**Verificado en la fuente instalada de SimpleJWT 5.5.1:** `JWTAuthentication.get_user` compara el claim de revocación con `md5(user.password)` cuando `CHECK_REVOKE_TOKEN=True`; `Token.for_user` añade ese claim. Por eso un cambio de contraseña invalida los access tokens existentes. También rechaza `is_active=False`.

**No se usa `User.is_active` para suspender** porque impediría el login y el requisito exige que el suspendido vea el mensaje. La suspensión vive en `Subscription.suspended_at`.

### 8.4 Seguridad de la administración

#### Reautenticación

- Las operaciones destructivas o financieras requieren `X-Reauth-Token`:
  - crear/editar/desactivar/reactivar usuario;
  - reset de contraseña;
  - cambiar rol;
  - suspender/reactivar/extender suscripción;
  - crear/aprobar/rechazar/anular pago;
  - cambiar precio;
  - cambiar configuración de pago.
- El token se obtiene en `POST /auth/reauth/` con contraseña, dura 10 minutos, está firmado con `SECRET_KEY` y salt dedicado, e incluye una huella del hash de contraseña. Cambiar la contraseña lo invalida.
- No se guarda en BD ni en cookies; el frontend lo mantiene en memoria.
- Si falta/expira: 403 `reauthentication_required`; el frontend muestra un modal y reintenta una vez.
- El token no concede permisos por sí mismo: el usuario debe seguir siendo `is_staff` activo.

#### Jerarquía de administración

- Un `admin` (staff no superusuario) solo puede gestionar cuentas con rol `user`.
- Cualquier operación de mutación sobre una cuenta `staff` o `superuser` (editar, desactivar/reactivar, resetear contraseña, cambiar rol) requiere `IsSuperUser`; si no, 403 `superuser_required`.
- Un admin normal puede **ver** el listado/detalle de staff si se considera necesario para soporte, pero no modificarlo.
- Un superusuario no puede modificarse a sí mismo el rol ni desactivarse; no puede dejar el sistema sin superusuario.
- Suspender la suscripción de un staff está prohibido para todos (`cannot_suspend_staff`).
- El permiso administrativo no concede acceso a finanzas personales. Un staff/superusuario que use movimientos, presupuestos, metas, fondo, dashboard o reportes pasa por `HasActiveSubscription` y necesita una suscripción activa; el panel `/api/v1/admin/` es independiente y no se bloquea por la suscripción del administrador.

#### Controles de escalada

| Riesgo | Control |
| --- | --- |
| Mass assignment (`is_staff`, `is_superuser`, `is_active`, `password`) | Serializers con campos explícitos; endpoints separados para rol/estado; rechazo de campos desconocidos. |
| Auto-promoción | Solo `IsSuperUser` puede cambiar roles; nadie puede cambiar su propio rol. |
| Quedarse sin superusuario | Guardia `last_superuser` en degradación/desactivación. |
| Auto-bloqueo | No auto-desactivarse; no auto-suspenderse; no resetear la propia cuenta por admin. |
| Robo de token de reset | Hash en BD, TTL, un solo uso, invalidación al cambiar contraseña/emitir otro; no se devuelve en logs. |
| Replay de idempotencia con secreto | Respuesta de secreto redactada; reintento no recupera el secreto. |
| IDOR | Querysets filtrados; 404; no se acepta `user_id` en endpoints de usuario. |
| Fuerza bruta | Throttles específicos; bloqueo temporal; contraseñas fuertes. |
| Enumeración de correos | Respuestas genéricas en login/reset; mismo timing razonable. |
| CSRF | Refresh/logout exigen CSRF; access en header; no cookies para admin. |
| XSS | Access/reauth en memoria; CSP; evitar `dangerouslySetInnerHTML`; escapar mensajes de suspensión. |
| Clickjacking | `X-Frame-Options: DENY` o CSP `frame-ancestors`. |
| Host header | `ALLOWED_HOSTS` explícito; no construir enlaces con `Host` no validado. |
| Open redirect | Enlaces de reset construidos con `FRONTEND_URL` configurado, no con parámetros del request. |

#### Django admin

- Django admin sigue en `/admin/` y **no** pasa por la API auditada. Un superusuario podría editar usuarios, pagos o suscripciones sin `AdminAuditLog`.
- **Recomendación:** en producción, deshabilitar la ruta de Django admin o permitirla solo a superusuarios con controles adicionales (VPN/IP allowlist, contraseña fuerte, 2FA si se añade dependencia). La API `/api/v1/admin/` es la vía oficial.
- Si se mantiene, se deben registrar `AdminAuditLog` en `save_model`/`delete_model` o aceptar explícitamente el riesgo. Este documento recomienda **no** usarlo para operaciones de suscripción.
- El cambio de `config/urls.py` para condicionar `admin.site.urls` es parte del plan (§12).

### 8.5 Contraseñas y resets

#### Almacenamiento

- Se usa el hasher de Django configurado (por defecto PBKDF2-SHA256). No se almacena ni se devuelve texto plano.
- `UserResourceSerializer` excluye `password`; no existe endpoint que lo lea.
- La contraseña temporal se genera con `secrets.choice` sobre un alfabeto seguro, longitud ≥16, y se muestra **una sola vez**.
- El token de reset se genera con `secrets.token_urlsafe(32)` y se guarda como `HMAC-SHA256(SECRET_KEY, token)` en hexadecimal. Sin la `SECRET_KEY`, un volcado de BD no permite verificar tokens offline.
- La comparación se hace por búsqueda del hash (índice único), no por comparación de strings en memoria.

#### Ciclo de vida del token

1. Se emite solo para usuario activo, no anonimizado.
2. Invalida cualquier token activo anterior del mismo usuario.
3. TTL 24 h (`PASSWORD_RESET_TOKEN_TTL_HOURS`, configurable; mínimo 1, máximo 72).
4. Un solo uso: se marca `used_at` en la misma transacción que cambia la contraseña, con `SELECT ... FOR UPDATE`.
5. Se invalida al cambiar contraseña, al emitir otro, al desactivar/anonimizar y al completar el reset.
6. El enlace usa el frontend configurado: `https://frontend/reset-password#token=...`. El fragmento no se envía al servidor ni aparece en `Referer`; el frontend lo lee y lo envía por POST.
7. No se registra el token plano en logs, auditoría, idempotencia ni Sentry.

#### Reset administrativo

- `reset_link`: deja la contraseña inutilizable (`set_unusable_password`) hasta que el usuario consuma el token. Esto evita que la contraseña antigua siga funcionando tras un reset.
- `temporary_password`: reemplaza la contraseña, fuerza cambio y devuelve la temporal una sola vez.
- Ambos revocan refresh tokens y tokens de reset previos.
- El administrador nunca puede ver la contraseña actual ni el hash.
- No se permite resetear la propia cuenta por el endpoint admin; se usa el cambio de contraseña normal o el flujo público.

#### Solicitud pública

- Respuesta 202 genérica siempre.
- Sin proveedor de correo, no se emite token utilizable; se indica al usuario que contacte a administración. El admin emite el reset desde el panel y entrega el enlace por el canal que corresponda.
- Si se configura correo, se envía el enlace; el token sigue siendo de un solo uso y con TTL.
- Throttle por IP y por hash de email; no se bloquea la respuesta por email inexistente.

### 8.6 CSRF, CORS y cookies

| Control | Estado actual / diseño |
| --- | --- |
| Access token | En memoria del frontend; header `Authorization`; no `localStorage`. |
| Refresh token | Cookie `HttpOnly`, `Secure` en producción, `SameSite=Lax`, `Path=/api/v1/auth/`. |
| CSRF | `POST /auth/refresh/` y `/auth/logout/` exigen `X-CSRFToken`; login/registro no. Endpoints con Bearer no usan cookie, pero las operaciones admin siguen requiriendo reauth. |
| CORS | `CORS_ALLOWED_ORIGINS` exactos; `CORS_ALLOW_CREDENTIALS=True`; nunca `*` con credenciales. |
| Producción same-origin | `vercel.json` reescribe `/api/*` a Render; el navegador ve mismo origen, lo que simplifica cookies y CSRF. Aun así se validan `CSRF_TRUSTED_ORIGINS` y `ALLOWED_HOSTS`. |
| Cookies en producción | No verificadas desde el repositorio; dependen de Render/Vercel y del navegador. Se debe probar el flujo completo tras el despliegue. |
| Reauth token | Solo memoria; nunca cookie. |
| CSRF en Django admin | Django admin conserva su propio CSRF; no se mezcla con la API. |

**Riesgo:** si el frontend se sirve en un dominio distinto y no usa el rewrite, `SameSite=Lax` puede impedir el envío de la cookie de refresh en peticiones cross-site. El diseño asume same-origin vía Vercel; si se cambia, revisar `SameSite=None; Secure` y CORS.

### 8.7 Rate limiting

| Endpoint | Throttle propuesto | Ámbito |
| --- | --- | --- |
| `POST /auth/login/` | Existente: IP + cuenta | IP y hash de email |
| `POST /auth/register/` | Existente | IP |
| `POST /auth/password-reset/request/` | 5/hora por IP + 3/hora por email | Evita spam/enumeración |
| `POST /auth/password-reset/confirm/` | 10/hora por IP + 5/hora por token | Evita fuerza bruta |
| `POST /auth/reauth/` | 10/min por usuario + 20/min por IP | Evita fuerza bruta de contraseña admin |
| `POST /subscriptions/me/payments/` | 5/día por usuario | Evita spam de reportes |
| Admin mutaciones | 60/min por usuario | Suficiente para operación |
| `GET` admin | 300/min por usuario | Listados |

**Limitación actual:** no hay `CACHES` configurado; DRF usa `LocMemCache`, que no se comparte entre workers/procesos. Con varios workers de gunicorn, los límites son por proceso y menos efectivos. Se recomienda configurar Redis (nueva dependencia y servicio) o aceptar el riesgo documentado. No se instala nada en este diseño.

### 8.8 Validación de importes y métodos

- `amount` se parsea con `Decimal`, `max_digits=14`, `decimal_places=2`; se rechazan `NaN`, `Infinity`, negativos, cero, más de dos decimales y notación científica.
- El usuario **no** envía importe: el servidor copia `plan.amount` a `expected_amount` y `amount`.
- El admin puede enviar `amount`, pero si difiere debe justificar (`amount_override_reason`) y queda auditado.
- `method` es un enum cerrado (`nequi`, `cash`); no se aceptan mayúsculas, espacios ni valores nuevos sin migración.
- `currency` es COP y se valida; no se acepta otra moneda.
- `reference` se normaliza (trim) y se compara de forma exacta; la unicidad es por `(method, reference)` entre pendientes/aprobados. Vacía no bloquea.
- `reported_paid_at` no decide la cobertura; se valida como fecha razonable y no futura.
- No se aceptan campos calculados (`period_start`, `period_end`, `status`, `plan`, `user`) del cliente.
- Los pagos no se convierten a `float` en ningún punto (serializer, servicio, agregados).

### 8.9 Idempotencia y concurrencia

#### Idempotencia

- `Idempotency-Key` debe ser UUID v4; si falta en una operación que lo exige: 400 `idempotency_key_required`.
- El fingerprint incluye método, path, operación y body canónico; el mismo key con distinto body devuelve 409 `idempotency_conflict`.
- La constraint única `(user, idempotency_key)` arbitra carreras; el segundo request espera/lee la respuesta guardada.
- La respuesta se guarda en la misma transacción; si la transacción falla, no se guarda.
- Para respuestas con secretos, se guarda una versión redactada con `credential=null`; el replay no recupera el secreto.
- Las transiciones (aprobar, rechazar, anular, suspender, reactivar) son idempotentes por estado, sin necesidad de key.

#### Concurrencia

- **Aprobar pago:** `select_for_update` sobre `Subscription` y luego `SubscriptionPayment` en ese orden; recalcular siempre desde la fila bloqueada, nunca desde datos leídos antes.
- **Extender:** bloquear `Subscription`; crear extensión con `previous_*`/`new_*`; dos extensiones concurrentes se serializan.
- **Anular:** bloquear suscripción y luego pago; verificar que sigue siendo el último aprobado y que no hay extensión posterior.
- **Suspender/reactivar:** bloquear suscripción; idempotente por estado.
- **Bootstrap D-01:** una transacción para ambas cuentas; bloquear las dos `Subscription` en orden de UUID; crear pagos con `bootstrap_key` único; si otra ejecución gana la carrera, la perdedora revierte y lee los pagos existentes sin duplicar. No se bloquea ni modifica `User`.
- **Cambiar precio:** bloquear el plan activo (o usar constraint parcial único) y crear el nuevo; dos cambios concurrentes no pueden dejar dos activos.
- **Crear usuario/pago:** constraint única y transacción; un duplicado devuelve 409, no 500.
- **Deadlocks:** orden fijo de bloqueo; reintento único a nivel de servicio solo para errores de serialización/deadlock, con backoff; si persiste, 409 `concurrency_conflict` (nuevo código) y el cliente reintenta.
- **Aislamiento:** `READ COMMITTED` de PostgreSQL es suficiente con bloqueos explícitos; no se usa `SERIALIZABLE` global.

### 8.10 Auditoría y privacidad

#### Qué se audita

- Creación/edición/desactivación/reactivación de usuarios.
- Cambios de rol.
- Emisión/completado de resets (sin token).
- Suspensión, reactivación, extensión, cancelación.
- Creación, aprobación, rechazo y anulación de pagos.
- Inicialización D-01 de las dos cuentas existentes: una entrada `bootstrap_payment_registered` por cuenta, con motivo, `activation_date`, método y `bootstrap_key`.
- Cambio de precio y configuración.
- Intentos fallidos de reautenticación admin (opcional, sin contraseña).

#### Qué no se guarda

- Contraseñas, hashes, tokens planos, `token_hash`, access/refresh, `X-Reauth-Token`, cabeceras `Authorization`, cookies.
- Cuerpos completos de request/response.
- Datos financieros personales del usuario (movimientos, montos de presupuestos, metas, fondo) en el panel admin.
- Direcciones IP más allá de lo necesario; se guarda `inet` para seguridad y se define retención.

#### Privacidad

- El admin ve email, nombre, estado de cuenta, suscripción, pagos de suscripción y auditoría; no ve finanzas personales.
- Los usuarios solo ven sus propios pagos/eventos; no ven notas internas (`suspension_reason`, `review_note`, `amount_override_reason`).
- Los mensajes de error no revelan si un correo existe ni datos de otro usuario.
- La auditoría es inmutable desde la API; la retención se define con el propietario (recomendado: 2 años para pagos/auditoría, tokens vencidos 30 días).
- Los logs de aplicación se configuran para no incluir bodies de auth/admin; `request_id` permite correlación.

### 8.11 Aislamiento de pagos de suscripción

Invariantes que se probarán:

1. `SubscriptionPayment` no tiene FK a `Movement`, `Category`, `Budget`, `SavingsGoal` ni `SavingsFund`.
2. Aprobar un pago no crea/actualiza `Movement`.
3. El dashboard y los reportes no consultan `SubscriptionPayment`.
4. Los pagos de suscripción no afectan el saldo del fondo, presupuestos ni la regla 50/30/20.
5. El admin de suscripciones no puede consultar movimientos personales a través de su rol.
6. La eliminación/anonimización de un usuario no borra pagos de suscripción; los conserva para auditoría.

### 8.12 Riesgos de seguridad residuales

| Riesgo | Nivel | Mitigación / decisión |
| --- | --- | --- |
| Access token válido tras suspensión | Bajo | Bloqueo por BD en cada request; no se espera expiración. |
| Access token válido tras logout | Bajo | 15 min; el cliente lo descarta; se puede acortar. |
| XSS roba access en memoria | Medio | CSP, dependencias auditadas, no `localStorage`, escape de mensajes. |
| Admin comprometido | Alto | Reauth, roles, auditoría, límites, revisión de accesos, 2FA si se añade. |
| Django admin sin auditoría | Alto | Deshabilitar en producción o restringir; no usarlo para suscripciones. |
| LocMemCache en throttles | Medio | Redis o documentar; no escalar workers sin revisar. |
| Sin correo real | Medio | Entrega manual del reset; no bloquea el MVP. |
| Enumeración por timing | Bajo | Respuestas genéricas; hash de email; no consultas condicionales visibles. |
| Fuerza bruta distribuida | Medio | Throttle por IP/cuenta; WAF de Render/Vercel si está disponible. |
| Empleado admin curioso | Alto | Separación de datos, auditoría, mínimo privilegio, revisión. |
| Backup con tokens | Medio | Tokens hasheados; TTL; no se restauran tokens activos tras un backup. |
| Idempotencia con secretos | Medio | Redacción y no recuperación. |
| Correo cambiado por admin | Alto | Deshabilitado por defecto; decisión pendiente; si se habilita, solo superusuario + reauth + auditoría. |

<a id="9-diseño-de-frontend"></a>
## 9. Diseño de frontend

### 9.1 Principios

1. **El estado viene del backend:** `access_state` se usa para UX; nunca para autorizar. Si el backend devuelve 403, la UI se corrige aunque su estado local dijera “activo”.
2. **No hay cifras inventadas:** todo dato del panel admin viene de `/admin/dashboard/`; si falla, se muestra error, no ceros falsos.
3. **No se pierden datos:** una suscripción vencida/suspendida oculta la UI financiera, pero no borra datos del servidor ni ejecuta operaciones destructivas. Los formularios en curso se conservan en memoria y se avisa antes de bloquear.
4. **Secretos una sola vez:** tokens de invitación/reset y contraseñas temporales se muestran en un modal con botón de copiar y advertencia; no se guardan en `localStorage`, estado persistente ni logs.
5. **Accesibilidad:** foco atrapado en modales, etiquetas, mensajes `aria-live`, contraste, navegación por teclado.
6. **Sin dependencias nuevas:** se reutilizan React, React Router y los estilos existentes.

### 9.2 Mapa de rutas

| Ruta | Guardia | Pantalla |
| --- | --- | --- |
| `/login` | Público; si hay sesión redirige según estado | Login |
| `/registro` | Público; si hay sesión redirige según estado | Registro |
| `/recuperar-password` | Público | Solicitud de reset |
| `/restablecer-password` | Público; lee `#token=` | Nueva contraseña / invitación |
| `/verificando` | Sesión | Splash de restauración |
| `/suscripcion` | Sesión | Estado de suscripción, instrucciones y reporte de pago |
| `/suscripcion/pagos` | Sesión | Historial de pagos y eventos |
| `/cambiar-password` | Sesión + `must_change_password` | Cambio forzado |
| `/aceptar-terminos` | Sesión + términos pendientes | Aceptación de términos |
| `/cuenta` o `/ajustes` | Sesión | Perfil, seguridad, suscripción, baja |
| `/dashboard` | Sesión + suscripción activa | Dashboard existente |
| `/movimientos` | Sesión + suscripción activa | Movimientos existente |
| `/presupuestos` | Sesión + suscripción activa | Presupuestos existente |
| `/ahorro` | Sesión + suscripción activa | Ahorro existente |
| `/reportes` | Sesión + suscripción activa | Reportes existente |
| `/administracion` | Sesión + admin + reauth para acciones | Dashboard admin |
| `/administracion/usuarios` | Admin | Lista/búsqueda |
| `/administracion/usuarios/nuevo` | Admin + reauth | Crear usuario |
| `/administracion/usuarios/:id` | Admin | Detalle de usuario |
| `/administracion/suscripciones` | Admin | Lista de suscripciones |
| `/administracion/pagos` | Admin | Cola e historial de pagos |
| `/administracion/configuracion` | Admin + reauth | Nequi/efectivo/precio |
| `/administracion/auditoria` | Superusuario | Auditoría global |
| `*` | — | 404 |

**Conflicto de rutas:** Django admin usa `/admin/` en el backend. El panel React vive en `/administracion` para evitar colisiones y para que el rewrite de Vercel no lo confunda con el backend. Si se prefiere `/admin`, debe servirse desde el frontend y el backend cambiar su ruta de Django admin; no se recomienda.

### 9.3 Guardias de ruta

```jsx
// Pseudocódigo
<Route element={<RequireAuth />}>
  <Route path="/cambiar-password" element={<ForcePasswordChange />} />
  <Route path="/aceptar-terminos" element={<AcceptTerms />} />
  <Route element={<RequirePasswordChanged />}>
    <Route path="/suscripcion" element={<SubscriptionStatus />} />
    <Route path="/cuenta" element={<Settings />} />
    <Route element={<RequireActiveSubscription />}>
      <Route path="/dashboard" element={<Dashboard />} />
      {/* rutas financieras */}
    </Route>
    <Route element={<RequireAdmin />}>
      <Route path="/administracion" element={<AdminLayout />}>
        {/* rutas admin */}
      </Route>
    </Route>
  </Route>
</Route>
```

- `RequireAuth`: sin sesión → `/login?from=...`; durante restauración → splash.
- `RequirePasswordChanged`: si `must_change_password` → `/cambiar-password`. No exige términos: los términos son requisito del acceso financiero, no del panel admin.
- `RequireActiveSubscription`: si `access_state == terms_required` → `/aceptar-terminos`; si `pending/expired/suspended/canceled` → renderiza `SubscriptionStatusPage` (no redirige en bucle) y conserva `from` para volver tras activar; si `active` → children.
- `RequireAdmin`: si `!is_admin` → 403/404; el backend vuelve a validar. No exige suscripción ni términos propios; sí respeta `must_change_password` por la guardia anterior.
- `PublicOnlyRoute`: si hay sesión:
  - `password_change_required` → `/cambiar-password`;
  - `is_admin` → `/administracion` (aunque su suscripción personal esté pendiente o sus términos estén nulos);
  - `terms_required` → `/aceptar-terminos`;
  - `pending/expired/suspended/canceled` → `/suscripcion`;
  - `active` → `/dashboard`.
- `SubscriptionStatusPage` no debe redirigir a `/dashboard` hasta que el backend confirme `active` (por ejemplo, tras aprobación, el usuario pulsa “Actualizar estado” o la app refresca `/users/me/`).

### 9.4 Flujos de usuario

#### Registro

1. Formulario actual + checkbox de términos.
2. Al 201, el frontend guarda access en memoria y navega a `/suscripcion`, **no** a `/dashboard`.
3. La pantalla muestra: precio, qué incluye, métodos, instrucciones (si están configuradas), estado “Pendiente de aprobación” y CTA “Reportar pago”.
4. Si la configuración está incompleta: mensaje “Estamos configurando los métodos de pago; contacta a administración” y sin CTA.

#### Pendiente

- Tarjeta de estado con `pending`, explicación de que el acceso financiero se habilita tras la aprobación.
- Instrucciones Nequi/efectivo, monto exacto, referencia opcional, nota.
- Botón “Reportar pago” → modal; si ya hay un pago pendiente, se muestra “En revisión” y no se permite otro.
- Historial de pagos/eventos.
- Enlaces permitidos: cuenta, cambiar contraseña, cerrar sesión.
- No se muestran enlaces financieros en el sidebar; si el usuario escribe `/dashboard`, se renderiza el estado, no el dashboard.

#### Pago reportado

- Modal con método, referencia opcional, nota, fecha; confirmación explícita.
- Usa `Idempotency-Key`; deshabilita el botón mientras envía.
- Éxito: “Pago reportado. Un administrador lo revisará.” Estado pendiente; se refresca `/subscriptions/me/`.
- Error 409 `pending_payment_exists`: muestra el pago existente.
- Error de red: conserva el formulario y ofrece reintentar con la misma clave (el helper de API lo hace).

#### Activo

- La app funciona como hoy.
- `Sidebar` muestra un badge de suscripción (“Activa hasta 31 dic”) y un enlace a `/cuenta`.
- Banner si `days_remaining <= 7`: “Tu suscripción vence el …; puedes renovar ahora y los días se suman”.
- Renovación temprana: explica que el nuevo periodo empieza al día siguiente del fin actual.
- Historial de pagos en `/cuenta`.

#### Vencido

- `SubscriptionStatusPage` con estado `expired`, fecha de fin, CTA “Renovar”.
- Explica que el nuevo periodo empieza en la fecha de aprobación (no retroactivo).
- Mantiene acceso a cuenta, pagos, eventos y logout.
- No borra ni oculta datos de forma permanente; al reactivar, la app vuelve a cargar los datos existentes.

#### Suspendido

- Pantalla específica, visualmente distinta (color de advertencia), con `suspension_message` del backend.
- Explica que la suspensión es administrativa y que un pago no la levanta automáticamente.
- CTA “Contactar soporte” con `support_contact`; sin CTA de reportar pago.
- Permite cambiar contraseña y ver cuenta; no permite finanzas.
- No muestra `suspension_reason` interno.

#### Cancelado

- Pantalla de cuenta cerrada/cancelada; sin CTA de reactivación.
- Explica que debe contactar a administración; el login puede seguir existiendo si la cuenta no fue desactivada, pero no hay acceso financiero.
- En la práctica, la baja voluntaria desactiva la cuenta; esta pantalla cubre datos legados o cancelaciones administrativas.

#### Cambio de contraseña forzado

- Pantalla bloqueante tras login con contraseña temporal.
- Campos: contraseña actual/temporal, nueva, confirmación; validadores visibles.
- Al 204: el backend revoca refresh; el frontend limpia sesión y redirige a `/login` con mensaje “Contraseña actualizada”.
- No se puede navegar a finanzas/admin hasta completar.

#### Términos pendientes

- Pantalla para usuarios invitados creados por admin que no aceptaron términos.
- Checkbox y enlace a términos; al aceptar, refresca `/users/me/` y continúa a `/suscripcion` o `/dashboard` según estado.

#### Cuenta/Ajustes

Secciones:

1. **Perfil:** nombre; email de solo lectura.
2. **Seguridad:** cambiar contraseña; cerrar sesiones (logout); baja con confirmación y contraseña.
3. **Suscripción:** estado, cobertura, precio, instrucciones, historial de pagos, eventos, CTA renovar/reportar.
4. **Privacidad:** explicación de datos y baja.

No se muestra el motivo interno de suspensión ni notas de revisión.

### 9.5 Flujos de administración

#### Acceso

- Login normal; si `is_staff=false`, no aparece el enlace de administración.
- Al entrar a `/administracion`, el layout muestra el estado de configuración y alertas.
- Cada acción sensible abre un modal de reautenticación si no hay `reauthToken` vigente; el token se guarda solo en memoria y expira a los 10 minutos.
- Si el backend devuelve 403 `reauthentication_required`, se descarta el token, se pide contraseña y se reintenta **una vez** la misma acción (con la misma idempotency key si aplica).

#### Dashboard

- Tarjetas: usuarios, activos, pendientes, vencidos, suspendidos, pagos pendientes, ingresos del mes, ingresos totales, próximos a vencer.
- Cada tarjeta muestra tooltip con la definición exacta de §7.3 y la fecha de generación.
- Listas: últimos pagos pendientes, suscripciones por vencer, eventos recientes.
- Si una sección falla, se muestra error con `request_id` y botón “Reintentar”; las demás secciones pueden cargar por separado si se implementan llamadas independientes. Si se usa un solo endpoint, un fallo muestra el error completo.
- No hay gráficos inventados ni comparaciones con periodos anteriores que el backend no calcule.

#### Usuarios

- **Lista:** búsqueda con debounce (300 ms), filtros de estado de cuenta, rol, estado de suscripción, próximos a vencer, pago pendiente; paginación; columnas email, nombre, rol, cuenta, suscripción, cobertura, último pago; orden.
- **Crear:** formulario nombre/email/modo de credencial/nota; advertencia de que el secreto se muestra una vez; al 201, modal con token o contraseña temporal, botón copiar, checkbox “He guardado la credencial”; no se puede cerrar sin confirmar. No se envía por correo salvo que se configure proveedor.
- **Detalle:** cabecera con badges (cuenta activa/inactiva, rol, suscripción); datos de cuenta; tarjeta de suscripción con cobertura, días restantes, estado, suspensión; acciones:
  - Editar nombre (email deshabilitado por defecto).
  - Reset de contraseña (elige enlace/temporal; motivo; modal de secreto).
  - Desactivar/reactivar cuenta (motivo; reauth).
  - Cambiar rol (solo superusuario; motivo; reauth).
  - Suspender/reactivar/extender suscripción (motivo; reauth).
  - Pestañas: pagos de suscripción, eventos, auditoría.
- **Confirmaciones:** toda acción destructiva/sensible pide motivo y muestra el efecto exacto (“No cambia la cobertura”, “No cambia el acceso”, “El usuario deberá cambiar la contraseña”).
- **Errores:** 409 refresca el recurso y muestra el estado actual; nunca fuerza la acción.

#### Suscripciones

- Lista con filtros por estado, vencimiento, suspendidas, pago pendiente.
- Detalle con pagos, extensiones y eventos.
- Acciones: suspender (motivo interno + mensaje visible), reactivar, extender (días positivos/negativos, motivo).
- Extensión: previsualiza `coverage_end` resultante calculado en cliente solo como ayuda; el valor autoritativo es el del backend. Si el backend devuelve otro, se muestra el del backend.
- Suspensión: advertencia “El usuario seguirá pudiendo iniciar sesión y verá este mensaje; no se cambiará `is_active`”.

#### Pagos

- **Cola:** por defecto `status=pending`, orden antiguo primero; contador; filtros por método/fecha/usuario.
- **Detalle:** usuario, plan, `expected_amount`, `amount`, diferencia, referencia, nota, fechas, eventos, auditoría; no muestra movimientos personales.
- **Crear manual:** seleccionar usuario (buscador), método, importe (opcional), referencia, nota, fecha; si el importe difiere, campo obligatorio de motivo; crea `pending` y luego se aprueba.
- **Aprobar:** confirmación con resumen del periodo que se acreditará (calculado por backend en la respuesta; el frontend puede mostrar una previsualización). Nota de revisión opcional. Tras 200, actualiza pago y suscripción; muestra “Cobertura hasta …”.
- **Rechazar:** motivo visible obligatorio (5–500) + nota interna opcional; confirmación.
- **Anular:** solo visible para pagos aprobados y recientes; motivo visible; explicación de que no es reembolso y que recalcula cobertura; confirmación fuerte.
- **Idempotencia:** el botón se deshabilita durante la petición; si hay timeout, reintenta con la misma clave (solo crear/extender; transiciones son idempotentes por estado).

#### Inicialización D-01 en el frontend

- No existe botón, formulario ni ruta para ejecutar el bootstrap de las cuentas existentes; es una operación de consola (§11.3).
- El panel admin solo muestra el resultado: dos pagos aprobados con `review_note="Inicialización D-01"`, sus eventos, su auditoría y las dos suscripciones activas. `bootstrap_key` no se muestra.
- No se ofrece un selector de “cuenta existente” ni un flujo de migración masiva. La fecha de activación no se edita desde la UI.
- Las dos cuentas ven su cobertura como cualquier suscripción activa; si una no se inicializó, ve el estado `pending` normal y no un bypass.

#### Configuración

- **Pago:** Nequi número/titular, instrucciones de efectivo, instrucciones generales, contacto de soporte. Indicador `configured`; si está incompleto, banner “Los usuarios no pueden reportar pagos”.
- **Precio:** precio actual, fecha, historial; formulario de cambio con importe, motivo, reauth; advertencia “Aplica solo a pagos nuevos; los pendientes conservan su precio”. No se permite editar el historial.
- **Peligro:** cambiar el precio no altera suscripciones ni pagos existentes.

#### Auditoría

- Solo superusuario.
- Filtros por actor, acción, objetivo, fecha; tabla con diff `before/after` redactado; paginación.
- No hay botones de edición/borrado.
- El detalle muestra `request_id` para correlación con logs.
- Los datos sensibles nunca aparecen; si un campo no está permitido, se muestra “—”.

### 9.6 Estado global y cliente API

#### `AuthContext` (modificado)

Añade:

```js
{
  usuario,            // UserResource
  accessState,        // AccessResource
  subscription,       // resumen
  isAdmin,            // user.is_admin del backend
  mustChangePassword,
  login, logout, refreshSession, refreshAccessState
}
```

- `refreshSession`: refresh cookie + `/users/me/`; si falla, limpia sesión.
- `refreshAccessState`: GET `/users/me/` (o `/subscriptions/me/`) y actualiza; se llama al enfocar la ventana, cada 5 minutos y tras acciones de pago.
- `login`: guarda token en memoria y `accessState`; redirige según estado.
- `logout`: llama API, limpia token y todos los contextos financieros.

#### `SubscriptionContext` (nuevo, opcional pero recomendado)

- Carga `/subscriptions/me/` una vez y expone `subscription`, `refresh`, `reportPayment`.
- Se invalida tras reportar pago, tras volver de login y tras una aprobación detectada por refresco.
- Evita duplicar llamadas entre paywall, settings y banner.

#### `api.js` (modificado)

- `ApiError` con `status`, `code`, `message`, `details`, `requestId`.
- `request()`:
  - añade `Authorization` si hay access;
  - en 401, refresca una vez (single-flight) y reintenta;
  - **no** reintenta 403 de suscripción;
  - en 403 `subscription_*`, invoca `onAccessDenied(code)` para actualizar contexto y navegar al estado;
  - en 409, propaga el código para que la UI refresque;
  - añade `X-CSRFToken` solo en refresh/logout;
  - añade `Idempotency-Key` en creaciones;
  - añade `X-Reauth-Token` en admin sensible.
- `adminRequest()` separado para no mezclar tokens.
- `reportPayment()` usa `postIdempotente`.
- No guarda tokens ni datos financieros en `localStorage`/`sessionStorage`.
- Errores de red: mensaje “No pudimos conectar; tu información no se ha enviado” y opción de reintentar; no duplicar.

#### Contextos financieros existentes

- `MovimientosContext`, `PresupuestosContext`, `AhorroContext`: no cambiar su lógica de datos.
- Al pasar a `access_state != active`, se desmontan las rutas y se limpian sus estados en memoria (no se llaman endpoints de borrado).
- Al reactivarse, se vuelven a montar y cargar desde el servidor; los datos siguen intactos.
- Si hay un formulario abierto y llega un 403, se muestra un modal bloqueante; el borrador se conserva en memoria hasta que el usuario cierre sesión o cancele. No se envía automáticamente.

### 9.7 Manejo de errores en UI

| Código | UI |
| --- | --- |
| `subscription_pending` | Pantalla pendiente + CTA reportar pago. |
| `subscription_expired` | Pantalla vencida + CTA renovar. |
| `subscription_suspended` | Pantalla suspensión + mensaje + soporte; sin pago. |
| `subscription_canceled` | Pantalla cancelada + soporte. |
| `password_change_required` | Redirigir a cambio forzado. |
| `terms_required` | Redirigir a aceptar términos. |
| `reauthentication_required` | Modal de contraseña; reintentar una vez. |
| `pending_payment_exists` | Mostrar pago pendiente; no crear otro. |
| `payment_configuration_incomplete` | “Configuración en curso”; ocultar CTA. |
| `duplicate_payment_reference` | “Esa referencia ya fue registrada”; pedir otra o dejar vacía. |
| `payment_not_pending` | Refrescar pago; mostrar estado actual. |
| `last_superuser` / `cannot_modify_self` | Explicar y bloquear. |
| `invalid_or_expired_token` | “El enlace venció o ya fue usado”; pedir uno nuevo. |
| 429 | “Demasiados intentos; espera unos minutos.” |
| 500 | “Error interno”; mostrar `request_id`; reintentar. |

### 9.8 Estados vacíos, carga y error

- **Carga:** skeletons en listas/tarjetas; nunca datos de ejemplo.
- **Vacío:** “Aún no hay pagos”, “No hay usuarios que coincidan”, “Sin datos para el periodo”.
- **Error:** tarjeta con mensaje, `request_id`, botón reintentar; no se muestran cifras parciales como si fueran totales.
- **Sin configuración:** banner admin y usuario; no se inventan números Nequi.
- **Sin conexión:** aviso global; se conserva el formulario; no se reintenta automáticamente una mutación sin idempotencia.

### 9.9 Seguridad en el frontend

- No usar `dangerouslySetInnerHTML` con mensajes de suspensión/notas; React escapa por defecto.
- No guardar tokens, contraseñas temporales ni enlaces de reset en almacenamiento persistente.
- Copiar al portapapeles solo tras acción del usuario; limpiar el secreto del estado al cerrar el modal.
- No incluir secretos en URLs de la SPA salvo el token de reset en el fragmento (`#token=`), que no se envía al servidor.
- `Referrer-Policy: no-referrer` en la página de reset.
- Ocultar el panel admin a no staff, pero asumir que la seguridad real está en el backend.
- No mostrar datos financieros personales en el panel admin.
- Confirmaciones explícitas para acciones destructivas; no usar `window.confirm` para operaciones críticas (se usa modal con motivo).
- Evitar `console.log` de respuestas admin; el cliente de API no registra cuerpos.

### 9.10 Criterios de aceptación de UX

1. Un usuario recién registrado nunca ve el dashboard antes de la aprobación.
2. Un usuario vencido/suspendido puede iniciar sesión y ve su estado; no ve datos financieros ni puede recargarlos.
3. Un usuario suspendido no puede reportar pagos desde la UI; el backend también lo bloquea.
4. Un admin sin reauth ve el modal y puede completar la acción tras autenticarse.
5. Un secreto de invitación/reset se muestra una vez y no reaparece al recargar.
6. El panel admin no muestra movimientos, presupuestos, metas, fondo ni reportes personales.
7. Las cifras del dashboard coinciden con las definiciones y con la API; no hay valores hardcodeados.
8. Al reactivar una suscripción, los datos financieros existentes reaparecen sin pérdida.
9. Los errores 409 refrescan el estado y no duplican pagos/extensiones.
10. La navegación por teclado y los mensajes de error son accesibles.
11. No existe botón ni ruta de bootstrap D-01 en el frontend; el panel admin solo muestra el resultado auditado y no expone `bootstrap_key`.

<a id="10-plan-de-pruebas"></a>
## 10. Plan de pruebas

### 10.1 Estrategia y entorno

| Nivel | Herramienta | Objetivo |
| --- | --- | --- |
| Unitario | Django `TestCase` | Funciones puras de periodos, estados, validadores, servicios. |
| Integración API | DRF `APITestCase` | Contrato, permisos, códigos, cookies, idempotencia, auditoría. |
| Base de datos | PostgreSQL 15 real (test DB) | Constraints, índices parciales, `select_for_update`, concurrencia. |
| Concurrencia | `TransactionTestCase` + hilos/conexiones | Aprobaciones/extensiones/creaciones simultáneas. |
| Migraciones | Base vacía + copia de producción anonimizada | Orden, backfill, bootstrap D-01, constraints, rollback lógico. |
| Frontend | Manual guiado + lint/build | Flujos, estados, accesibilidad, no cifras falsas. |
| Seguridad | Casos negativos + revisión | IDOR, mass assignment, CSRF, tokens, throttles, secretos. |

**No se ejecutó nada en este análisis.** Los comandos de §10.6 son el plan para la fase de implementación. No se usa SQLite para la suite crítica porque no reproduce constraints parciales, `inet`, `jsonb` ni el comportamiento de bloqueo de PostgreSQL.

### 10.2 Matriz de pruebas por área

#### A. Modelos y constraints

| ID | Escenario | Resultado esperado |
| --- | --- | --- |
| M-01 | Crear `Subscription` duplicada para un usuario | `IntegrityError`/validación; una sola por usuario. |
| M-02 | `coverage_end < coverage_start` | Rechazo por constraint. |
| M-03 | `billing_anchor_day=0` o `32` | Rechazo. |
| M-04 | Estado `suspended` sin `suspended_at`/mensaje/by | Rechazo. |
| M-05 | Estado no suspendido con campos de suspensión | Rechazo. |
| M-06 | Estado `canceled` sin `canceled_at` | Rechazo. |
| M-07 | Dos planes activos | Rechazo por índice único parcial. |
| M-08 | Plan con moneda distinta de COP o importe ≤0 | Rechazo. |
| M-09 | Dos pagos `pending` del mismo usuario | Rechazo por índice único parcial. |
| M-10 | Pago aprobado sin periodo/ancla | Rechazo por constraint. |
| M-11 | Pago pendiente con periodo | Rechazo por constraint. |
| M-12 | Pago rechazado sin motivo | Rechazo. |
| M-13 | Pago anulado sin motivo o sin aprobación previa | Rechazo. |
| M-14 | Referencia Nequi duplicada global o efectivo duplicada del mismo usuario en pendiente/aprobado | Rechazo; en rechazado/anulado se permite; efectivo de otro usuario con la misma referencia se permite. |
| M-15 | Extensión con `days_delta=0` o fuera de -365..365 | Rechazo. |
| M-16 | Extensión con `new_start > new_end` | Rechazo. |
| M-17 | Token de reset duplicado o hash de longitud ≠64 | Rechazo. |
| M-18 | Dos tokens activos para un usuario | Rechazo por índice único parcial. |
| M-19 | Usuario normal con `terms_accepted_at=NULL` e `invited_at=NULL` | Rechazo por constraint. |
| M-20 | Usuario normal invitado con `terms_accepted_at=NULL` e `invited_at` no nulo | Permitido. |
| M-21 | `SubscriptionPayment.user != subscription.user` | El servicio lo impide; prueba de integridad. |
| M-22 | `AdminAuditLog`/`SubscriptionEvent` sin endpoint de edición/borrado | 405/404; append-only. |

#### B. Registro y onboarding

| ID | Escenario | Resultado esperado |
| --- | --- | --- |
| R-01 | Registro válido | 201; usuario + categorías + suscripción `pending` en una transacción. |
| R-02 | Fallo al crear categorías/suscripción | Rollback total: no queda usuario. |
| R-03 | Email duplicado (mayúsculas/espacios) | 409 `duplicate_resource` (código actual de registro); no se crea nada. |
| R-04 | Términos no aceptados | 400; no se crea usuario. |
| R-05 | Contraseña débil | 400 con validadores. |
| R-06 | Respuesta de registro | No incluye `password`; incluye `access_state=pending`. |
| R-07 | Login de usuario pendiente | 200; `access_state=pending`; no acceso financiero. |
| R-08 | Login de usuario suspendido | 200; `access_state=suspended`; no acceso financiero. |
| R-09 | Login de cuenta inactiva/anonimizada | 401 `invalid_credentials` genérico; no emite tokens. |
| R-10 | Refresh de usuario suspendido | 401 `invalid_token` porque la suspensión revoca refresh; el login nuevo devuelve 200 con `access_state=suspended`. |

#### C. Acceso financiero (`HasActiveSubscription`)

| ID | Estado | Endpoint | Resultado |
| --- | --- | --- | --- |
| P-01 | Sin token | `/movements/` | 401 `authentication_required`. |
| P-02 | Pendiente | `/movements/` | 403 `subscription_pending`. |
| P-03 | Vencido | `/dashboard/summary/` | 403 `subscription_expired`. |
| P-04 | Suspendido | `/savings-fund/` | 403 `subscription_suspended`. |
| P-05 | Cancelado | `/reports/overview/` | 403 `subscription_canceled`. |
| P-06 | `must_change_password=true` | `/budgets/` | 403 `password_change_required`. |
| P-07 | Términos nulos | `/categories/` | 403 `terms_required`. |
| P-08 | Activo, último día de cobertura | `/movements/` | 200. |
| P-09 | Activo, día siguiente al fin | `/movements/` | 403 `subscription_expired` (sin job). |
| P-10 | Staff sin suscripción | `/movements/` | 403; no hay bypass. |
| P-11 | Staff con suscripción activa | `/movements/` | 200. |
| P-12 | Usuario A intenta `GET /movements/{id_B}/` | 404, no 403. |
| P-13 | Usuario A intenta `PATCH/DELETE` recurso B | 404; no se modifica. |
| P-14 | Suspensión con access token aún válido | Cualquier endpoint financiero | 403 inmediato; no espera 15 min. |
| P-15 | Desactivación con access token | Cualquier endpoint | 401 (SimpleJWT rechaza). |
| P-16 | Cambio de contraseña con access token | Cualquier endpoint | 401 (claim de revocación). |
| P-17 | Token manipulado/alg cambiado | Cualquier endpoint | 401. |
| P-18 | Recorrido de URLconf financiero | — | Todas las vistas tienen `HasActiveSubscription`; ninguna `AllowAny`. |
| P-19 | Endpoint financiero nuevo sin permission | Test de arquitectura | Falla deliberadamente. |
| P-20 | Admin endpoint sin staff | `/admin/dashboard/` | 403 `admin_required`. |
| P-21 | Admin endpoint con staff inactivo | `/admin/dashboard/` | 401/403. |
| P-22 | Auditoría global con staff no superuser | `/admin/audit/` | 403 `superuser_required`. |

#### D. Pagos — reporte del usuario

| ID | Escenario | Resultado esperado |
| --- | --- | --- |
| U-01 | Reporte Nequi válido | 201; pago `pending`, plan/importe snapshot, evento, auditoría; cobertura intacta. |
| U-02 | Reporte efectivo válido | 201; método `cash`. |
| U-03 | Método tarjeta/transferencia | 400 `invalid_payment_method`. |
| U-04 | Usuario intenta enviar `amount`/`status`/`plan` | 400 `read_only_field`; no se confía en el cliente. |
| U-05 | Segundo pago pendiente | 409 `pending_payment_exists`. |
| U-06 | Pago tras rechazo | Permitido (ya no hay pendiente). |
| U-07 | Configuración incompleta | 409 `payment_configuration_incomplete`. |
| U-08 | Suspendido intenta reportar | 403 `subscription_suspended`. |
| U-09 | Cancelado intenta reportar | 409 `subscription_canceled`. |
| U-10 | Referencia duplicada | 409 `duplicate_payment_reference`. |
| U-11 | Referencia vacía repetida | Permitido. |
| U-12 | Fecha reportada futura | 400. |
| U-13 | Fecha reportada muy antigua (>90 días) | 400. |
| U-14 | `Idempotency-Key` ausente | 400 `idempotency_key_required`. |
| U-15 | Reintento con misma key y mismo body | 201/200 con el mismo pago; no duplica. |
| U-16 | Misma key con body distinto | 409 `idempotency_conflict`. |
| U-17 | Pago reportado no aparece en dashboard/reportes personales | Invariante de separación. |
| U-18 | Pago reportado no crea `Movement` | Invariante. |
| U-19 | Usuario A no ve pago de B | 404. |

#### E. Aprobación, rechazo y anulación

| ID | Escenario | Resultado esperado |
| --- | --- | --- |
| A-01 | Aprobar pago pendiente (primer pago) | 200; `coverage_start=approved_date`, `coverage_end` un mes después; estado `active`; eventos/auditoría. |
| A-02 | Aprobar pago ya aprobado | 200 idempotente; no duplica cobertura/eventos. |
| A-03 | Aprobar pago rechazado/anulado | 409 `payment_not_pending`. |
| A-04 | Aprobar sobre suscripción cancelada | 409 `subscription_canceled`. |
| A-05 | Aprobar sobre suspendida | 200; cobertura actualizada; estado sigue `suspended`. |
| A-06 | Aprobar sin reauth | 403 `reauthentication_required`. |
| A-07 | Aprobar sin ser staff | 403 `admin_required`. |
| A-08 | Aprobar pago de otro admin | Permitido si es staff, con auditoría. |
| A-09 | Rechazar pendiente con motivo | 200; estado `rejected`; cobertura intacta; motivo visible. |
| A-10 | Rechazar sin motivo | 400. |
| A-11 | Rechazar ya rechazado | 200 idempotente. |
| A-12 | Rechazar aprobado | 409. |
| A-13 | Anular aprobado más reciente | 200; cobertura recalculada; pago conservado como `voided`. |
| A-14 | Anular pago no más reciente | 409 `payment_not_latest`. |
| A-15 | Anular con extensión posterior | 409 `payment_followed_by_extension`. |
| A-16 | Anular ya anulado | 200 idempotente. |
| A-17 | Anular pendiente/rechazado | 409 `payment_not_approved`. |
| A-18 | Anular el único pago | Cobertura nula; estado `pending` (salvo suspendida); pagos/eventos conservados. |
| A-19 | Aprobar con periodo solapado | 409 `payment_period_overlap`; no se commitea. |
| A-20 | Falla la creación de evento/auditoría | Rollback completo; pago sigue pendiente. |
| A-21 | Importe distinto reportado por admin sin motivo | 400 `amount_mismatch`. |
| A-22 | Importe distinto con motivo | 201; `amount_override_reason` guardado; auditoría. |
| A-23 | Pago manual creado por admin | 201 `pending`; no aprueba automáticamente. |
| A-24 | Pago manual duplicado (misma referencia) | 409. |
| A-25 | Aprobación concurrente del mismo pago | Una sola cobertura; segunda respuesta idempotente 200. |

#### F. Periodos y fechas 29/30/31

| ID | Fecha de aprobación / contexto | Cobertura esperada |
| --- | --- | --- |
| F-01 | Primer pago 2026-01-15 | 2026-01-15 → 2026-02-14 |
| F-02 | Temprano 2026-01-20 con fin 2026-02-14 | 2026-02-15 → 2026-03-14 |
| F-03 | Tardío 2026-03-20 con fin 2026-02-14 | 2026-03-20 → 2026-04-19 |
| F-04 | Pago el mismo día del fin 2026-02-14 | 2026-02-15 → 2026-03-14 |
| F-05 | 2026-01-31 (no bisiesto) | 2026-01-31 → 2026-02-27 |
| F-06 | 2028-01-31 (bisiesto) | 2028-01-31 → 2028-02-28 |
| F-07 | 2026-01-30 | 2026-01-30 → 2026-02-27 |
| F-08 | 2026-01-29 (no bisiesto) | 2026-01-29 → 2026-02-27 |
| F-09 | 2028-02-29 (bisiesto) | 2028-02-29 → 2028-03-28 |
| F-10 | 2026-03-31 | 2026-03-31 → 2026-04-29 |
| F-11 | 2026-04-30 | 2026-04-30 → 2026-05-29 |
| F-12 | Renovación temprana tras 2026-01-31 | 2026-02-28 → 2026-03-30 (ancla 31 conservada) |
| F-13 | Siguiente renovación tras F-12 | 2026-03-31 → 2026-04-29 |
| F-14 | Varios pagos tempranos seguidos | Periodos contiguos, sin solape ni hueco. |
| F-15 | Pago tardío reinicia ancla | Fin 2026-02-14; aprobado 2026-03-20 → ancla 20, fin 2026-04-19. |
| F-16 | `reported_paid_at` anterior pero aprobación tardía | Manda la fecha de aprobación. |
| F-17 | Aprobación 2026-12-31 | 2026-12-31 → 2027-01-30. |
| F-18 | Aprobación 23:59 America/Bogota | Se usa la fecha de Bogotá, no UTC. |
| F-19 | Aprobación 00:01 America/Bogota | Fecha local correcta. |
| F-20 | Cambio de mes/año bisiesto | Sin errores de `dateutil`/`relativedelta`; algoritmo determinista. |
| F-21 | `coverage_end` inclusivo | El acceso se bloquea el día siguiente, no el último día. |
| F-22 | `days_remaining` | `(coverage_end - today).days + 1`; 0 si vencida. |

#### G. Extensiones

| ID | Escenario | Resultado esperado |
| --- | --- | --- |
| X-01 | Extender activa +10 | `new_end = old_end + 10`; `coverage_start` intacto; ancla nuevo fin; evento/auditoría. |
| X-02 | Extender activa -5 con fin válido | Acorta; no queda antes de hoy/inicio. |
| X-03 | Extender activa -N dejando fin antes de hoy | 409 `extension_would_end_coverage`. |
| X-04 | Extender vencida +10 | `coverage_start=today`, `new_end=today+9`; vuelve `active`; no recupera días pasados. |
| X-05 | Extender vencida con negativo | 400/409; solo positivo. |
| X-06 | Extender suspendida | Cobertura cambia; estado sigue `suspended`. |
| X-07 | Extender sin pago aprobado | 409 `first_payment_required`. |
| X-08 | Extender cancelada | 409 `subscription_canceled`. |
| X-09 | `days_delta=0` | 400 `invalid_extension_range`. |
| X-10 | Extensión con motivo vacío | 400. |
| X-11 | Dos extensiones concurrentes | Se serializan; suma correcta; dos filas. |
| X-12 | Reintento con misma idempotency key | No duplica extensión. |
| X-13 | Corrección con signo contrario | Dos filas; cobertura vuelve; auditoría conserva ambas. |
| X-14 | Extensión seguida de anulación de pago | 409 `payment_followed_by_extension` si corresponde. |

#### H. Suspensión y reactivación

| ID | Escenario | Resultado esperado |
| --- | --- | --- |
| S-01 | Suspender con motivo/mensaje | `status=suspended`, `suspended_at/by`, cobertura intacta, `is_active` intacto. |
| S-02 | Suspender sin mensaje/motivo | 400. |
| S-03 | Suspender ya suspendida | 200; actualiza mensaje si cambia; audita; no duplica. |
| S-04 | Suspender staff | 409 `cannot_suspend_staff`. |
| S-05 | Suspender cancelada | 409 `subscription_canceled`. |
| S-06 | Suspender sin reauth | 403. |
| S-07 | Login de suspendido | 200; ve mensaje; no finanzas. |
| S-08 | Access token previo a suspensión | 403 en cada endpoint financiero. |
| S-09 | Reactivar con cobertura vigente | `active`; campos limpiados; no restaura sesiones. |
| S-10 | Reactivar con cobertura vencida | `expired`. |
| S-11 | Reactivar sin cobertura | `pending`. |
| S-12 | Reactivar no suspendida | 200 idempotente; estado actual. |
| S-13 | Reactivar cuenta inactiva | La suscripción se reactiva, pero login sigue bloqueado; respuesta incluye `account_active=false`. |
| S-14 | Suspensión + vencimiento | Estado sigue `suspended`; al reactivar `expired`. |
| S-15 | Suspensión + pago aprobado | Cobertura se extiende; estado sigue `suspended`. |
| S-16 | Desactivar cuenta con suscripción activa | Suscripción no cambia; login bloqueado. |
| S-17 | Anonimizar cuenta | Suscripción `canceled`; pagos/eventos conservados. |

#### I. Expiración automática

| ID | Escenario | Resultado esperado |
| --- | --- | --- |
| E-01 | Job con suscripción que venció ayer | `status=expired`; un evento `subscription_expired`. |
| E-02 | Job ejecutado dos veces | No duplica eventos. |
| E-03 | Suscripción activa hoy | No cambia. |
| E-04 | Suspendida vencida | Sigue `suspended`; no se marca `expired`. |
| E-05 | Zona horaria | El job usa `business_today()`; no UTC. |
| E-06 | Permission antes del job | Ya bloquea por fecha; el job solo sincroniza estado. |
| E-07 | Reconciliación | Corrige `status`/cobertura desde pagos+extensiones; reporta diferencias. |

#### J. Precio y configuración

| ID | Escenario | Resultado esperado |
| --- | --- | --- |
| C-01 | Plan inicial 10.000 COP | Precio correcto, activo, COP. |
| C-02 | Cambiar precio a 12.000 | Nuevo plan activo; anterior inactivo; auditoría; pagos existentes intactos. |
| C-03 | Cambiar al mismo precio | 409 `price_unchanged`. |
| C-04 | Precio 0/negativo/más de 2 decimales | 400 `invalid_amount`. |
| C-05 | Dos cambios concurrentes | Un solo plan activo; ambos auditados o uno 409. |
| C-06 | Pago pendiente antes del cambio | Se aprueba con `expected_amount` antiguo. |
| C-07 | Pago nuevo tras cambio | Usa precio nuevo. |
| C-08 | Configuración completa | `configured=true`; usuario puede reportar. |
| C-09 | Configuración incompleta | `configured=false`; reporte 409; UI sin CTA. |
| C-10 | Número Nequi con letras | 400. |
| C-11 | Instrucciones >2000 | 400. |
| C-12 | Cambio de configuración | Auditoría `instructions_changed`; no cambia precio. |
| C-13 | Admin no puede editar plan histórico | 405/404. |

#### K. Administración de usuarios y contraseñas

| ID | Escenario | Resultado esperado |
| --- | --- | --- |
| AD-01 | Crear usuario invitación | 201; `invited_by`, `terms=null`, suscripción `pending`, token hash; token plano una vez. |
| AD-02 | Crear usuario temporal | 201; contraseña generada, `must_change_password=true`, no legible después. |
| AD-03 | Reintento idempotente de creación | 200; usuario no duplicado; `credential=null`. |
| AD-04 | Email duplicado | 409. |
| AD-05 | Crear sin reauth | 403. |
| AD-06 | Editar nombre | 200; auditoría. |
| AD-07 | Editar email (si se habilita) | Solo superusuario/reauth; unicidad; revoca sesiones; auditoría. |
| AD-08 | Desactivar usuario | `is_active=false`; refresh/reset revocados; suscripción intacta. |
| AD-09 | Auto-desactivarse | 409 `cannot_modify_self`. |
| AD-10 | Desactivar último superusuario | 409 `last_superuser`. |
| AD-11 | Reactivar usuario | `is_active=true`; no concede finanzas. |
| AD-12 | Reset con enlace | Contraseña inutilizable; token una vez; `must_change_password=true`. |
| AD-13 | Reset con temporal | Contraseña fuerte una vez; forzado cambio. |
| AD-14 | Reset invalida token anterior | El token anterior da 400. |
| AD-15 | Reset revoca refresh | El refresh anterior da 401. |
| AD-16 | Reset de cuenta anonimizada | 409 `user_anonymized`. |
| AD-17 | Auto-reset admin | 409 `cannot_reset_self`. |
| AD-18 | Cambiar rol a admin | Solo superusuario; `is_staff=true`; refresca sesiones. |
| AD-19 | Degradar último superusuario | 409. |
| AD-20 | Auto-cambio de rol | 409. |
| AD-21 | Admin normal intenta cambiar rol | 403 `superuser_required`. |
| AD-22 | Historial de auditoría del usuario | Paginado, sin secretos, con actor/acción. |
| AD-23 | Admin consulta detalle de usuario | Sin movimientos/finanzas personales. |
| AD-24 | Usuario normal consulta `/admin/users/` | 403. |
| AD-25 | Contraseña nunca en respuesta | `password`, `password_hash`, `token_hash` ausentes en todos los recursos. |
| AD-26 | Admin no puede leer contraseña | No existe endpoint/campo; test explícito. |
| AD-27 | Admin normal intenta desactivar/resetear/editar a un superusuario | 403 `superuser_required`; no se modifica. |

#### L. Tokens de reset

| ID | Escenario | Resultado esperado |
| --- | --- | --- |
| T-01 | Token válido | Cambia contraseña, marca usado, invalida otros, revoca refresh. |
| T-02 | Token usado dos veces | 400 `invalid_or_expired_token`. |
| T-03 | Token vencido | 400. |
| T-04 | Token invalidado por nuevo reset | 400. |
| T-05 | Token invalidado por cambio de contraseña | 400. |
| T-06 | Token invalidado por desactivación | 400. |
| T-07 | Token de otro usuario | 400; no revela. |
| T-08 | Token en BD | Solo hash HMAC; nunca plano. |
| T-09 | Contraseña débil | 400; token no se consume. |
| T-10 | Términos pendientes sin aceptar | 400; token no se consume. |
| T-11 | Confirmación exitosa | No emite tokens; obliga a login. |
| T-12 | Solicitud pública con email inexistente | 202 genérico; mismo mensaje. |
| T-13 | Throttle de solicitud/confirmación | 429. |

#### M. Idempotencia y concurrencia

| ID | Escenario | Resultado esperado |
| --- | --- | --- |
| I-01 | Crear pago con key, repetir | Un solo pago; misma respuesta. |
| I-02 | Misma key, body distinto | 409 `idempotency_conflict`. |
| I-03 | Dos requests concurrentes misma key | Una fila; ambas respuestas coherentes. |
| I-04 | Extender con key, repetir | Una extensión. |
| I-05 | Crear usuario con key, repetir | Un usuario; sin secreto en replay. |
| I-06 | Cambiar precio con key, repetir | Un plan nuevo. |
| I-07 | Aprobar y anular concurrentemente | Estado final consistente; sin cobertura duplicada. |
| I-08 | Dos aprobaciones de pagos distintos concurrentes | Periodos contiguos, sin solape. |
| I-09 | Dos suspensiones concurrentes | Una suspensión efectiva; sin error 500. |
| I-10 | Dos creaciones de pago pendiente | Una 201, otra 409. |
| I-11 | Fallo a mitad de transacción | Rollback; no queda idempotencia huérfana. |
| I-12 | Deadlock simulado | Reintento único o 409 `concurrency_conflict`; no 500 con detalles. |

#### N. Dashboard y métricas

> Los IDs `D-xx` de esta tabla son identificadores de prueba; no son las decisiones `D-xx` de §14.4.

| ID | Escenario | Resultado esperado |
| --- | --- | --- |
| D-01 | Sin datos | Ceros/listas vacías; no cifras inventadas. |
| D-02 | Con usuarios/pagos | Conteos y sumas coinciden con consultas directas. |
| D-03 | Pago anulado | No suma en ingresos. |
| D-04 | Pago rechazado | No suma. |
| D-05 | Pago aprobado este mes | Suma en `revenue_this_month`. |
| D-06 | Pago aprobado mes anterior | Solo en `revenue_total`. |
| D-07 | Suspendida vencida | Cuenta como suspendida, no como vencida. |
| D-08 | Próximos 7 días | Incluye hoy..hoy+6; excluye suspendidas/canceladas. |
| D-09 | Zona horaria | Mes en Bogotá, no UTC. |
| D-10 | Rango de fechas inválido | 400. |
| D-11 | Staff no admin | 403. |
| D-12 | Admin normal | 200; no requiere suscripción propia. |

#### O. Seguridad

| ID | Escenario | Resultado esperado |
| --- | --- | --- |
| SEC-01 | Enviar `is_staff`/`is_superuser` en PATCH perfil | Ignorado/rechazado; no escala. |
| SEC-02 | Enviar `user` en pago | Rechazado; se usa `request.user`. |
| SEC-03 | IDOR en pagos/suscripciones/usuarios | 404. |
| SEC-04 | Refresh sin CSRF | 403. |
| SEC-05 | Logout sin CSRF | 403. |
| SEC-06 | CORS con origen no permitido | Sin cabecera CORS. |
| SEC-07 | Token de reset en logs | Ausente. |
| SEC-08 | Contraseña temporal en auditoría/idempotencia | Ausente/redactada. |
| SEC-09 | Fuerza bruta login/reauth/reset | 429 tras umbral. |
| SEC-10 | Access token tras cambio de contraseña | 401. |
| SEC-11 | Access token tras suspensión | 403 en finanzas. |
| SEC-12 | Access token tras desactivación | 401. |
| SEC-13 | Claims JWT manipulados | 401. |
| SEC-14 | Respuesta de error 500 | Sin SQL, rutas, secretos ni stack trace. |
| SEC-15 | Enumeración de email en login/reset | Misma respuesta/timing razonable. |
| SEC-16 | Mass assignment en admin user | Campos no permitidos rechazados. |
| SEC-17 | Admin normal intenta endpoint superuser | 403. |
| SEC-18 | Último superusuario | Protegido. |
| SEC-19 | Pagos no aparecen en finanzas personales | Invariante consultada. |
| SEC-20 | Admin no ve finanzas personales | Respuesta sin movimientos/metas/fondo. |

#### P. Inicialización D-01 (bootstrap)

| ID | Escenario | Resultado esperado |
| --- | --- | --- |
| BO-01 | `--dry-run` con manifiesto de dos cuentas | Reporte de 2 cuentas; no escribe pagos, suscripciones, eventos ni auditoría. |
| BO-02 | `--apply` en la fecha de activación | Dos pagos `approved` de 10.000 COP, métodos del manifiesto, `bootstrap_key` único, suscripciones `active`, cobertura desde la fecha de activación según §6.4. |
| BO-03 | Re-ejecutar después del éxito | No crea pagos/eventos/auditoría; reporta “ya inicializado”; cuentas intactas. |
| BO-04 | Dos ejecuciones concurrentes | Una sola transacción gana; cada cuenta queda con exactamente un pago inicial; la otra no duplica ni devuelve 500. |
| BO-05 | Falla al procesar la segunda cuenta | Rollback total: ninguna de las dos queda con pago, suscripción activa, evento o auditoría parcial. |
| BO-06 | Manifiesto con 0/1/3 cuentas, UUID repetido, email que no coincide, método ausente o cuenta anonimizada/inactiva | Aborta antes de escribir; no se crea ni modifica nada. |
| BO-07 | UUID/datos personales antes y después | Mismo `id`, email, nombre, `is_active`, `date_joined` y hash de contraseña; no se crean usuarios; conteo total sigue siendo 2. |
| BO-08 | Propietario/staff con suscripción `pending` | `/movements/` devuelve 403; el panel `/api/v1/admin/` sigue funcionando si es staff. Tras el bootstrap, `/movements/` devuelve 200. |
| BO-09 | Fecha de activación día 29/30/31 | `period_end` calculado con ancla y ajuste al último día; no se usan 30 días fijos. |
| BO-10 | Pago inicial con referencia/nota opcionales | Se guardan si el manifiesto las trae; vacías no bloquean; no se inventan. |
| BO-11 | Auditoría y eventos | Por cuenta: una entrada `bootstrap_payment_registered` en auditoría; `payment_approved` y `subscription_activated` en eventos; actor, motivo y `activation_date` correctos; sin secretos. |
| BO-12 | Pago inicial anulado y reintento | El reintento no crea un segundo pago inicial; detecta la clave existente y aborta para revisión administrativa. |
| BO-13 | Conteos financieros antes/después | Sin cambios en `Movement`, `Budget`, `SavingsGoal`, `SavingsFund` ni sumas; los pagos de suscripción no contaminan finanzas. |

#### Q. Frontend (manual guiado)

| ID | Flujo | Resultado esperado |
| --- | --- | --- |
| UI-01 | Registro | Va a `/suscripcion`, no a dashboard. |
| UI-02 | Login pendiente/vencido/suspendido | Pantalla correcta; sin enlaces financieros. |
| UI-03 | Reportar pago | Modal, idempotencia, estado en revisión. |
| UI-04 | Pago duplicado | Muestra el existente; no crea otro. |
| UI-05 | Renovación temprana | Explica apilamiento y muestra cobertura del backend. |
| UI-06 | Suspensión | Mensaje visible; sin CTA de pago; cuenta accesible. |
| UI-07 | Cambio forzado | Bloquea finanzas hasta completar; luego login. |
| UI-08 | Admin sin reauth | Modal de contraseña; reintento único. |
| UI-09 | Crear usuario | Secreto una vez; no reaparece al recargar. |
| UI-10 | Aprobar pago | Cobertura actualizada; sin doble click. |
| UI-11 | Dashboard admin | Cifras reales; error visible si falla. |
| UI-12 | Configuración incompleta | Banner; CTA de pago oculto. |
| UI-13 | Reactivación | Datos financieros reaparecen sin pérdida. |
| UI-14 | Responsive | Móvil/tablet sin pérdida de acciones críticas. |
| UI-15 | Accesibilidad | Teclado, foco, etiquetas, `aria-live`. |
| UI-16 | Build/lint | `npm run build` y lint sin errores nuevos. |
| UI-17 | Inicialización D-01 | No existe botón/ruta de bootstrap; el panel solo muestra los dos pagos aprobados, eventos y auditoría; `bootstrap_key` no aparece. |
| UI-18 | Cuentas inicializadas | Ambas ven cobertura activa y sus finanzas; no hay bypass por rol ni pantalla especial. |

### 10.3 Pruebas de regresión financiera existente

Deben seguir pasando las 205 pruebas actuales y estas áreas:

| Área | Qué verificar |
| --- | --- |
| Categorías | CRUD, duplicados, categorías predeterminadas, ownership. |
| Movimientos | Ingreso/gasto, edición, borrado, filtros, paginación, idempotencia, fechas, importes. |
| Presupuestos | Límites, regla 50/30/20, alertas, duplicados por categoría/mes. |
| Metas | Aportes, retiros, progreso, borrado con aportes, ownership. |
| Fondo | Aporte, retiro, movimientos, borrado de aporte, saldo, idempotencia. |
| Dashboard | Totales, balance, gastos por categoría, últimos movimientos. |
| Reportes | Ingresos/gastos, evolución, categorías, regla 50/30/20, filtros. |
| Auth | Registro, login, refresh, logout, CSRF, throttles, cookies. |
| Perfil | GET/PATCH, cambio de contraseña, baja, anonimización. |
| Errores | Sobre `error`, `request_id`, códigos, 401/403/404/409. |
| Cálculos | Ningún cambio en servicios financieros; los pagos de suscripción no los tocan. |

**Invariante de regresión:** aprobar un pago de suscripción no modifica ninguna fila de `movements_movement`, `budgets_budget`, `savings_savingsgoal`, `savings_savingsfund` ni `savings_fundcontribution`. Se prueba con un snapshot de conteos/sumas antes y después.

### 10.4 Pruebas de migración

| ID | Escenario | Resultado esperado |
| --- | --- | --- |
| MG-01 | `migrate` desde base vacía | Esquema completo, constraints e índices. |
| MG-02 | `migrate` sobre copia de producción | Sin pérdida; usuarios existentes con suscripción. |
| MG-03 | Backfill `pending` | Todos los usuarios, incluidos staff/superuser, con `pending`; login permitido, finanzas bloqueadas. |
| MG-04 | Bootstrap D-01 de las dos cuentas | Dos pagos aprobados de 10.000 COP, `bootstrap_key` único, suscripciones activas, cobertura desde la fecha de activación; UUID/datos personales intactos. |
| MG-05 | Constraint de términos | Invitados permitidos; no invitados rechazados. |
| MG-06 | Idempotency choices | Nuevas operaciones aceptadas; viejas intactas. |
| MG-07 | Rollback lógico | Apagar enforcement restaura acceso sin borrar tablas. |
| MG-08 | Reversión de migración | Solo si no hay datos; documentada; backup previo. |
| MG-09 | Conteos post-migración | Usuarios, movimientos, presupuestos, metas, fondo y sumas iguales. |
| MG-10 | Jobs | Expiración/reconciliación se ejecutan sin errores. |
| MG-11 | Re-ejecución del bootstrap | No duplica pagos, eventos ni auditoría; no modifica usuarios. |
| MG-12 | Fallo del bootstrap en la segunda cuenta | Rollback de ambas; ninguna queda activa parcialmente. |

### 10.5 Pruebas de rendimiento y consultas

- `GET /admin/users/` con 10.000 usuarios: paginación y filtros < 500 ms en entorno de prueba; sin N+1 (usar `select_related`/`annotate`).
- `GET /admin/dashboard/`: agregados en una o pocas consultas; < 1 s con volumen moderado.
- `HasActiveSubscription`: una consulta adicional por request financiero; verificar con `assertNumQueries`.
- Aprobación: pocas consultas y bloqueos cortos; sin transacción de larga duración.
- Listados de pagos: índices por estado/fecha.
- No se prometen cifras de producción; son objetivos de prueba.

### 10.6 Comandos de referencia (no ejecutados)

```bash
# Backend, PostgreSQL de test
python manage.py test apps.users apps.subscriptions apps.categories apps.movements \
  apps.budgets apps.savings apps.analytics --settings=config.settings.test

# Migraciones en base vacía de prueba
python manage.py migrate --settings=config.settings.test
python manage.py makemigrations --check --dry-run

# Frontend
npm run build
npm run lint
```

No se ejecutaron en este análisis. No se conectó a Supabase ni a producción.

### 10.7 Criterios de salida

1. Las 205 pruebas existentes pasan en PostgreSQL 15.
2. Las pruebas nuevas de §10.2 pasan; no hay críticas omitidas.
3. Cobertura de `periods.py` y `access.py` ≥95%; permisos y transiciones al 100% de ramas críticas.
4. Migración probada en copia anonimizada; conteos idénticos.
5. UAT manual de flujos de §9 completado.
6. No hay secretos en respuestas, auditoría, idempotencia ni logs.
7. No hay regresiones en cálculos financieros.
8. El panel admin no muestra datos financieros personales.
9. Los códigos de error nuevos están en el handler y en el contrato.
10. El bootstrap D-01 se probó en seco y en copia anonimizada: dos pagos, cero duplicados, datos personales intactos y rollback total ante fallo.
11. Se documentan resultados y desviaciones antes de producción.

<a id="11-plan-de-migración-y-despliegue"></a>
## 11. Plan de migración y despliegue

> **Restricción:** este plan es documental. No se ejecutó ninguna migración, SQL, conexión a Supabase, cambio de variables ni despliegue. La ejecución requiere aprobación del propietario y acceso operativo a Render/Supabase, que este análisis no tiene ni solicita.

### 11.1 Estrategia de despliegue

Se recomienda un despliegue en **dos releases** para no crear una ventana de acceso inconsistente:

```text
Release 1 (compatible):
  migraciones aditivas + app subscriptions + campos de usuario + API/UI admin
  + backfill de TODOS los usuarios existentes a Subscription(status=pending)
  + enforcement APAGADO (flag SUBSCRIPTIONS_ENFORCEMENT_ENABLED=false)
  → las cuentas siguen accediendo como hoy; se valida todo sin bloquear a nadie

Release 2 (activación):
  inicialización D-01 de las dos cuentas existentes (pago aprobado de 10.000 COP)
  + verificación de cobertura, auditoría y datos intactos
  + frontend con guardias + HasActiveSubscription activa
  + flag=true
  → las dos cuentas quedan activas; cualquier cuenta no inicializada quedaría pendiente
```

**Por qué:** si se activa el enforcement en el mismo release que la migración, cualquier retraso en el backfill o un error de constraint deja a todos los usuarios sin finanzas. El flag permite rollback inmediato sin revertir esquema, y la inicialización D-01 se ejecuta en una ventana controlada, no como parte de `migrate`.

**Alcance cerrado:** el propietario declara que hoy existen exactamente dos cuentas. Si el inventario real difiere, la activación se detiene y se revisa la decisión; no se amplía el bootstrap de forma silenciosa ni se crean cuentas nuevas para “completar” el par.

**Flag temporal:** `SUBSCRIPTIONS_ENFORCEMENT_ENABLED` (bool, default `false` en el release 1, `true` en producción tras validar). Cuando es `false`, `HasActiveSubscription` delega en `IsActiveAccount` y registra una advertencia `subscriptions_enforcement_disabled`. Es una medida de transición, no un modo permanente; se elimina en la fase 6.

**Ventana:** preferiblemente fuera de horario pico (Bogotá), con backup verificado y una persona responsable de rollback. Si el volumen es bajo, la ventana puede ser de 30–60 minutos; no se promete un tiempo sin medir.

### 11.2 Dependencias y orden de migraciones

| # | Migración / acción | Depende de | Tipo | Riesgo |
| --- | --- | --- | --- | --- |
| 1 | `common`: `AdminAuditLog` | `users` existente | Aditiva | Bajo |
| 2 | `common`: ampliar `IdempotencyRecord.operation` | #1 | Constraint | Medio (lock) |
| 3 | `subscriptions`: `SubscriptionPlan`, `SubscriptionConfiguration`, `Subscription`, `SubscriptionPayment`, `SubscriptionExtension`, `SubscriptionEvent` | `users` | Aditiva | Bajo |
| 4 | `users`: `must_change_password`, `password_changed_at`, `invited_by`, `invited_at` | #3 | Aditiva (nullable/default) | Bajo |
| 5 | `users`: `PasswordResetToken` | #4 | Aditiva | Bajo |
| 6 | `users`: reemplazar `users_user_terms_required` por `users_user_terms_required_v2` | #4 | Constraint | Medio |
| 7 | Datos: plan inicial 10.000 COP + configuración singleton vacía | #3 | Data migration/command | Bajo |
| 8 | Datos: backfill de suscripciones `pending` para todos los usuarios existentes | #3, #4 | Command idempotente | Medio |
| 9 | Datos: inicialización D-01 de las dos cuentas existentes con pago aprobado | #7, #8 | Command idempotente | **Alto** (una vez) |
| 10 | Código release 1 + frontend tolerante | #1–#8 | Deploy | Medio |
| 11 | Validación y activación del flag | #9, #10 | Config | Medio |
| 12 | Job de expiración/reconciliación | #11 | Operación | Bajo |

**Reglas:**

- Las migraciones 1–6 son aditivas o de constraint; el código viejo sigue funcionando.
- La migración 6 no debe ejecutarse si hay filas que no cumplen la nueva constraint (no las hay: todos los usuarios actuales tienen términos o son staff; los invitados nuevos aún no existen).
- La 8 y la 9 no se ejecutan como parte de `migrate` en producción; son comandos explícitos y verificables. La 8 puede ir por lotes con `--batch-size`; la 9 es una transacción única para las dos cuentas.
- El plan inicial se crea con `amount=10000.00`, `currency=COP`, `effective_from=hoy`; la configuración Nequi/efectivo se crea **vacía** y el admin la completa antes de abrir pagos. No se inventan números.
- Si se prefiere una migración de datos atómica para el plan, es aceptable porque es una sola fila; el backfill y el bootstrap D-01 no.
- La 9 exige que el plan activo siga siendo de 10.000 COP. Si el precio cambió antes de ejecutar, se aborta y se revisa con el propietario; no se usa otro importe.

### 11.3 Estrategia de cuentas existentes (D-01 aprobada)

**Política aprobada:** opción A para todos los usuarios existentes. El backfill crea `Subscription(status=pending)` para **todos**, incluidos staff y superusuarios. Ninguno recibe acceso financiero hasta tener un pago aprobado. No hay `legacy-active`, no hay 30 días de gracia y no se concede acceso por ser propietario o administrador.

La ventana técnica de Release 1, con `SUBSCRIPTIONS_ENFORCEMENT_ENABLED=false`, no es una suscripción ni una gracia: las cuentas siguen `pending` en la base y no se consideran suscritas. Debe ser mínima, comunicada y cerrarse en la fecha oficial de activación. Si el propietario exige bloqueo inmediato, puede ejecutar backfill + bootstrap + flag en una sola ventana; el flag sigue existiendo para rollback.

La única excepción es la inicialización explícita de las **dos cuentas existentes** declaradas por el propietario. Se registra un pago aprobado de 10.000 COP por cada una, con inicio en la fecha oficial de activación del módulo. No se crean cuentas ni se modifican UUID, email, nombre, contraseña, `is_active`, `date_joined` ni datos personales.

#### 11.3.1 Inventario y manifiesto cerrado

El propietario declara que hoy existen exactamente **dos** cuentas: la suya y la de un amigo. Esa cifra no se verificó desde este entorno y debe confirmarse contra producción justo antes de ejecutar. El manifiesto no se versiona en el repositorio ni se incluye en logs; contiene datos personales y se destruye según la política de manejo de datos.

Formato propuesto (valores de ejemplo, **no reales**):

```json
{
  "accounts": [
    {
      "user_id": "<uuid-de-la-cuenta-1>",
      "email": "<email-de-la-cuenta-1>",
      "method": "nequi",
      "reference": "<referencia-opcional>",
      "note": "<nota-opcional>",
      "reported_paid_at": null
    },
    {
      "user_id": "<uuid-de-la-cuenta-2>",
      "email": "<email-de-la-cuenta-2>",
      "method": "cash",
      "reference": "",
      "note": "<nota-opcional>",
      "reported_paid_at": null
    }
  ]
}
```

Reglas del manifiesto:

- Exactamente **dos** entradas distintas; ni una más ni una menos.
- `user_id` es la fuente de verdad; `email` se compara sin modificar la cuenta y debe coincidir con el usuario existente.
- `method` es obligatorio y debe ser el método real (`nequi` o `cash`); no hay valor por defecto.
- `reference` y `note` son opcionales; `reported_paid_at` es opcional y no decide la vigencia.
- El propietario debe confirmar que el pago real de 10.000 COP ya se recibió por cada cuenta. Si falta uno, **no se ejecuta** el bootstrap; por atomicidad, ambas cuentas permanecen `pending`.
- Si el conteo de usuarios no es 2, si un UUID/email no coincide, si falta una cuenta o si hay duplicados, se aborta sin escribir nada y se revisa la decisión.

#### 11.3.2 Precondiciones

1. Release 1 desplegado con `SUBSCRIPTIONS_ENFORCEMENT_ENABLED=false`.
2. Migraciones 1–7 aplicadas; plan activo de 10.000 COP y configuración creada (puede estar vacía para el bootstrap, porque el pago lo registra un admin).
3. `backfill_subscriptions --mode=pending` ejecutado y verificado: las dos cuentas tienen `Subscription(status=pending, coverage_*=NULL)`.
4. Ninguna de las dos cuentas tiene pagos de suscripción previos, extensión, suspensión ni cancelación.
5. Ambas cuentas están activas (`is_active=true`) y no anonimizadas; si una no puede iniciar sesión, se detiene y se resuelve primero sin modificar datos personales.
6. Backup/snapshot verificado y restore probado; conteos y sumas financieras registrados.
7. Actor con `is_superuser=true` y `is_active=true`, identificado por `--actor-email`.
8. Fecha de activación elegida y comunicada; en la primera ejecución con `--apply`, el comando exige que coincida con la fecha local de Bogotá. El `--dry-run` puede usar la fecha planificada.
9. Registro público controlado durante la ventana: si se crea una tercera cuenta, se aborta y se revisa; no se amplía el manifiesto automáticamente.

#### 11.3.3 Comando

```bash
# 1) Ensayo: no escribe nada.
python manage.py bootstrap_existing_accounts \
  --manifest=/secure/d01.json \
  --actor-email=<superusuario> \
  --activation-date=YYYY-MM-DD \
  --dry-run

# 2) Ejecución real: requiere --apply y fecha de hoy en Bogotá.
python manage.py bootstrap_existing_accounts \
  --manifest=/secure/d01.json \
  --actor-email=<superusuario> \
  --activation-date=YYYY-MM-DD \
  --apply
```

- Sin `--apply`, el comando es solo lectura (`dry-run`).
- No existe `--force`. Cualquier validación fallida aborta.
- `--actor-email` debe corresponder a un superusuario activo; el comando corre por consola, no por HTTP, y no usa `Idempotency-Key` de API.
- En el primer `--apply`, `--activation-date` debe ser igual a `business_today()` (America/Bogota). La fecha oficial de activación es la fecha real de la ejecución exitosa. El `--dry-run` puede usar la fecha planificada y no escribe.
- En una re-ejecución, si ambos pagos iniciales ya existen, el comando reporta “ya inicializado” y no escribe; la fecha se lee de los pagos existentes y no se altera.
- El comando imprime un resumen sin emails completos, sin tokens y sin datos financieros personales.
- El actor puede ser una de las dos cuentas (por ejemplo, el propietario superusuario) solo para esta inicialización única y auditada. Esto no crea una regla general de autoaprobación para pagos ordinarios.

#### 11.3.4 Algoritmo transaccional

1. Parsear y validar el manifiesto completo **antes** de abrir la transacción.
2. Verificar conteo total de usuarios = 2, UUID/email distintos y coincidentes, cuentas activas/no anonimizadas, suscripciones `pending` sin cobertura y sin pagos/extensiones.
3. Abrir `transaction.atomic()` y bloquear las dos `Subscription` con `select_for_update()` en orden ascendente de UUID. No se bloquea ni se actualiza `User`; solo se lee.
4. Para cada cuenta, dentro de la transacción:
   - Si ya existe un pago con `bootstrap_key="d01:<user_uuid>"`, verificar que sea `approved`, del mismo usuario, importe 10.000 COP, método y periodo esperados, que la `Subscription` esté `active` con la misma cobertura y que existan los dos eventos y la entrada `bootstrap_payment_registered` esperados. Si todo coincide, marcar “omitido” sin escribir; si algo no coincide, abortar.
   - Si no existe, crear `SubscriptionPayment` aprobado con los valores de §11.3.5, actualizar la `Subscription` a `active` con `coverage_start`, `coverage_end` y `billing_anchor_day` calculados (sin tocar suspensión/cancelación), crear `SubscriptionEvent(payment_approved)`, `SubscriptionEvent(subscription_activated)` y una sola entrada `AdminAuditLog(bootstrap_payment_registered)`.
5. Si las dos cuentas ya estaban inicializadas y coinciden, hacer COMMIT sin escrituras y reportar éxito idempotente.
6. Si una está inicializada y la otra no, abortar: no se completa un estado parcial por una vía alternativa; se investiga.
7. Ante colisión de `subscriptions_bootstrap_key_uniq` por concurrencia, revertir la transacción, releer ambos pagos y verificar; si ambos son válidos, reportar éxito idempotente; si no, abortar.
8. Cualquier excepción revierte **ambas** cuentas: no queda pago, suscripción activa, evento ni auditoría parcial.

**Orden de bloqueo:** `Subscription` (UUID ascendente) → `SubscriptionPayment` → `SubscriptionEvent`/`AdminAuditLog`. No se bloquean tablas financieras personales.

**Idempotencia durable:** el bootstrap no usa `IdempotencyRecord` ni una `Idempotency-Key` HTTP, porque ese registro tiene TTL y está pensado para reintentos de API. La garantía permanente es `bootstrap_key` único más la transacción y la verificación de los pagos existentes.

#### 11.3.5 Datos exactos del pago inicial

| Campo | Valor |
| --- | --- |
| `subscription` / `user` | Suscripción y usuario existentes; `user == subscription.user`. |
| `plan` | Plan activo, que debe tener `amount=10000.00` y `currency=COP`; si no, abortar. |
| `amount` / `expected_amount` | `10000.00` / `10000.00`; sin override. |
| `currency` | `COP`. |
| `method` | `nequi` o `cash`, tomado del manifiesto. |
| `status` | `approved`. |
| `source` | `admin_manual`. |
| `bootstrap_key` | `d01:<UUID del usuario>`; único, inmutable, no expuesto. |
| `reference` / `note` | Del manifiesto; vacíos si no se proporcionaron. |
| `reported_paid_at` | Del manifiesto o `NULL`; no decide la cobertura. |
| `created_by` / `approved_by` | Superusuario actor. |
| `approved_at` | Fecha/hora real de la ejecución (Bogotá). |
| `period_start` | Fecha oficial de activación (`activation_date`). |
| `period_end` | `period_end(activation_date, activation_date.day)` según §6.4. |
| `anchor_day_after` | Día de `activation_date` (1–31). |
| `review_note` | `"Inicialización D-01"`. |
| `amount_override_reason` | `""`. |
| `Subscription.status` | `active`. |
| `Subscription.coverage_*` | `coverage_start=activation_date`; `coverage_end=period_end`; `billing_anchor_day=activation_date.day`. |
| Eventos | `payment_approved` y `subscription_activated`, con `metadata` de activación y sin secretos. |
| Auditoría | Una entrada `bootstrap_payment_registered` por cuenta, con actor, motivo “Inicialización D-01”, `activation_date`, método y `bootstrap_key`. |

**Cálculo del primer vencimiento:** se usa el mismo algoritmo de §6.4, sin una fórmula paralela. Si la fecha de activación es día 31 y el mes siguiente no tiene 31, el siguiente ancla se ajusta al último día y `period_end` es el día anterior. Ejemplos de la regla: un inicio 31 de enero termina el 27 de febrero (28 en año bisiesto); un inicio 30 de abril termina el 29 de mayo porque el siguiente periodo empieza el 30 de mayo. No se usan 30 días fijos.

**Por qué no usa el endpoint admin de dos pasos:** el bootstrap necesita atomicidad sobre las dos cuentas y una clave de idempotencia durable, no una `Idempotency-Key` HTTP que expira. El comando escribe el pago ya aprobado con los mismos campos y eventos funcionales, pero con una sola entrada de auditoría específica por cuenta (`bootstrap_payment_registered`), en una sola transacción. No crea un endpoint nuevo ni permite que un admin lo repita desde la UI.

#### 11.3.6 Verificación obligatoria

Después del `--apply`, antes de encender el flag:

- `User.objects.count() == 2`; los dos UUID son exactamente los del manifiesto; no se creó ninguna cuenta.
- Comparar un snapshot interno de `id`, `email`, `full_name`, `is_active`, `date_joined` y hash de contraseña: deben ser idénticos. El hash no se imprime. El login de verificación puede actualizar `last_login`; es el único campo operativo que cambia y no es un dato de identidad.
- Cada cuenta tiene exactamente una `Subscription`, en `active`, con `coverage_start=activation_date` y `coverage_end` calculado.
- Cada cuenta tiene exactamente un `SubscriptionPayment` con `bootstrap_key="d01:<uuid>"`, `status=approved`, `amount=10000.00`, método del manifiesto.
- Cada cuenta tiene exactamente una entrada de auditoría (`bootstrap_payment_registered`) y dos eventos (`payment_approved`, `subscription_activated`); no hay duplicados.
- No cambió ningún conteo/suma de `Movement`, `Budget`, `SavingsGoal`, `SavingsFund` ni `FundContribution`.
- Re-ejecutar el comando no crea pagos, eventos ni auditoría; devuelve “ya inicializado”.
- Con el flag encendido, ambas cuentas inician sesión y `GET /api/v1/movements/` responde 200; el propietario puede entrar al panel admin con su permiso administrativo independientemente de la suscripción, pero sus finanzas personales siguen sujetas a ella.
- No se crean usuarios de prueba en producción para este smoke; los estados `pending`/`suspended` se validan en staging.

#### 11.3.7 Fallos, reintentos y corrección

- Validación fallida (conteo, UUID, email, método, plan, fecha, cuenta inactiva): abortar sin escrituras; corregir el manifiesto o el dato operativo y repetir el dry-run.
- Fallo dentro de la transacción: rollback total de las dos cuentas; el flag permanece apagado.
- Colisión concurrente: la transacción perdedora revierte y verifica los pagos ganadores; no se duplica nada.
- Si el pago inicial fue anulado después del bootstrap, un reintento detecta la clave existente y **no** crea otro pago; se requiere revisión administrativa y, si corresponde, un pago nuevo sin `bootstrap_key` con su propia auditoría.
- Si la verificación posterior falla, apagar el flag; no borrar pagos, eventos ni auditoría para “reintentar”. Corregir con el procedimiento administrativo documentado o restaurar backup solo ante corrupción.
- No se eliminan usuarios, suscripciones ni pagos para volver a ejecutar el bootstrap.

#### 11.3.8 Orden de ejecución

1. Release 1 con flag apagado y backfill `pending` verificado.
2. Dry-run del bootstrap con el manifiesto y la fecha de activación.
3. En la fecha oficial, `--apply` con el actor superusuario.
4. Verificación de §11.3.6.
5. Encender `SUBSCRIPTIONS_ENFORCEMENT_ENABLED=true` (Release 2) y desplegar el frontend con guardias.
6. Verificar login y acceso financiero de las dos cuentas; monitorear 24–48 h.
7. Comunicar a las dos cuentas la fecha de activación y su primer vencimiento.

**Verificación previa:** contar usuarios totales, usuarios con movimientos, usuarios con datos en cada app y staff/superusers. No se ejecutó.

### 11.4 Compatibilidad entre versiones

| Combinación | Comportamiento | Acción |
| --- | --- | --- |
| Backend nuevo + frontend viejo | El frontend viejo ignora campos nuevos; al recibir 403 de suscripción muestra un error genérico. | Desplegar frontend nuevo antes de activar enforcement, o en la misma ventana. |
| Backend viejo + frontend nuevo | `/subscriptions/me/` y `/admin/...` dan 404; las guardias deben tolerar el error y no romper login. | Desplegar backend primero. |
| Backend nuevo (flag off) + frontend nuevo | Login/registro funcionan; el frontend puede mostrar paywall mientras el backend aún permite finanzas. | Ventana corta; no comunicar “bloqueado” hasta flag on. |
| Backend nuevo (flag on) + frontend nuevo | Comportamiento objetivo. | Validar. |
| Migración aplicada + código viejo | Campos/tablas extra ignorados; constraint nueva permite más casos de los que el código viejo usa. | Rollback de código seguro. |
| Código nuevo + migración no aplicada | Falla al consultar tablas/campos. | Nunca desplegar código antes de migrar. |

- No se cambia el prefijo `/api/v1/` ni se rompen endpoints existentes.
- Los campos añadidos a respuestas son aditivos; los clientes deben ignorar desconocidos.
- El nombre `access` del token se mantiene; el estado va en `access_state` para no romper.
- Los códigos de error nuevos no cambian los existentes.

### 11.5 Respaldo y verificación previa

Antes de cualquier DDL:

1. Confirmar el plan de Supabase (backup automático/PITR) y la retención.
2. Crear un backup/snapshot manual verificable o confirmar uno reciente; **no** se solicita la contraseña ni se conecta desde este análisis.
3. Restaurar el backup en un proyecto/staging y probar que la aplicación arranca; si no se puede restaurar, no se considera un backup válido.
4. Registrar conteos y sumas de control de las tablas financieras y de usuarios (sin datos personales en el reporte):

```text
users_count, non_staff_count, staff_count
uuid/email de las dos cuentas D-01 (en el manifiesto seguro, no en logs)
movements_count, sum(amount) por tipo
budgets_count
savings_goals_count, contributions_count, fund_contributions_count
dashboard/report totals de referencia
```

5. Verificar que no hay migraciones pendientes ni divergencias (`showmigrations`, `makemigrations --check`).
6. Verificar espacio, conexiones y límites de Supabase; evitar el pooler en modo transacción para DDL.
7. Congelar despliegues de otros cambios durante la ventana.
8. Designar responsable de negocio para aprobar la fecha de activación, el manifiesto D-01 y el encendido del flag.

**No se ejecutó nada de esto.**

### 11.6 Runbook de despliegue (Release 1)

| Paso | Acción | Verificación | Rollback |
| --- | --- | --- | --- |
| 1 | Backup/snapshot y restore test | Restore OK | Abortar |
| 2 | Desplegar código release 1 con flag `false` | Health/login OK | Revertir release |
| 3 | Ejecutar migraciones 1–7 | `migrate` sin errores; tablas/índices existen | Restaurar backup si hay corrupción; no revertir DDL aditivo |
| 4 | Ejecutar `backfill_subscriptions --mode=pending --dry-run` | Reporte coherente; 2 cuentas | Abortar |
| 5 | Ejecutar backfill real `--mode=pending` | 2 suscripciones `pending`; sin duplicados | Re-ejecutar idempotente; no borrar |
| 6 | Verificar inventario D-01 | Exactamente 2 usuarios; UUID/email del manifiesto coinciden | Abortar y revisar |
| 7 | Configurar Nequi/efectivo y verificar precio 10.000 | `configured=true`; plan activo de 10.000 | Corregir configuración |
| 8 | Ejecutar `bootstrap_existing_accounts --dry-run` | 2 cuentas, 0 escrituras, sin errores | Corregir manifiesto |
| 9 | Smoke no destructivo de admin/API | Login existente, dashboard, lectura de configuración, auditoría; sin crear usuarios de prueba | Flag off |
| 10 | Validar frontend nuevo en staging | Rutas, paywall, admin | Revertir frontend |
| 11 | Comunicar a las dos cuentas la ventana de activación | — | — |

**Nota:** el paso 4/5 puede requerir una ventana si la tabla de usuarios es grande; usar `--batch-size` y ejecutar desde un job de Render o consola de Supabase con conexión directa, no desde el pooler transaccional. El paso 8 no escribe; el `--apply` se hace en el Release 2.

### 11.7 Activación (Release 2)

1. Verificar que los 2 usuarios tienen `Subscription(status=pending)` y que no hay pagos de suscripción previos.
2. Ejecutar `bootstrap_existing_accounts --dry-run` con el manifiesto definitivo y la fecha de activación.
3. En la fecha oficial, ejecutar `--apply` con el superusuario actor; el flag sigue apagado.
4. Verificar §11.3.6: 2 pagos aprobados de 10.000 COP, `bootstrap_key` único, 2 suscripciones activas, cobertura correcta, 2 entradas de auditoría (`bootstrap_payment_registered`), 4 eventos, UUID/datos personales intactos y conteos financieros sin cambios.
5. Activar `SUBSCRIPTIONS_ENFORCEMENT_ENABLED=true` en Render (variable de entorno) y reiniciar.
6. Desplegar frontend con guardias si no se hizo antes.
7. Smoke tests **no destructivos**:
   - las dos cuentas D-01: login 200 y `/movements/` 200;
   - propietario staff: panel `/api/v1/admin/` 200; sus finanzas personales siguen sujetas a su suscripción;
   - admin dashboard: métricas reales;
   - auditoría: entradas D-01 exactamente una vez.
   - Los estados `pending`/`suspended`/`expired` se validan en staging; no se crean usuarios de prueba ni se suspenden cuentas reales en producción.
8. Monitorear 24–48 h: 403 por estado, errores 500, latencia, colas de pagos, soporte.
9. Si hay un aumento anómalo de bloqueos, apagar el flag; no borrar pagos ni auditoría.

**Comunicación:** avisar a las dos cuentas la fecha oficial de activación, el primer `coverage_end` y el método registrado. No se inventan fechas ni pagos. Si falta el pago real de una de las dos, no se inicializa ninguna y ambas permanecen `pending`.

### 11.8 Rollback

| Nivel | Situación | Acción | Efecto |
| --- | --- | --- | --- |
| R1 | Bloqueos masivos/errores de permiso | `SUBSCRIPTIONS_ENFORCEMENT_ENABLED=false` y reiniciar | Vuelve el acceso anterior sin tocar datos. |
| R2 | Bug en release 1 | Revertir código a la versión anterior | Tablas/campos extra ignorados; no se pierde nada. |
| R3 | Migración de constraint problemática | Mantener constraint nueva; no revertir a ciegas | Evita fallos por invitados con términos nulos. |
| R4 | Corrupción de datos | Restaurar backup verificado; incidente | Última opción; implica pérdida de datos posteriores al backup. |
| R5 | Job de expiración falla | Desactivar cron; la permission sigue bloqueando por fecha | El estado mostrado puede quedar desactualizado; reconciliar. |
| R6 | Bootstrap D-01 con datos incorrectos | Apagar flag; no borrar pagos/auditoría; revisar y corregir con anulación/pago auditado o restore | Evita duplicados y conserva trazabilidad. |

**No se deben revertir** las migraciones que crean tablas nuevas en producción solo por “limpieza”; son aditivas y permiten rollback de código. Tampoco se deben borrar pagos, eventos o auditoría para “volver atrás”.

### 11.9 Post-despliegue: verificaciones

#### Técnicas

- `GET /api/v1/auth/csrf/` responde 204 (smoke público; no hay endpoint `/health` verificado).
- Login/registro/refresh/logout funcionan; cookies con `Secure` en producción.
- `python manage.py check --deploy` sin errores nuevos (cuando se ejecute).
- `showmigrations` sin pendientes.
- Logs sin `OperationalError`, `IntegrityError` inesperado ni deadlocks repetidos.
- Conexiones a Supabase estables; sin agotar el pool.
- Jobs de expiración/reconciliación programados y ejecutados en dry-run.

#### Funcionales

- Usuario nuevo: registro → `pending` → no finanzas → reporta pago → admin aprueba → `active`.
- Cuentas existentes D-01: exactamente un pago inicial aprobado por cuenta, suscripción `active`, login y finanzas 200; UUID y datos personales intactos; re-ejecución sin duplicados.
- Suspensión: login permitido, mensaje visible, finanzas bloqueadas con token vigente.
- Reactivación: estado correcto según cobertura.
- Pago temprano/tardío: fechas correctas.
- Extensión: cobertura y auditoría.
- Anulación: cobertura recalculada; sin borrado.
- Reset: token una vez; cambio forzado; login nuevo.
- Admin: crear usuario, reset, rol, auditoría.
- Dashboard: cifras reales; sin datos personales.
- Finanzas existentes: dashboard/reportes/movimientos sin cambios.

#### Datos

- Conteos y sumas financieras idénticas al pre-despliegue.
- Cada usuario, incluido staff/superuser, tiene exactamente una suscripción.
- Las dos cuentas D-01 conservan su UUID y datos personales; el conteo total sigue siendo 2 y no se crearon cuentas.
- Hay exactamente dos pagos iniciales con `bootstrap_key`, uno por cuenta, y ningún duplicado.
- No hay pagos pendientes duplicados.
- No hay dos planes activos.
- No hay tokens activos duplicados por usuario.
- `SubscriptionPayment` no tiene filas que referencien `Movement` (no existe FK; verificación conceptual).
- Los pagos aprobados tienen periodo y ancla.
- Los eventos/auditoría de las operaciones de prueba existen exactamente una vez.
- La auditoría D-01 tiene una entrada `bootstrap_payment_registered` por cuenta y los eventos `payment_approved`/`subscription_activated`; no hay entradas duplicadas.

### 11.10 Jobs y operación continua

| Job | Frecuencia | Comando | Efecto |
| --- | --- | --- | --- |
| Expiración | Diario 00:10 Bogotá | `python manage.py expire_subscriptions` | Marca `expired`, crea evento una vez. |
| Reconciliación | Semanal 02:00 | `python manage.py reconcile_subscriptions --dry-run` | Detecta diferencias; no escribe sin `--apply`. |
| Limpieza de tokens | Diario 03:00 | `python manage.py purge_password_reset_tokens` | Elimina/marca tokens vencidos >30 días; nunca toca pagos/auditoría. |
| Backfill | Una vez | `backfill_subscriptions --mode=pending` | Idempotente; todos los usuarios a `pending`. |
| Bootstrap D-01 | Una vez | `bootstrap_existing_accounts --apply` | Dos pagos iniciales aprobados; idempotente; no crea usuarios. |

- Render Cron Job o el scheduler que el propietario elija; no se configura en este análisis.
- Si no hay cron, la seguridad sigue funcionando por fechas; solo el `status` mostrado puede estar desactualizado. El dashboard debe calcular por fechas, no solo por `status`.
- Los jobs deben ser idempotentes y usar lotes; no bloquear tablas grandes.
- Alertas: fallo del job, cola de pagos pendientes > umbral, pagos aprobados sin evento, suscripciones activas sin cobertura.

### 11.11 Dependencias técnicas

- **Python:** no se requieren paquetes nuevos. Se usan `django.core.signing`, `hashlib`, `hmac`, `secrets`, `decimal`, `zoneinfo` y DRF existentes.
- **Frontend:** no se requieren paquetes nuevos; React Router y los estilos actuales bastan.
- **Redis:** opcional para throttles compartidos; no está instalado. Si se añade, es una dependencia de infraestructura y código (`CACHES`), con su propio plan.
- **Correo:** opcional; Django puede usar SMTP sin paquete extra. Sin proveedor, entrega manual.
- **OpenAPI:** no existe; añadir `drf-spectacular` es un trabajo aparte, no un requisito de este módulo.
- **Supabase:** PostgreSQL 15+; usar conexión directa/sesión para DDL; el pooler transaccional puede no soportar bien migraciones largas.
- **Render:** variables de entorno y cron; no se modifican en este análisis.

### 11.12 Variables de entorno nuevas

| Variable | Ejemplo | Uso |
| --- | --- | --- |
| `SUBSCRIPTIONS_ENFORCEMENT_ENABLED` | `false`/`true` | Interruptor de transición. |
| `PASSWORD_RESET_TOKEN_TTL_HOURS` | `24` | TTL del token (1–72). |
| `REAUTH_TOKEN_TTL_SECONDS` | `600` | Vigencia de reauth admin (300–1800). |
| `FRONTEND_URL` | `https://finalfinancy.vercel.app` | Construcción de enlaces de reset; no se toma del request. |
| `SUBSCRIPTION_EXPIRY_BATCH_SIZE` | `500` | Job de expiración. |
| `SUBSCRIPTION_BACKFILL_BATCH_SIZE` | `500` | Backfill. |
| `EMAIL_BACKEND` / `DEFAULT_FROM_EMAIL` | según proveedor | Solo si se habilita correo. |
| `CACHES`/`REDIS_URL` | opcional | Throttles compartidos. |

No se modificó `.env`, Render ni Vercel. Los valores reales los define el propietario; no se solicitan credenciales.

### 11.13 Riesgos específicos de migración

| Riesgo | Probabilidad | Impacto | Mitigación |
| --- | --- | --- | --- |
| Inicialización D-01 omitida o fallida | Baja | Alto | Dry-run, inventario exacto, transacción atómica, verificación y flag off hasta confirmar. |
| Pago inicial duplicado por reintento/concurrencia | Baja | Alto | `bootstrap_key` único, transacción, prueba BO-03/BO-04/MG-11. |
| Manifiesto D-01 incorrecto (UUID/email/método) | Media | Alto | Validación estricta, abortar sin escrituras, confirmación del propietario. |
| Backfill lento/bloqueos | Media | Medio | Lotes, fuera de pico, `lock_timeout`. |
| Constraint de términos falla | Baja | Alto | Validar filas antes; backup; migración en dos pasos. |
| Pooler de Supabase y DDL | Media | Medio | Conexión directa/sesión para migrar. |
| Código nuevo sin migración | Baja | Alto | Orden release; `migrate` antes de servir. |
| Rollback de constraint | Baja | Medio | No revertir; mantener nueva. |
| Datos financieros alterados | Muy baja | Crítico | No tocar apps financieras; checksums; backup. |
| Secretos en idempotencia | Media | Alto | Redacción; pruebas. |
| Jobs no programados | Media | Bajo | La permission bloquea por fecha; monitoreo. |
| Frontend viejo tras enforcement | Media | Medio | Desplegar UI antes/ junto; ventana. |

<a id="12-archivos-existentes-a-modificar-en-orden"></a>
## 12. Archivos existentes a modificar, en orden

> Ninguno se modificó en este análisis. El orden minimiza ventanas de incompatibilidad y permite ejecutar pruebas después de cada bloque.

### 12.1 Backend — configuración y núcleo

| # | Archivo | Cambio | Depende de | Riesgo |
| --- | --- | --- | --- | --- |
| 1 | `Backend/config/settings/base.py` | Añadir `apps.subscriptions` a `INSTALLED_APPS`; constantes `SUBSCRIPTIONS_ENFORCEMENT_ENABLED`, `PASSWORD_RESET_TOKEN_TTL_HOURS`, `REAUTH_TOKEN_TTL_SECONDS`, `FRONTEND_URL`, batch sizes; registrar el modelo de usuario si aplica; `DEFAULT_AUTO_FIELD` ya definido. | — | Bajo |
| 2 | `Backend/config/settings/prod.py` | Validar/forzar flag, `SECURE_*`, `CSRF_TRUSTED_ORIGINS`, cookies; `ENABLE_DJANGO_ADMIN` (propuesto `false` en producción). | #1 | Medio |
| 3 | `Backend/config/settings/dev.py` | Flag de enforcement configurable; no bloquear desarrollo si se desea. | #1 | Bajo |
| 4 | `Backend/config/settings/test.py` | Flag true para pruebas; base PostgreSQL; sin correo real. | #1 | Bajo |
| 5 | `Backend/config/urls.py` | Incluir `apps.subscriptions.urls` y `admin_urls`; condicionar `admin.site.urls` a `ENABLE_DJANGO_ADMIN`. | #1, #6 | Medio |
| 6 | `Backend/apps/common/exceptions.py` | Añadir mensajes/códigos de §7.13; conservar el sobre y `request_id`. | — | Bajo |
| 7 | `Backend/apps/common/models.py` | `AdminAuditLog`; ampliar choices/constraint de `IdempotencyRecord.operation`; índices. | #6 | Medio |
| 8 | `Backend/apps/common/idempotency.py` | Nuevas operaciones; hook de redacción de respuestas con secretos; fingerprint canónico; conflicto 409. | #7 | Alto |
| 9 | `Backend/apps/common/permissions.py` | Mantener `IsActiveAccount`; añadir `IsAdminUser`/`IsSuperUser` si no se usan los de DRF; no meter lógica de suscripción aquí (vive en `subscriptions`). | — | Bajo |
| 10 | `Backend/apps/common/audit.py` (nuevo) | Helper `record_admin_audit(...)` con redacción, request_id e IP. | #7 | Medio |

### 12.2 Backend — usuarios y autenticación

| # | Archivo | Cambio | Depende de | Riesgo |
| --- | --- | --- | --- | --- |
| 11 | `Backend/apps/users/models.py` | Campos `must_change_password`, `password_changed_at`, `invited_by`, `invited_at`; modelo `PasswordResetToken`; reemplazar constraint de términos. | #1 | Alto |
| 12 | `Backend/apps/users/managers.py` | `create_user` acepta términos nulos solo con `invited_at`; normalización de email intacta. | #11 | Medio |
| 13 | `Backend/apps/users/tokens.py` | Reutilizar helpers de cookies/CSRF; añadir generación/validación de reauth o mover a módulo nuevo. | #1 | Medio |
| 14 | `Backend/apps/users/serializers.py` | `UserResource` con `access_state`, `is_admin`, `must_change_password`; serializers de reset/confirmación/reauth/aceptar términos; validación de campos de solo lectura. | #11, #13 | Alto |
| 15 | `Backend/apps/users/services.py` | Registro crea suscripción; reset/confirmación; cambio de contraseña invalida tokens y fija flags; desactivación/anonimización cancela suscripción; reauth. | #11, #14, app subscriptions | Alto |
| 16 | `Backend/apps/users/views.py` | Login/registro con `access_state`; refresh con estado; endpoints reset/confirm/reauth/accept-terms; permisos y throttles. | #14, #15 | Alto |
| 17 | `Backend/apps/users/urls.py` | Rutas nuevas; mantener las existentes. | #16 | Bajo |
| 18 | `Backend/apps/users/throttles.py` | Throttles de reset, confirmación y reauth. | #16 | Bajo |

### 12.3 Backend — app `subscriptions`

Los archivos nuevos se detallan en §13. El orden de creación/integración es:

| # | Componente | Cambio | Depende de |
| --- | --- | --- | --- |
| 19 | `apps/subscriptions/models.py` | Modelos de §4. | #7, #11 |
| 20 | `apps/subscriptions/periods.py` | Algoritmo de fechas/ancla. | — |
| 21 | `apps/subscriptions/access.py` | `evaluate_access`, estados, mensajes. | #19 |
| 22 | `apps/subscriptions/permissions.py` | `HasActiveSubscription`. | #21 |
| 23 | `apps/subscriptions/services/*` | Altas, pagos, extensiones, configuración, expiración. | #19–#22 |
| 24 | `apps/subscriptions/selectors.py` | Consultas y agregados admin. | #19 |
| 25 | `apps/subscriptions/serializers.py`, `admin_serializers.py` | Recursos y validación. | #19, #23 |
| 26 | `apps/subscriptions/views_user.py`, `views_admin.py`, `views_config.py`, `views_dashboard.py` | Endpoints. | #24, #25 |
| 27 | `apps/subscriptions/urls.py`, `admin_urls.py` | Rutas. | #26 |
| 28 | `apps/subscriptions/throttles.py` | Límites. | #26 |
| 29 | `apps/subscriptions/management/commands/*` | Expiración, reconciliación, backfill `pending`, bootstrap D-01, purga. | #23 |
| 30 | `apps/subscriptions/migrations/0001_initial.py` | Generada por `makemigrations` (no ahora). | #19 |

### 12.4 Backend — permisos financieros

Sustituir `permission_classes = [IsActiveAccount]` por `[HasActiveSubscription]` en:

| # | Archivo | Vistas | Nota |
| --- | --- | --- | --- |
| 31 | `Backend/apps/categories/views.py` | ListCreate, Detail | 2 clases. |
| 32 | `Backend/apps/movements/views.py` | ListCreate, Detail | 2 clases. |
| 33 | `Backend/apps/budgets/views.py` | ListCreate, Detail | 2 clases. |
| 34 | `Backend/apps/savings/views.py` | Goals, detalle, contribuciones, fondo, aportes, retiros, movimientos | 8 clases; el archivo más sensible. |
| 35 | `Backend/apps/analytics/views.py` | Dashboard, reportes | 2 clases. |

**Orden:** primero crear y probar `HasActiveSubscription` con un endpoint de prueba; luego migrar las 16 clases; ejecutar la suite de regresión; finalmente activar el flag. No cambiar la lógica interna de las vistas.

### 12.5 Backend — configuración, documentación y operación

| # | Archivo | Cambio | Nota |
| --- | --- | --- | --- |
| 36 | `Backend/.env.example` | Añadir variables de §11.12 sin valores reales. | No es secreto. |
| 37 | `Backend/requirements.txt` | **Sin cambios** si se confirma que no se añaden paquetes. | Si se añade Redis/OpenAPI, actualizar aquí. |
| 38 | `Backend/README.md` | Actualizar estado real, endpoints y comandos; corregir SQLite/fases. | Después de implementar. |
| 39 | `Backend/gunicorn.conf.py` | Solo si se configura Redis/ajusta workers. | No obligatorio. |
| 40 | `docs/backend/database-design.md` | Añadir tablas/campos nuevos y corregir D1/D7/D8. | Documentación; no editar en este encargo. |
| 41 | `docs/backend/api-contract.md` | Añadir endpoints/errores; corregir OpenAPI (D3). | Documentación. |
| 42 | `docs/backend/business-rules.md` | Añadir reglas de suscripción; corregir retiros (D2). | Documentación. |
| 43 | `docs/backend/backend-architecture.md` | Añadir app subscriptions, permisos y fases. | Documentación. |

### 12.6 Frontend

| # | Archivo | Cambio | Depende de | Riesgo |
| --- | --- | --- | --- | --- |
| 44 | `Frontend/src/services/api.js` | `ApiError` con código; callback de acceso denegado; no reintentar 403; reauth/idempotencia; limpieza de sesión. | Backend API | Alto |
| 45 | `Frontend/src/context/AuthContext.jsx` | `accessState`, `subscription`, `isAdmin`, `mustChangePassword`; refresh periódico/en foco; redirección por estado. | #44 | Alto |
| 46 | `Frontend/src/context/authContextInstance.js` | Ajustar solo si cambia la forma del contexto. | #45 | Bajo |
| 47 | `Frontend/src/components/ProtectedRoute.jsx` | Guardias `RequireAuth`, `RequirePasswordChanged`, `RequireActiveSubscription`, `RequireAdmin`; conservar `from`. | #45 | Alto |
| 48 | `Frontend/src/App.jsx` | Rutas nuevas (`/suscripcion`, `/cuenta`, `/administracion/...`, reset); providers. | #45, #47 | Alto |
| 49 | `Frontend/src/layouts/MainLayout.jsx` | Mostrar banner/estado; adaptar navegación; no montar finanzas si no activo. | #45 | Medio |
| 50 | `Frontend/src/components/Sidebar.jsx` | Badge de suscripción; enlace admin condicional; ocultar finanzas si no activo. | #45 | Medio |
| 51 | `Frontend/src/components/LoginForm.jsx` | Redirección por `access_state`; enlace real a recuperación; mensajes. | #45 | Medio |
| 52 | `Frontend/src/components/RegisterForm.jsx` | Tras registro ir a `/suscripcion`; checkbox de términos existente. | #45 | Medio |
| 53 | `Frontend/src/pages/Login.jsx` | Composición/estado de recuperación. | #51 | Bajo |
| 54 | `Frontend/src/pages/Registro.jsx` | Composición/estado posterior al registro. | #52 | Bajo |
| 55 | `Frontend/src/pages/Ajustes.jsx` | Reemplazar placeholder por perfil/seguridad/suscripción/pagos. | #45 | Alto |
| 56 | `Frontend/src/index.css` | Estilos de paywall, badges, admin, modales; reutilizar variables. | — | Bajo |
| 57 | `Frontend/vercel.json` | **Sin cambios** para rutas SPA; opcional añadir cabeceras de seguridad (CSP/Referrer-Policy) si se validan. | — | Bajo |
| 58 | `Frontend/package.json` | **Sin cambios** si no se añaden dependencias. | — | Bajo |

### 12.7 Reglas de edición

- No cambiar nombres de campos existentes ni cálculos financieros.
- No reordenar rutas existentes; añadir las nuevas al final o en un include separado.
- No tocar migraciones antiguas; crear nuevas.
- No cambiar el contrato de error existente; solo añadir códigos.
- No cambiar el nombre `access` del token en la misma versión; añadir `access_state`.
- Los cambios de frontend deben tolerar respuestas sin campos nuevos (despliegue escalonado).
- Cada bloque debe pasar `check`, pruebas y build antes del siguiente.

<a id="13-archivos-nuevos"></a>
## 13. Archivos nuevos

> Ninguno de estos archivos se creó en este análisis. La lista es el plan de implementación; las migraciones se generarán con `makemigrations` en la fase correspondiente, no se escribirán a mano salvo datos/constraints especiales.

### 13.1 Backend — app `subscriptions`

```text
Backend/apps/subscriptions/
├── __init__.py
├── apps.py
├── models.py
├── managers.py
├── periods.py
├── access.py
├── permissions.py
├── selectors.py
├── serializers.py
├── admin_serializers.py
├── views_user.py
├── views_admin.py
├── views_config.py
├── views_dashboard.py
├── urls.py
├── admin_urls.py
├── throttles.py
├── services/
│   ├── __init__.py
│   ├── subscriptions.py
│   ├── payments.py
│   ├── extensions.py
│   ├── configuration.py
│   ├── expiration.py
│   ├── backfill.py
│   └── bootstrap.py
├── management/
│   ├── __init__.py
│   └── commands/
│       ├── __init__.py
│       ├── expire_subscriptions.py
│       ├── reconcile_subscriptions.py
│       ├── backfill_subscriptions.py
│       ├── bootstrap_existing_accounts.py
│       └── purge_password_reset_tokens.py
├── migrations/
│   └── __init__.py
└── tests/
    ├── __init__.py
    ├── factories.py
    ├── test_models.py
    ├── test_periods.py
    ├── test_access.py
    ├── test_permissions.py
    ├── test_registration_onboarding.py
    ├── test_payments_user.py
    ├── test_payments_admin.py
    ├── test_extensions.py
    ├── test_suspension.py
    ├── test_expiration.py
    ├── test_configuration_price.py
    ├── test_admin_dashboard.py
    ├── test_admin_users.py
    ├── test_password_reset.py
    ├── test_bootstrap_existing_accounts.py
    ├── test_idempotency_concurrency.py
    ├── test_security.py
    ├── test_separation.py
    └── test_urls_permissions.py
```

| Archivo | Responsabilidad |
| --- | --- |
| `models.py` | `SubscriptionPlan`, `SubscriptionConfiguration`, `Subscription`, `SubscriptionPayment`, `SubscriptionExtension`, `SubscriptionEvent`; constraints e índices. |
| `managers.py` | `SubscriptionConfiguration.load()` singleton; querysets `active()`, `pending()`, `coverage_expired()`. |
| `periods.py` | `period_end`, `next_anchor`, `add_months_clamped`, `calculate_period`; sin consultas. |
| `access.py` | `AccessState` dataclass, `evaluate_access`, `raise_access_denied`, mensajes seguros. |
| `permissions.py` | `HasActiveSubscription`; respeta flag de transición. |
| `selectors.py` | Listados admin con `select_related`, filtros whitelist, agregados del dashboard, pagos por usuario, auditoría. |
| `serializers.py` | Recursos de usuario, pago, evento; validación de campos de solo lectura. |
| `admin_serializers.py` | Entradas/salidas admin, validación de importes, motivos, fechas, roles. |
| `views_user.py` | `/subscriptions/me/`, pagos y eventos propios. |
| `views_admin.py` | Suscripciones, pagos, suspensión, extensión, anulación. |
| `views_config.py` | Configuración singleton y planes/precio. |
| `views_dashboard.py` | Dashboard admin con métricas reales. |
| `urls.py` | Rutas de usuario bajo `/subscriptions/`. |
| `admin_urls.py` | Rutas bajo `/admin/`. |
| `throttles.py` | Reporte de pago y mutaciones admin. |
| `services/subscriptions.py` | Alta, suspensión, reactivación, cancelación, transiciones de estado. |
| `services/payments.py` | Reporte, creación manual, aprobación, rechazo, anulación, recálculo. |
| `services/extensions.py` | Validación y aplicación de extensiones. |
| `services/configuration.py` | Plan activo, cambio de precio, configuración. |
| `services/expiration.py` | Expiración lógica, eventos idempotentes. |
| `services/backfill.py` | Backfill de todos los usuarios existentes a `pending`, lotes, reporte; no modifica datos personales. |
| `services/bootstrap.py` | Inicialización D-01: validación del manifiesto, bloqueo de suscripciones, pago aprobado con `bootstrap_key`, cobertura, eventos, auditoría y verificación idempotente. |
| `expire_subscriptions.py` | Comando diario; `--dry-run`, lote. |
| `reconcile_subscriptions.py` | Compara cobertura/estado con pagos+extensiones; `--apply`. |
| `backfill_subscriptions.py` | `--mode=pending`, `--batch-size`, `--dry-run`; no existe `legacy-active`. |
| `bootstrap_existing_accounts.py` | Comando único `--manifest`, `--actor-email`, `--activation-date`, `--dry-run`/`--apply`; exactamente dos cuentas. |
| `purge_password_reset_tokens.py` | Purga tokens vencidos > retención. |
| `factories.py` | Helpers de usuarios/suscripciones/pagos sin `factory_boy`. |

### 13.2 Backend — usuarios, autenticación y auditoría

| Archivo | Responsabilidad |
| --- | --- |
| `Backend/apps/users/password_reset.py` | Generación HMAC del token, hash, validación, emisión, consumo transaccional, invalidación. |
| `Backend/apps/users/reauth.py` | Token firmado de reautenticación, TTL, validación de huella de contraseña. |
| `Backend/apps/users/admin_serializers.py` | Recursos/entradas de administración de usuarios, roles, resets. |
| `Backend/apps/users/admin_services.py` | Crear usuario invitado/temporal, editar, desactivar/reactivar, reset, rol, auditoría. |
| `Backend/apps/users/admin_views.py` | Endpoints `/api/v1/admin/users/...`. |
| `Backend/apps/users/admin_urls.py` | Rutas admin de usuarios. |
| `Backend/apps/users/tests/test_password_reset.py` | Casos T-01..T-13. |
| `Backend/apps/users/tests/test_reauth.py` | Reauth, expiración, cambio de contraseña. |
| `Backend/apps/users/tests/test_admin_users.py` | Casos AD-01..AD-26. |
| `Backend/apps/subscriptions/tests/test_bootstrap_existing_accounts.py` | Casos BO-01..BO-13: dry-run, dos pagos, idempotencia, concurrencia, rollback, manifiesto inválido, datos personales intactos, fechas y auditoría. |
| `Backend/apps/common/audit.py` | `record_admin_audit`, redacción, IP/request_id. |
| `Backend/apps/common/tests/test_audit.py` | Inmutabilidad, redacción, una entrada por operación/objetivo y, en D-01, una por cuenta. |
| `Backend/apps/common/tests/test_idempotency_subscriptions.py` | Nuevas operaciones, secretos, conflictos. |

### 13.3 Migraciones (generadas, no ahora)

| Archivo | Contenido |
| --- | --- |
| `Backend/apps/common/migrations/000X_adminauditlog.py` | Tabla de auditoría. |
| `Backend/apps/common/migrations/000X_alter_idempotency_operation.py` | Choices/constraint. |
| `Backend/apps/subscriptions/migrations/0001_initial.py` | Tablas, constraints, índices, incluido `subscriptions_bootstrap_key_uniq`. |
| `Backend/apps/subscriptions/migrations/0002_seed_plan_config.py` | Plan 10.000 COP y configuración vacía (o comando). |
| `Backend/apps/users/migrations/000X_user_security_fields.py` | Campos nuevos. |
| `Backend/apps/users/migrations/000X_passwordresettoken.py` | Token de reset. |
| `Backend/apps/users/migrations/000X_terms_constraint_v2.py` | Reemplazo de constraint. |

Los números exactos dependen del estado de migraciones al implementar. No se crearon.

### 13.4 Frontend — servicios, contexto y guardias

| Archivo | Responsabilidad |
| --- | --- |
| `Frontend/src/services/subscriptions.js` | `getMySubscription`, `reportPayment`, `getMyPayments`, `getMyEvents`, `acceptTerms`. |
| `Frontend/src/services/admin.js` | Dashboard, usuarios, suscripciones, pagos, configuración, auditoría, reauth. |
| `Frontend/src/context/SubscriptionContext.jsx` | Estado de suscripción, refresco, reporte de pago. |
| `Frontend/src/context/subscriptionContextInstance.js` | Instancia para Fast Refresh (patrón existente). |
| `Frontend/src/hooks/useSubscription.js` | Hook de consumo. |
| `Frontend/src/hooks/useAccess.js` | Hook de estado/guardias si no vive en AuthContext. |
| `Frontend/src/components/access/SubscriptionStatusPage.jsx` | Pantallas pending/expired/suspended/canceled. |
| `Frontend/src/components/access/PaymentInstructionsCard.jsx` | Nequi/efectivo, monto, soporte; estado no configurado. |
| `Frontend/src/components/access/PaymentReportModal.jsx` | Formulario, idempotencia, confirmación. |
| `Frontend/src/components/access/SubscriptionCard.jsx` | Estado, cobertura, días, CTA. |
| `Frontend/src/components/access/ExpirationBanner.jsx` | Aviso ≤7 días. |
| `Frontend/src/components/access/SecretRevealModal.jsx` | Token/contraseña temporal una vez, copiar, confirmar guardado. |
| `Frontend/src/components/access/ReauthModal.jsx` | Contraseña admin, token en memoria. |
| `Frontend/src/components/access/ReasonModal.jsx` | Motivo obligatorio para acciones sensibles. |
| `Frontend/src/components/access/StatusBadge.jsx` | Badges de cuenta/suscripción/pago. |
| `Frontend/src/components/access/RequireAdmin.jsx` | Guardia admin (o dentro de ProtectedRoute). |

### 13.5 Frontend — páginas de usuario

| Archivo | Responsabilidad |
| --- | --- |
| `Frontend/src/pages/Suscripcion.jsx` | Estado, instrucciones, CTA, historial resumido. |
| `Frontend/src/pages/SuscripcionPagos.jsx` | Historial de pagos y eventos. |
| `Frontend/src/pages/CambiarPassword.jsx` | Cambio forzado/voluntario. |
| `Frontend/src/pages/AceptarTerminos.jsx` | Términos para invitados. |
| `Frontend/src/pages/RecuperarPassword.jsx` | Solicitud pública. |
| `Frontend/src/pages/RestablecerPassword.jsx` | Token en fragmento + nueva contraseña. |
| `Frontend/src/pages/NotFound.jsx` | 404. |
| `Frontend/src/components/ErrorBoundary.jsx` | Errores de UI con `request_id` (opcional). |

### 13.6 Frontend — administración

```text
Frontend/src/
├── layouts/AdminLayout.jsx
├── pages/admin/
│   ├── AdminDashboard.jsx
│   ├── AdminUsers.jsx
│   ├── AdminUserCreate.jsx
│   ├── AdminUserDetail.jsx
│   ├── AdminSubscriptions.jsx
│   ├── AdminPayments.jsx
│   ├── AdminConfiguration.jsx
│   └── AdminAudit.jsx
└── components/admin/
    ├── AdminStatCard.jsx
    ├── AdminUserTable.jsx
    ├── AdminPaymentTable.jsx
    ├── PaymentDetailDrawer.jsx
    ├── SubscriptionDetailPanel.jsx
    ├── UserSearchSelect.jsx
    ├── AuditDiff.jsx
    └── PriceChangeForm.jsx
```

| Archivo | Responsabilidad |
| --- | --- |
| `AdminLayout.jsx` | Navegación admin, alertas de configuración, reauth global, salida. |
| `AdminDashboard.jsx` | Métricas reales, tooltips de definición, listas recientes. |
| `AdminUsers.jsx` | Búsqueda, filtros, paginación, acciones rápidas. |
| `AdminUserCreate.jsx` | Formulario y modal de credencial única. |
| `AdminUserDetail.jsx` | Cuenta, suscripción, pagos, auditoría, acciones. |
| `AdminSubscriptions.jsx` | Lista/filtros, suspender/reactivar/extender. |
| `AdminPayments.jsx` | Cola, detalle, crear/aprobar/rechazar/anular. |
| `AdminConfiguration.jsx` | Nequi/efectivo, precio, historial. |
| `AdminAudit.jsx` | Auditoría global solo superusuario. |
| `AdminStatCard.jsx` | Tarjeta con definición y fecha. |
| `AdminUserTable.jsx` | Tabla accesible y responsive. |
| `AdminPaymentTable.jsx` | Cola con badges y acciones. |
| `PaymentDetailDrawer.jsx` | Detalle sin datos personales. |
| `SubscriptionDetailPanel.jsx` | Cobertura, suspensión, extensión. |
| `UserSearchSelect.jsx` | Búsqueda de usuario por email/nombre. |
| `AuditDiff.jsx` | `before/after` redactado. |
| `PriceChangeForm.jsx` | Importe/motivo/reauth. |

### 13.7 Archivos que NO se deben crear

- No crear un modelo `Password` ni almacenar contraseñas.
- No crear `SubscriptionReceipt`/archivos en el MVP.
- No crear `SubscriptionMovement` ni vincular pagos a `Movement`.
- No crear endpoints de edición/borrado de pagos, eventos o auditoría.
- No crear endpoint ni pantalla para el bootstrap D-01; es un comando de consola con manifiesto.
- No crear un modelo de “gracia automática” ni un job que regale días.
- No duplicar la lógica de periodos en frontend como autoridad; solo previsualización.
- No crear una segunda app de usuarios ni mezclar suscripciones con `users`.

<a id="14-dependencias-riesgos-y-decisiones"></a>
## 14. Dependencias, riesgos y decisiones

### 14.1 Dependencias de producto

| Dependencia | Estado | Impacto si falta |
| --- | --- | --- |
| Precio mensual confirmado en 10.000 COP | Documentado; el propietario debe confirmarlo antes de producción | El plan inicial y la UI mostrarían un precio incorrecto. |
| Datos reales de Nequi (número y titular) | **No disponibles**; no se inventan | `configured=false`; los usuarios no pueden pagar por Nequi. |
| Instrucciones de efectivo y contacto de soporte | **No disponibles** | Los usuarios no saben dónde pagar; se requiere configuración admin. |
| Proceso manual de verificación de pagos | Definido a alto nivel; falta responsable/SLA | Pagos pendientes sin aprobar; mala experiencia. |
| Política de comunicación de suspensión/vencimiento | Pendiente | Mensajes inconsistentes o reclamos. |
| Términos y política de privacidad | No verificados en el repositorio | Riesgo legal al mostrar aceptación. |
| Retención de datos/auditoría | Pendiente | Riesgo de privacidad/almacenamiento. |
| Inicialización D-01 de las dos cuentas existentes | Aprobada; pendiente inventario real, manifiesto y ejecución | Si se omite, las cuentas quedarían `pending` y sin finanzas al activar el flag. |
| Confirmación del pago real de las dos cuentas | Pendiente de confirmación operativa del propietario | No se inventa un pago; sin pago real la cuenta no se inicializa. |

### 14.2 Dependencias técnicas

| Dependencia | Estado | Nota |
| --- | --- | --- |
| PostgreSQL 15+ | Documentado; Supabase | No verificado desde este entorno. |
| Django 5.2 / DRF 3.18 / SimpleJWT 5.5 | Instalado | No se añaden paquetes. |
| Migraciones actuales aplicadas | No verificable | Requiere `showmigrations` en el entorno real. |
| Backup/restore de Supabase | No verificable | Bloqueante para DDL. |
| Render env y cron | No verificable | Requiere acceso del propietario. |
| Vercel rewrite `/api/*` | Verificado en `vercel.json` | Same-origin en producción; cookies por validar. |
| Correo electrónico | **No configurado** | Reset público queda en modo manual; se puede añadir SMTP. |
| Redis/caché compartida | **No configurado** | Throttles por proceso; riesgo al escalar workers. |
| Django admin | Instalado en `/admin/` | Sin auditoría; se recomienda deshabilitar en prod. |
| Framework de tests frontend | **No instalado** | UAT manual; añadir Playwright es una decisión aparte. |
| OpenAPI | **No existe** | El contrato es Markdown; no hay esquema generado. |

### 14.3 Riesgos

| # | Riesgo | Prob. | Impacto | Mitigación | Residual |
| --- | --- | --- | --- | --- | --- |
| R1 | Inicialización D-01 omitida o fallida; las dos cuentas quedan sin finanzas al activar | Baja | Alto | Dry-run, inventario exacto, transacción atómica, verificación y flag off hasta confirmar. | Bajo |
| R2 | Duplicar el pago inicial por reintento/concurrencia | Baja | Alto | `bootstrap_key` único, transacción, pruebas BO-03/BO-04/MG-11. | Bajo |
| R3 | Doble aprobación/cobro por carrera | Baja | Alto | `select_for_update`, constraints, idempotencia, pruebas. | Bajo |
| R4 | Cobertura incorrecta en 29/30/31 | Media | Alto | Algoritmo único, pruebas exhaustivas, revisión. | Bajo |
| R5 | Suspensión no bloquea token vigente | Baja | Alto | Permission consulta BD; prueba explícita. | Bajo |
| R6 | Admin lee/cambia contraseña | Baja | Crítico | Sin endpoint/campo; hash; auditoría; pruebas. | Bajo |
| R7 | Token de reset reutilizado/filtrado | Media | Alto | Hash HMAC, TTL, un uso, invalidación, no logs. | Bajo |
| R8 | Secretos en idempotencia/auditoría | Media | Alto | Redacción, pruebas, revisión. | Bajo |
| R9 | Pagos de suscripción contaminan finanzas | Baja | Crítico | Sin FK, sin servicios financieros, pruebas de separación. | Bajo |
| R10 | Admin ve finanzas personales | Media | Alto | Serializers admin limitados, pruebas, mínimo privilegio. | Bajo |
| R11 | Django admin sin auditoría | Alta | Alto | Deshabilitar/restringir; no usar para suscripciones. | Medio |
| R12 | Migración bloquea tablas | Media | Medio | Lotes, `lock_timeout`, ventana, backup. | Bajo |
| R13 | Pooler Supabase incompatible con DDL | Media | Medio | Conexión directa/sesión; probar en staging. | Bajo |
| R14 | Frontend viejo tras enforcement | Media | Medio | Despliegue escalonado; flag; comunicación. | Bajo |
| R15 | Throttles LocMem con varios workers | Media | Medio | Redis o un worker; monitoreo. | Medio |
| R16 | Sin correo, usuarios no reciben reset | Alta | Medio | Entrega manual admin; documentar; opción SMTP. | Medio |
| R17 | Fechas de pago declaradas mal | Media | Bajo | No deciden vigencia; revisión admin. | Bajo |
| R18 | Referencia duplicada falso positivo | Baja | Bajo | Permitir sin referencia + nota; auditoría. | Bajo |
| R19 | Extensión negativa mal usada | Baja | Medio | Límites, motivo, auditoría, no dejar fin antes de hoy. | Bajo |
| R20 | Anulación deja cobertura incoherente | Baja | Alto | Solo último pago, sin extensión posterior, recálculo, pruebas. | Bajo |
| R21 | Cambio de precio concurrente | Baja | Medio | Constraint parcial único, transacción. | Bajo |
| R22 | Admin se queda sin superusuario | Baja | Alto | Guardia `last_superuser`. | Bajo |
| R23 | Correo cambiado por admin facilita takeover | Media | Alto | Deshabilitado por defecto; si se habilita, reauth+superuser+auditoría. | Medio |
| R24 | Fuga por logs/errores | Media | Alto | Sin bodies, `request_id`, handler, revisión. | Bajo |
| R25 | Requisitos legales de facturación | Media | Alto | Fuera de alcance; consultar; no prometer factura. | Medio |
| R26 | Dependencia de una sola persona para aprobar pagos | Alta | Medio | Procedimiento, backup de admin, SLA. | Medio |
| R27 | Cifras del dashboard mal definidas | Media | Medio | Definiciones §7.3, pruebas, tooltips. | Bajo |
| R28 | Datos de prueba en producción | Baja | Alto | Prohibido; smoke no destructivo; estados pending/suspended en staging. | Bajo |
| R29 | Manifiesto D-01 incorrecto (UUID/email/método) | Media | Alto | Validación estricta, dry-run, confirmación del propietario, aborto sin escrituras. | Bajo |
| R30 | Conceder acceso gratuito por rol al confundir panel admin con finanzas | Baja | Alto | `HasActiveSubscription` sin bypass; pruebas BO-08; panel admin separado. | Bajo |

### 14.4 Decisiones de implementación

| Decisión | Estado | Tema |
| --- | --- | --- |
| D-01 | **Aprobada** (2026-12-10) | Inicialización de las dos cuentas existentes con pago aprobado, sin acceso gratuito. |
| D-02–D-16 | Pendientes | Cambio de correo, roles, extensiones, suspensión, Redis, correo, privacidad y demás puntos de §14.4. |

Las decisiones pendientes bloquean la implementación o el despliegue; se recomienda una respuesta explícita por cada una.

#### D-01. Aprobada — Inicialización de las dos cuentas existentes

**Estado:** aprobada por el propietario (registro: 2026-12-10). Reemplaza la pregunta anterior “modo A o B”. No se ejecutó.

**Política general:** opción A. Todos los usuarios existentes reciben `Subscription(status=pending)` en el backfill, incluidos staff/superusuarios. No hay acceso financiero hasta que exista un pago aprobado; no hay `legacy-active`, periodo de gracia ni acceso gratuito por ser propietario o administrador.

**Excepción única:** el propietario declara que hoy existen exactamente dos cuentas: la suya y la de un amigo. Ambas reciben una suscripción inicial activa mediante el registro administrativo de un pago aprobado de **10.000 COP**. La operación es explícita, transaccional, idempotente y verificable; se detalla en §11.3.

**Reglas vinculantes:**

1. No se crean cuentas nuevas ni se duplican las existentes.
2. No se modifican los UUID ni los datos personales (email, nombre, contraseña, `is_active`, `date_joined`).
3. Se registra exactamente un pago inicial aprobado por cuenta, con método real `nequi` o `cash`, referencia/nota opcionales y `bootstrap_key="d01:<user_uuid>"` único.
4. El primer periodo empieza en la fecha oficial de activación del módulo, en America/Bogota; el primer vencimiento se calcula con las reglas de meses calendario de §6.4 (29/30/31 incluidos).
5. La operación queda en `AdminAuditLog` (una entrada `bootstrap_payment_registered` por cuenta) y en `SubscriptionEvent` (`payment_approved` y `subscription_activated`), con actor, motivo y fecha de activación.
6. El pago no crea `Movement` ni afecta dashboard, presupuestos, metas, fondo o reportes personales.
7. No se concede acceso gratuito al propietario ni a ningún administrador: el panel `/api/v1/admin/` usa permisos administrativos independientes, pero las funcionalidades financieras personales siguen sujetas a `HasActiveSubscription`. Un superusuario con acceso directo a la base o a Django admin podría alterar datos; por eso producción debe deshabilitar o restringir Django admin y tratar Render/Supabase como frontera de confianza (ver §8.4).
8. El bootstrap exige que el pago real ya se haya recibido por ambas cuentas. Si falta uno, no se ejecuta y ambas permanecen `pending`; no se inventa el pago.
9. La ejecución es atómica para las dos cuentas; si falla una, no se confirma ninguna. Reintentos y ejecuciones concurrentes no duplican pagos gracias a la transacción y a `subscriptions_bootstrap_key_uniq`.
10. Después del despliegue se verifica que ambas cuentas inician sesión y acceden a sus finanzas, que cada una tiene un solo pago inicial, que la cobertura/auditoría son correctas y que los datos personales y financieros no cambiaron.

**Datos operativos aún no disponibles:** UUID y emails reales, método real de cada pago, referencia/nota opcional y fecha oficial de activación. No se inventan; se capturan en el manifiesto seguro de §11.3 y se confirman antes de ejecutar. La lista de decisiones pendientes sigue en D-02 a D-16.

#### D-02. Cambio de correo por administración

- La documentación actual lo excluye del MVP.
- **Recomendación:** mantenerlo deshabilitado en el MVP; si se necesita, solo superusuario + reauth + auditoría + revocación de sesiones.
- **Pregunta:** ¿se permite editar email? ¿Quién?

#### D-03. Rol administrativo y Django admin

- **Recomendación:** `is_staff` para API admin, `is_superuser` para roles/auditoría global; deshabilitar Django admin en producción.
- **Pregunta:** ¿se acepta deshabilitar `/admin/` o se requiere para operación? Si se requiere, ¿quién tiene acceso y con qué 2FA?

#### D-04. Extensiones negativas

- El diseño permite -365..-1 para corregir, con motivo y auditoría.
- **Alternativa:** solo extensiones positivas; las correcciones se hacen anulando pago (más rígido).
- **Pregunta:** ¿se permiten ajustes negativos? ¿Con qué límite?

#### D-05. Suspensión y revocación de sesiones

- El diseño revoca refresh tokens al suspender, pero mantiene el login permitido; el access vigente queda bloqueado por permission.
- **Pregunta:** ¿se acepta que el usuario deba iniciar sesión de nuevo tras una suspensión para ver el mensaje? (Recomendado: sí.)

#### D-06. Pago mientras suspendido

- El diseño **no** permite reportar pagos desde la UI/API de usuario mientras está suspendido; el admin puede registrar uno, pero no levanta la suspensión.
- **Alternativa:** permitir reportar y mantener suspensión.
- **Pregunta:** ¿se permite reportar pago suspendido?

#### D-07. Redis / throttles

- Sin Redis, los throttles no se comparten entre workers.
- **Pregunta:** ¿se añade Redis (coste/operación) o se mantiene un worker y se acepta el riesgo?

#### D-08. Correo electrónico

- Sin proveedor, el reset público no puede entregar el token; el admin lo entrega manualmente.
- **Pregunta:** ¿se configura SMTP/proveedor? ¿Quién administra los correos?

#### D-09. Datos en el panel admin

- El diseño no muestra movimientos, presupuestos, metas, fondo ni reportes personales.
- **Pregunta:** ¿se confirma esa restricción de privacidad? Si se requiere soporte financiero, debe ser otro rol/auditoría y una decisión explícita.

#### D-10. Cancelación administrativa de suscripción

- El diseño no incluye un endpoint de cancelación admin; solo suspensión y cancelación por anonimización.
- **Pregunta:** ¿se necesita cancelar una suscripción sin cerrar la cuenta? Si sí, definir efecto y reversibilidad.

#### D-11. Precio y vigencia

- El diseño asume 10.000 COP, sin IVA, sin prorrateo, sin devoluciones, cambio inmediato para pagos nuevos.
- **Preguntas:** ¿el precio incluye impuestos? ¿Se requiere factura? ¿Se permite precio anual o múltiples planes? (El diseño dice no.)

#### D-12. Retención de datos

- **Pregunta:** ¿cuánto tiempo se conservan pagos, eventos, auditoría y tokens vencidos? Se propone 2 años para pagos/auditoría y 30 días para tokens vencidos.

#### D-13. Responsable de aprobar pagos

- **Pregunta:** ¿quién(es) aprueban pagos, en qué horario y con qué SLA? ¿Se necesita más de un admin?

#### D-14. Aceptación de términos y privacidad

- **Pregunta:** ¿los textos legales existen y están aprobados? El diseño solo registra la aceptación, no redacta términos.

#### D-15. Comunicación a usuarios

- **Pregunta:** ¿se avisa por correo/WhatsApp? No hay canal configurado; no se inventa.

#### D-16. Configuración mínima de métodos

- El diseño exige Nequi (número + titular) y al menos instrucciones de efectivo/generales para `configured=true`.
- **Alternativa:** permitir solo uno de los dos métodos y validar por método; reduce fricción si el negocio solo usa Nequi.
- **Pregunta:** ¿se exigen ambos métodos o basta uno? Si basta uno, se ajusta `configured` y la validación de `method` en el reporte.

### 14.5 Supuestos explícitos

1. Un solo plan mensual; no upgrades, downgrades ni múltiples suscripciones.
2. Una suscripción por usuario; no suscripciones familiares/empresa.
3. Moneda COP; no se admiten otras.
4. Sin pasarela de pago; verificación manual.
5. Sin comprobantes de archivo; solo referencia/nota.
6. Sin reembolsos automáticos; anulación es corrección administrativa.
7. Sin prorrateo ni créditos por días no usados.
8. Sin periodo de prueba ni gracia automática.
9. Zona horaria America/Bogota para fechas de negocio.
10. El frontend se sirve con rewrite same-origin a `/api/*`.
11. Los pagos de suscripción no son finanzas personales.
12. El administrador no lee contraseñas ni finanzas personales.
13. `is_staff`/`is_superuser` siguen siendo los roles técnicos; no se crea un modelo de roles complejo.
14. No se implementa 2FA en este módulo; se recomienda para admin en el futuro.
15. No se implementa facturación electrónica.
16. No se implementa correo transaccional salvo decisión D-08.
17. No se implementa Redis salvo decisión D-07.
18. Las cifras de producción no son verificables desde el repositorio.
19. La suite de 205 pruebas no se ejecutó en este análisis.
20. No hay datos reales de Nequi/efectivo en el repositorio; se configuran por admin.
21. D-01 supone exactamente dos cuentas existentes y que el pago real de 10.000 COP de cada una ya se recibió. Si alguna condición no se cumple, no se ejecuta el bootstrap.

<a id="15-plan-de-implementación-por-fases"></a>
## 15. Plan de implementación por fases

> Estimaciones indicativas para **un desarrollador full-stack** con apoyo de producto/operación. No incluyen tiempo de aprobación legal ni de provisión de infraestructura. No se ejecutó ninguna fase.

| Fase | Objetivo | Entregables | Depende de | Salida (gate) | Estimación |
| --- | --- | --- | --- | --- | --- |
| 0 | Decisiones y preparación | D-02..D-16 resueltas; D-01 aprobada; inventario real de las dos cuentas y manifiesto validado; backup/restore probado; plan de comunicación | — | GO/NO-GO firmado | 2–3 días |
| 1 | Esquema y fundamentos | Settings, auditoría, idempotencia, campos de usuario, token de reset, modelos de suscripción, migraciones, plan inicial/config vacía | Fase 0 | `migrate` en vacío/staging; constraints probadas | 4–6 días |
| 2 | Dominio | `periods`, `access`, servicios de suscripción/pagos/extensiones/expiración, backfill y bootstrap D-01; pruebas unitarias | Fase 1 | Pruebas de fechas/estados/extensiones/bootstrap verdes | 5–7 días |
| 3 | API de usuario y autenticación | Registro con suscripción, login/refresh con estado, reset/reauth/términos, `/subscriptions/me/`, pagos/eventos, cambio forzado | Fase 2 | Contrato §7 y pruebas de permisos de usuario | 5–7 días |
| 4 | API administrativa | Usuarios, suscripciones, pagos, configuración/precio, dashboard, auditoría; reauth; idempotencia | Fase 2 | CRUD admin, aprobación atómica, métricas reales | 6–8 días |
| 5 | Activación de permisos | `HasActiveSubscription` en 16 vistas; test de URLconf; regresión financiera; flag off | Fases 2–4 | 205 pruebas + nuevas; flag listo | 2–3 días |
| 6 | Frontend de usuario | Cliente API, AuthContext, guardias, paywall, settings, pagos, reset, contraseña forzada | Fase 3 | UAT de flujos §9.4 | 6–8 días |
| 7 | Frontend admin | Layout, dashboard, usuarios, suscripciones, pagos, configuración, auditoría | Fase 4 | UAT admin; reauth; secretos una vez | 7–9 días |
| 8 | Migración y despliegue | Release 1, backfill, configuración, bootstrap D-01 de las dos cuentas, release 2, smoke no destructivo, monitoreo, rollback probado | Fases 5–7; D-01 aprobada | Producción estable 48 h | 4–6 días |
| 9 | Endurecimiento | Eliminar flag temporal; decidir Redis/correo; actualizar docs/README; revisión de seguridad | Fase 8 | Deuda documentada/resuelta | 2–4 días |

**Total indicativo:** 8–10 semanas. Puede reducirse con dos desarrolladores en paralelo (backend/frontend) después de la fase 2, pero la migración y la activación siguen siendo secuenciales.

### 15.1 Hitos y dependencias críticas

```mermaid
gantt
    title Plan indicativo (semanas)
    dateFormat  YYYY-MM-DD
    axisFormat  %m-%d
    section Descubrimiento
    Decisiones / backup           :a1, 2027-01-04, 5d
    section Backend
    Esquema y fundamentos         :a2, after a1, 7d
    Dominio y pruebas             :a3, after a2, 10d
    API usuario                   :a4, after a3, 8d
    API admin                     :a5, after a3, 10d
    Permisos y regresión          :a6, after a5, 4d
    section Frontend
    UI usuario                    :a7, after a4, 10d
    UI admin                      :a8, after a5, 12d
    section Despliegue
    Migración / release 1         :a9, after a6, 6d
    Activación / release 2        :a10, after a7, 2d
    Monitoreo / cierre           :a11, after a10, 5d
```

Las fechas son ilustrativas; no comprometen un calendario. La ruta crítica es: decisiones → esquema → dominio → API admin → permisos → migración → activación.

### 15.2 Reglas de avance

- No se empieza la fase 1 sin D-03, D-07, D-08 y D-09 resueltas (o aceptadas explícitamente como riesgos). D-01 ya está aprobada.
- No se activa el enforcement sin backfill verificado, bootstrap D-01 verificado y frontend desplegado.
- Cada fase termina con pruebas y revisión; no se acumulan cambios sin migraciones.
- La fase 5 puede desarrollarse con flag off, pero no se comunica “bloqueado” hasta la fase 8.
- Cualquier cambio de alcance (múltiples planes, pasarela, correo, facturación) se trata como fase separada, no se improvisa.

---

<a id="16-trazabilidad-supuestos-y-glosario"></a>
## 16. Trazabilidad, supuestos y glosario

### 16.1 Trazabilidad de requisitos

| Requisito del encargo | Dónde se resuelve |
| --- | --- |
| Análisis completo del proyecto y diagnóstico | §1; §2 |
| Especificación en español, sin implementar | Este documento; restricciones de cabecera |
| 10.000 COP/mes configurable centralmente | §4.5; §6.1; §7.11 |
| Registro público con acceso pendiente al primer pago | §5; §6.2; §7.4; §9.4 |
| Solo Nequi y efectivo; aprobación manual; referencia/nota opcional; sin comprobante obligatorio | §4.6; §4.7; §6.1; §6.3; §7.10 |
| Renovación mensual calendario, temprana/tardía, sin perder días, 29/30/31 | §6.4; §10.2-F |
| Sin gracia automática; extensiones manuales auditadas | §4.8; §6.5; §6.7; §8.10 |
| Suspensión independiente de expiración y `is_active`; login y mensaje; reactivación | §5.6; §6.6; §7.9; §9.4 |
| Contraseñas nunca en claro; admin no las lee; reset con token de un uso; cambio forzado; invalidación | §4.10; §6.8; §7.4; §8.5 |
| App `subscriptions` independiente; modelos y adicionales justificados | §3; §4; §13 |
| `HasActiveSubscription` para todos los endpoints financieros; admin seguro; frontend no autoridad; token vigente no evade suspensión | §8.2; §7.2; §10.2-C |
| Endpoints públicos vs. sin suscripción vs. financieros | §7.2; §7.4–§7.6 |
| API REST completa usuario/admin, códigos, validaciones, errores | §7 completo |
| Operaciones sensibles auditables, atómicas, concurrentes, idempotentes | §8.9; §8.10; §7.14 |
| Frontend: estados y panel admin con datos reales, sin perder datos | §9 completo |
| Seguridad: autorización, escalada, CSRF/CORS, JWT, contraseñas, rate limit, importes, idempotencia, transacciones, auditoría, privacidad, separación | §8 completo |
| Migración/despliegue Supabase seguro, backup, orden, compatibilidad, rollback, checks | §11 completo |
| Inicialización explícita, atómica e idempotente de las dos cuentas existentes, sin duplicar pagos ni datos personales | §11.3; §14.4 D-01; §10.2-P |
| Plan de pruebas y regresión | §10 completo |
| Diagnóstico, diferencias doc-código, diagramas, modelos, estados, reglas, API, permisos, pantallas, pruebas, migración, archivos, dependencias/riesgos, fases | §1–§15 |
| No modificar código, migraciones, configuración, Supabase, producción, Git | Respetado; solo se creó/actualizó este archivo |

### 16.2 Diferencias documentales recomendadas (no aplicadas)

Al implementar, actualizar los cuatro documentos canónicos:

1. `database-design.md`:
   - añadir tablas/campos de §4, incluido `SubscriptionPayment.bootstrap_key` y su índice único parcial;
   - corregir la constraint de términos (D1);
   - aclarar el cambio de email (D7);
   - documentar `IdempotencyRecord.operation` ampliado (D8).
2. `api-contract.md`:
   - añadir endpoints y códigos de §7;
   - corregir la afirmación de OpenAPI público (D3);
   - actualizar el conteo de endpoints;
   - documentar `access_state`, `X-Reauth-Token`, `Idempotency-Key` y la acción de auditoría `bootstrap_payment_registered`.
3. `business-rules.md`:
   - añadir reglas BR-SUB, incluida la inicialización D-01;
   - corregir “retiros fuera del MVP” (D2);
   - documentar ancla 29/30/31 y extensiones.
4. `backend-architecture.md`:
   - añadir `apps.subscriptions`, permission y flujo;
   - documentar el comando de inicialización D-01 y su lugar en el despliegue;
   - actualizar fases/estado de Supabase;
   - documentar la decisión sobre Django admin.
5. `Backend/README.md`:
   - corregir SQLite/fases/endpoints (D4, D5, D15, D20);
   - documentar comandos y variables.

No se editaron en este encargo.

### 16.3 Criterios de aceptación globales

1. Un usuario nuevo no accede a ningún endpoint financiero hasta que un pago esté aprobado.
2. Un usuario pendiente/vencido/suspendido puede iniciar sesión, ver su estado y gestionar su cuenta/seguridad.
3. La suspensión bloquea finanzas de inmediato, incluso con access token vigente, sin cambiar `is_active`.
4. La reactivación decide `active`/`expired`/`pending` según cobertura y no restaura sesiones.
5. Cada pago aprobado acredita un mes calendario; temprano apila, tardío empieza en aprobación; 29/30/31 correctos.
6. No hay gracia automática; toda extensión tiene motivo, evento y auditoría.
7. El precio es configurable y versionado; los pagos pendientes conservan su precio.
8. Solo Nequi/efectivo; no hay campos de tarjeta ni pasarela.
9. Los pagos de suscripción no crean `Movement` ni afectan finanzas personales.
10. El admin no puede leer contraseñas; el reset es de un solo uso, expira y se invalida.
11. Las operaciones admin sensibles exigen reauth, son atómicas e idempotentes.
12. La auditoría es inmutable y no contiene secretos.
13. El panel admin muestra solo datos de cuenta/suscripción y métricas reales.
14. La migración tiene backup, orden, backfill, bootstrap D-01, flag, rollback y checks.
15. Las dos cuentas existentes conservan UUID y datos personales, tienen exactamente un pago inicial aprobado de 10.000 COP y una suscripción activa desde la fecha oficial de activación; re-ejecutar no duplica nada.
16. Los pagos iniciales y su activación quedan en auditoría/eventos; no crean `Movement` ni alteran finanzas personales.
17. Las 205 pruebas existentes y las nuevas pasan en PostgreSQL.
18. No se pierde ningún dato financiero existente.

### 16.4 Glosario

| Término | Definición |
| --- | --- |
| **Suscripción** | Cobertura mensual de acceso financiero de un usuario; una por usuario. |
| **Cobertura** | Intervalo inclusivo `coverage_start..coverage_end` pagado/aprobado. |
| **Acceso efectivo** | Estado calculado en cada request a partir de cuenta, términos, contraseña, suspensión y fechas. |
| **Pendiente** | Sin pago aprobado o sin cobertura; login permitido, finanzas bloqueadas. |
| **Activo** | Cobertura vigente y sin suspensión; finanzas permitidas. |
| **Vencido** | `today > coverage_end`; finanzas bloqueadas; renovación tardía. |
| **Suspendido** | Decisión admin independiente; login permitido, finanzas bloqueadas; no cambia `is_active`. |
| **Cancelado** | Suscripción cerrada por anonimización/cierre; no reactivable por API. |
| **Ancla** | Día 1–31 que define el fin de cada periodo mensual. |
| **Renovación temprana** | Aprobación antes/el día del fin; nuevo periodo empieza al día siguiente. |
| **Renovación tardía** | Aprobación después del fin; nuevo periodo empieza en la aprobación; ancla se reinicia. |
| **Extensión** | Ajuste manual de cobertura, positivo o negativo, auditado. |
| **Pago de suscripción** | Registro del negocio; no es un movimiento financiero personal. |
| **Plan** | Precio versionado; solo uno activo. |
| **Configuración** | Datos Nequi/efectivo/instrucciones; singleton. |
| **Bootstrap D-01** | Inicialización única de las dos cuentas existentes con un pago aprobado de 10.000 COP por cuenta; no crea usuarios ni modifica datos personales. |
| **Idempotencia** | Repetir una operación con la misma clave no duplica el efecto. |
| **Reauth** | Confirmación reciente de contraseña para una acción admin. |
| **Auditoría** | Bitácora inmutable de acciones administrativas. |
| **Evento** | Línea de tiempo funcional de la suscripción. |
| **Token de reset** | Secreto de un solo uso, almacenado como hash, para establecer contraseña. |
| **Contraseña temporal** | Contraseña generada por servidor, mostrada una vez, con cambio forzado. |

### 16.5 Hechos no verificables (recordatorio)

- Estado real de Supabase, migraciones aplicadas y datos existentes.
- Variables/secretos de Render y Vercel.
- Comportamiento de cookies/CSRF en producción.
- Ejecución y resultado de las 205 pruebas.
- Existencia de usuarios staff/superuser y su actividad.
- Conteo real de cuentas en producción y coincidencia con los UUID/emails del manifiesto D-01 (el propietario declara dos; no se verificó desde este entorno).
- Proveedor de correo, Redis, cron y backups.
- Volumen de datos/tráfico y SLA de aprobación.
- Textos legales y obligaciones de facturación.

Ninguna de estas lagunas se rellenó con invenciones; las decisiones correspondientes están en §14.4.

### 16.6 Checklist final antes de pedir aprobación

- [ ] D-02..D-16 respondidas por el propietario; D-01 aprobada y registrada.
- [ ] Inventario de producción confirma exactamente dos cuentas y coinciden UUID/email.
- [ ] Pago real de 10.000 COP confirmado para cada una de las dos cuentas y método real seleccionado en el manifiesto.
- [ ] Manifiesto D-01 cerrado y almacenado fuera del repositorio; actor superusuario designado.
- [ ] Precio 10.000 COP confirmado y datos Nequi/efectivo disponibles.
- [ ] Política de privacidad/términos revisada.
- [ ] Backup/restore de Supabase probado por operación.
- [ ] Responsable de aprobar pagos y SLA definidos.
- [ ] Se acepta el alcance: sin pasarela, sin comprobantes, sin prorrateo, sin factura.
- [ ] Se acepta el plan de despliegue en dos releases y el flag temporal.
- [ ] Se acepta que el panel admin no muestra finanzas personales.
- [ ] Se acepta el plan de pruebas y la ejecución en PostgreSQL.
- [ ] Se autoriza crear código/migraciones en una fase posterior (este encargo no lo hace).

---

**Fin del documento.** Este archivo es el único entregable creado/actualizado. No se modificó código existente, no se crearon modelos/migraciones, no se instalaron dependencias, no se alteró configuración de Render/Vercel, no se conectó a Supabase, no se ejecutó SQL ni migraciones, no se tocaron datos de producción y no se hizo commit, push ni despliegue.

## 17. Registro de implementaci?n

### 17.1 Fase 1 (fundamentos/modelos) ? implementada localmente

- App subscriptions creada con modelos: SubscriptionPlan, SubscriptionConfiguration, Subscription, SubscriptionPayment, SubscriptionExtension, SubscriptionEvent.
- PasswordResetToken agregado en users (sin cambios de esquema en User).
- AdminAuditLog agregado en common.
- Migraciones aditivas generadas: subscriptions/0001_phase1_subscription_models.py, users/0002_phase1_subscription_models.py, common/0003_phase1_subscription_models.py.
- manage.py check OK. makemigrations --check --dry-run OK en fase 1.
- No se aplicaron migraciones en producci?n/Supabase. No se ejecut? bootstrap D-01.

### 17.2 Fase 2 (servicios de dominio) ? implementada localmente

Servicios implementados (sin endpoints HTTP, sin bloqueo de acceso, sin comandos de bootstrap):

- pps/subscriptions/services/periods.py: c?lculo puro de per?odos calendario (last_day, nchor_date, period_end, calculate_period) con ancla 1-31 y reglas de renovaci?n temprana/tard?a.
- pps/subscriptions/services/access.py: evaluaci?n de acceso financiero (evaluate_access) con resultado estructurado (llowed, state, 
eason, cobertura, d?as restantes). No integra DRF/middleware.
- pps/subscriptions/services/subscriptions.py: creaci?n pendiente idempotente, consulta de estado, suspensi?n, reactivaci?n, cancelaci?n; snapshots/eventos/auditor?a.
- pps/subscriptions/services/payments.py: registro pendiente (usuario/admin), aprobaci?n, rechazo, anulaci?n del ?ltimo pago aprobado; validaciones de m?todo/monto/moneda/per?odo/referencia/duplicados; recalculo de cobertura en anulaci?n.
- pps/subscriptions/services/extensions.py: extensiones manuales positivas/negativas con validaciones BR-SUB-041..049, ajuste de cobertura y auditor?a/evento.
- pps/subscriptions/services/expiration.py: reconciliaci?n expire_due_subscriptions para marcar vencidas de forma idempotente y registrar subscription_expired.

Reglas de concurrencia/idempotencia aplicadas:

- Transacciones at?micas en operaciones compuestas.
- select_for_update en suscripci?n/pago durante aprobaci?n/rechazo/anulaci?n/extensi?n/suspensi?n/reactivaci?n/cancelaci?n.
- Aprobaci?n idempotente: pago ya aprobado retorna sin duplicar per?odo/evento.
- Rechazo/anulaci?n/suspensi?n/reactivaci?n/cancelaci?n idempotentes.
- Reconciliaci?n de expiraci?n idempotente (no duplica evento para la misma coverage_end).
- Registro de pago usa restricci?n de pendiente ?nico y verificaci?n de referencia.
- No se usa IdempotencyRecord HTTP; la capa HTTP lo integrar? en fases posteriores.

Pruebas creadas:

- pps/subscriptions/tests/test_services.py
- pps/subscriptions/tests/test_services_more.py

Casos cubiertos por pruebas escritas: per?odos (anclas 29/30/31, bisiesto/no bisiesto, renovaci?n temprana/tard?a/mismo d?a, cambio de a?o), suscripciones (creaci?n pendiente, idempotencia, suspensi?n/reactivaci?n/cancelaci?n, transici?n inv?lida), pagos (Nequi/efectivo, aprobaci?n, rechazo, anulaci?n, duplicado pendiente, monto inv?lido, pago de otro usuario, idempotencia aprobaci?n, no anular no-?ltimo, bloqueo por extensi?n posterior, aprobaci?n en suspendida mantiene suspensi?n), acceso (sin suscripci?n, pendiente, activa, vencida, suspendida, cancelada, cuenta inactiva, admin sin suscripci?n, admin con suscripci?n activa), extensiones (positiva, negativa, d?as inv?lidos, suspendida, sin pago aprobado, vencida reactiva, negativo inv?lido), reconciliaci?n (vence, repetida sin duplicado, suspendida no cambia).

Resultado de ejecuci?n:

- manage.py check: OK.
- manage.py test apps.subscriptions.tests --settings=config.settings.test -v 2: **NO EJECUTADO EN POSTGRESQL**. La creaci?n de la base de prueba qued? bloqueada esperando conexi?n a PostgreSQL local; el servicio PostgreSQL est? detenido y no pudo iniciarse en esta sesi?n (error al abrir servicio). No se us? SQLite como sustituto.
- makemigrations --check --dry-run: no concluy? por indisponibilidad de conexi?n PostgreSQL en este entorno; no se modificaron modelos ni migraciones en Fase 2.

Riesgos/pendientes de Fase 2:

- Validar pruebas en PostgreSQL real (servicio local detenido).
- La concurrencia real de aprobaci?n simult?nea no se simul? con hilos/procesos; se protegi? con transacci?n + select_for_update + restricciones.
- 
egister_payment mapea cualquier IntegrityError a pendiente duplicado; refinar mapeo por constraint en Fase 3/API.
- No se implementaron endpoints, permisos DRF (HasActiveSubscription), bloqueo real, comandos de backfill/bootstrap, ni tareas programadas.
- No se ejecut? bootstrap D-01 ni se modificaron usuarios existentes.

### 17.3 Fase 3 (API/serializers/permisos) ? implementada localmente (gate overrideado)

> **Gate overrideado por instrucci?n expl?cita del usuario**: se implement? Fase 3 sin aprobaci?n PostgreSQL de Fase 2 (riesgo asumido).

Implementado (capa HTTP, sin bloqueo financiero global):

- pps/subscriptions/serializers.py: serializers de estado/pagos usuario y serializers admin (registro/aprobaci?n/rechazo/anulaci?n/suspensi?n/reactivaci?n/extensi?n/auditor?a).
- pps/subscriptions/permissions.py: IsAdminRole (requiere is_staff; D-03 pendiente).
- pps/subscriptions/views.py: endpoints usuario (/subscriptions/me/, /me/payments/, /me/events/) y admin (list/detail/payments/suspend/reactivate/extensions/audit + approve/reject/void de pagos).
- pps/subscriptions/urls.py + inclusi?n en config/urls.py.
- pps/subscriptions/tests/test_api.py: pruebas API escritas (auth, estado, reporte no activa, duplicado, aislamiento usuario, bloqueo admin, approve/reject/suspend/reactivate/void/extension).

Correcci?n t?cnica detectada al integrar:
- services/access.py: manejo seguro de ausencia de relaci?n OneToOne user.subscription (RelatedObjectDoesNotExist/Subscription.DoesNotExist) para no fallar en usuarios sin suscripci?n.

Seguridad/alcance:
- No se activ? HasActiveSubscription en endpoints financieros existentes.
- No se exponen datos financieros personales de otros usuarios.
- No se crearon registros en Movement.
- No se ampli? IdempotencyRecord.operation ni se crearon migraciones.
- No bootstrap D-01 / no backfill / no comandos de reconciliaci?n.

Pruebas ejecutadas:
- manage.py check: OK.
- Pruebas API/PostgreSQL: **no ejecutadas** (PostgreSQL local no disponible; gate overrideado). No se us? SQLite.

### 17.4 Fase 4 (comandos administrativos / reconciliaci?n / bootstrap D-01) ? implementada localmente

> Fases 2/3 sin validaci?n runtime PostgreSQL (limitaci?n de entorno). No se ejecutaron operaciones contra producci?n/Supabase.

Comandos creados (seguros por defecto, --apply requerido para mutar):
- expire_subscriptions ? dry-run por defecto; --apply ejecuta expire_due_subscriptions (idempotente). No toca suspendidas/canceladas.
- 
econcile_subscriptions ? detecta inconsistencias cobertura/estado vs pagos aprobados. Dry-run por defecto. --apply solo normaliza casos deterministas seguros (cobertura/estado; suspendida conserva estado); casos ambiguos se reportan como manuales. No inventa pagos/extensiones ni toca finanzas personales.
- ackfill_subscriptions ? identifica usuarios sin Subscription (incluye staff/superusers). Dry-run por defecto; --apply crea pendientes idempotentes usando plan activo. No modifica datos de usuario ni finanzas.
- ootstrap_d01 ? requiere --manifest JSON externo (sin datos sensibles en repo), --apply, --confirm APPLY_D01 y --confirm-real-payment. Valida 2 cuentas exactas, UUID+email, m?todo real nequi/cash, plan activo 10000 COP, actor staff/superuser. At?mico e idempotente por ootstrap_key=d01:<user_uuid>. Crea pago aprobado (sin Movement) + evento + auditor?a ootstrap_payment_registered. No ejecutado.

Limitaciones:
- Reconciliaci?n no registra AdminAuditLog en correcciones autom?ticas por falta de acci?n/actor de sistema en el enum (no se ampli? enum/migraci?n); se registra evento de expiraci?n cuando aplica y se reportan correcciones.
- Pruebas runtime PostgreSQL pendientes.
