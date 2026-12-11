# Contrato de API — FinalFinancy

> Estado: **contrato oficial del MVP; implementado**.
> La autenticación (login, refresh, logout, CSRF, perfil y gestión de cuenta),
> el registro con categorías predeterminadas y los recursos financieros
> (categorías, movimientos, presupuestos, metas, fondo principal, dashboard y
> reportes) están implementados. El contrato publica 41 endpoints. La suite del
> backend (205 pruebas) se ejecutó contra PostgreSQL 15 efímero; las migraciones
> están generadas, pero su aplicación en Supabase es un paso operativo pendiente.
> Base URL local: `http://localhost:8000/api/v1`
> Formato: JSON UTF-8. Autenticación: JWT Bearer para el access token y refresh
> token en cookie `HttpOnly` (Django REST Framework + SimpleJWT).
> Modelo de datos canónico: [diseño de base de datos](./database-design.md).
> Reglas de cálculo: [reglas de negocio](./business-rules.md).

## 1. Convenciones generales

### 1.1 Versionado y rutas

- Todas las rutas llevan prefijo **`/api/v1`**. La decisión está cerrada; el
  frontend deberá actualizar `VITE_API_URL` a `http://localhost:8000/api/v1`.
- Las rutas terminan en `/`.
- Los identificadores son UUID en formato string.
- Los nombres de campos de la API son `snake_case` en inglés. El frontend puede
  conservar sus nombres en español mediante una capa de adaptación; los nombres
  de categorías y metas son datos y pueden estar en español.

### 1.2 Autenticación y sesión

- `Authorization: Bearer <access_token>` en todas las rutas protegidas.
- El **access token** dura 15 minutos; se mantiene solo en memoria en el SPA y
  nunca en `localStorage`.
- El **refresh token** dura 7 días, rota en cada refresh y se envía en una cookie
  `HttpOnly`, `Secure` en producción, con `SameSite=Lax` en un despliegue
  same-site o `SameSite=None; Secure` si frontend y API están en sitios distintos.
  La cookie tiene `Path=/api/v1/auth/` para que no viaje en cada petición.
- El refresh token **nunca** se devuelve en el cuerpo JSON ni se guarda en
  `localStorage`/`sessionStorage`.
- Los endpoints que usan la cookie (`/auth/refresh/` y `/auth/logout/`) exigen el
  header `X-CSRFToken` y la cookie `csrftoken` (double-submit de Django). El
  endpoint `GET /auth/csrf/` obtiene/renueva la cookie CSRF cuando el SPA la
  necesita.
- La cookie CSRF no es `HttpOnly` (el SPA debe leerla para enviar el header),
  pero no contiene el refresh token.
- Son públicos: registro, login, refresh, CSRF y documentación OpenAPI. Logout
  requiere cookie de refresh válida y CSRF; no exige access token vigente.
- Los errores de autenticación no deben revelar si un correo existe.
- CORS debe permitir credenciales solo desde el origen explícito del frontend y
  aceptar los headers `Authorization`, `Content-Type`, `Idempotency-Key` y
  `X-CSRFToken`.

### 1.3 Tipos de datos

| Dato | Representación JSON | Ejemplo |
| --- | --- | --- |
| UUID | string | `"7f1c2a4e-9b1d-4c3a-8e2f-1a2b3c4d5e6f"` |
| Importe | **string decimal** con 2 decimales | `"145000.00"` |
| Fecha de negocio | string ISO `YYYY-MM-DD` | `"2026-11-10"` |
| Fecha/hora | string ISO 8601 UTC | `"2026-11-11T15:30:00Z"` |
| Periodo | string `YYYY-MM` | `"2026-11"` |
| Enumeraciones | string en minúsculas | `"expense"` |

Los importes se envían y reciben como string para no perder precisión. El
frontend puede convertirlos con `Number(...)` solo para mostrar; nunca debe
enviar números flotantes calculados. Las fechas de negocio no llevan hora.

Todos los importes están en **COP**; no existe campo `currency` ni conversión en
el MVP. No se implementan cuentas bancarias, saldos iniciales ni multimoneda.

### 1.4 Enumeraciones

| Campo | Valores | Significado |
| --- | --- | --- |
| `movement_type` | `income`, `expense`, `savings_transfer`, `savings_withdrawal` | Ingreso, gasto, transferencia a ahorro o retiro del fondo principal. |
| `Category.kind` | `income`, `expense` | Tipo de categoría. |
| `Category.rule_503020_group` | `needs`, `wants`, `null` | Clasificación 50/30/20; solo gastos. |
| `Budget.status` | `normal`, `warning`, `exceeded` | Consumo < 80 %, 80–100 %, > 100 %. |
| `SavingsGoal.status` | `in_progress`, `completed`, `expired` | En progreso, completada, vencida; calculado de solo lectura. |
| Filtro `period` | `current_month`, `previous_month`, `last_3_months`, `last_6_months`, `current_year`, `custom` | Periodos predefinidos para reportes; los mensuales usan meses completos. |
| `IdempotencyRecord.operation` | `create_income_expense`, `create_savings_transfer`, `create_savings_withdrawal` | Operación financiera protegida por clave. |

### 1.5 Paginación

Los listados usan paginación estándar de DRF:

```json
{
  "count": 42,
  "next": "http://localhost:8000/api/v1/movements/?page=2",
  "previous": null,
  "results": []
}
```

Parámetros: `page` (entero ≥ 1) y `page_size` (1–100, por defecto 20).
Los listados de movimientos, presupuestos y metas añaden un objeto `summary` o
`totals` calculado sobre **todo el conjunto filtrado**, no solo sobre la página.

### 1.6 Formato de errores

Todos los errores usan la misma estructura, incluso los de validación:

```json
{
  "error": {
    "code": "validation_error",
    "message": "Los datos enviados no son válidos.",
    "details": {
      "amount": ["El monto debe ser mayor que cero."],
      "category_id": ["La categoría no pertenece al usuario autenticado."]
    },
    "request_id": "req_01JABCDEF"
  }
}
```

`details` es opcional. Un error de negocio general puede no tener `details`.

| HTTP | `code` | Cuándo |
| --- | --- | --- |
| 400 | `validation_error` | Campos inválidos o regla de negocio incumplida. |
| 400 | `idempotency_key_required` | Falta `Idempotency-Key` en una creación financiera. |
| 400 | `invalid_idempotency_key` | El header no es un UUID válido. |
| 400 | `insufficient_funds` | El importe de un retiro supera el saldo actual del fondo principal. |
| 400 | `reauth_failed` | La contraseña actual no coincide en una operación sensible. |
| 401 | `authentication_required` | Falta el access token o está vencido. |
| 401 | `invalid_credentials` | Correo o contraseña incorrectos en el login. |
| 401 | `invalid_token` | Token malformado, vencido o revocado. |
| 403 | `permission_denied` | El usuario no tiene permiso para la acción. |
| 403 | `csrf_failed` | Falta o no coincide el token CSRF en refresh/logout. |
| 404 | `not_found` | Recurso inexistente **o de otro usuario** (no se filtra su existencia). |
| 405 | `method_not_allowed` | Método HTTP no permitido. |
| 409 | `duplicate_resource` | Correo, categoría, presupuesto o meta duplicados. |
| 409 | `resource_in_use` | Categoría con movimientos/presupuestos. |
| 409 | `archived_goal` | Intento de aportar a una meta archivada o editar una meta archivada. |
| 409 | `withdrawal_immutable` | Intento de editar o eliminar un retiro del fondo. |
| 409 | `fund_correction_blocked` | Anular o reducir un aporte dejaría el saldo del fondo en negativo. |
| 409 | `idempotency_conflict` | Misma clave con un payload/operación diferente. |
| 429 | `throttled` | Límite de peticiones excedido. |
| 500 | `server_error` | Error no controlado; incluir `request_id`. |

Los errores de validación de DRF (`{"field": [...]}`) se mapean al formato
anterior mediante el `EXCEPTION_HANDLER` personalizado, ya implementado en
`apps/common/exception_handler.py`. Las respuestas 404 de recursos de otro
usuario también usan `not_found`, para evitar enumeración. El handler conserva
los códigos declarados por la excepción (`code=` o `default_code`), incluidos
`duplicate_resource`, `resource_in_use`, `archived_goal`, `csrf_failed`,
`reauth_failed`, `insufficient_funds`, `withdrawal_immutable`,
`fund_correction_blocked` e `idempotency_conflict`; está cubierto por pruebas
unitarias y por las pruebas de API de los endpoints.

### 1.7 Reglas transversales

- Todo recurso de negocio se filtra por el usuario del token. Nunca se acepta
  `user_id` en el cuerpo de una petición.
- Los ID de categorías, metas, fondos y movimientos de otro usuario responden
  `404`.
- `POST` de creación devuelve `201`; `DELETE` devuelve `204` sin cuerpo.
- `DELETE /movements/{id}/` es una **anulación lógica**: conserva la fila y
  marca `voided_at`; los totales dejan de contarla. Un retiro del fondo no se
  puede anular y responde `409 withdrawal_immutable`.
- No se permite cambiar `movement_type` ni `Category.kind` después de creados.
- Los importes siempre son positivos; el significado lo da el tipo.
- Escrituras que afectan varias filas se ejecutan en una transacción atómica.
- El refresh token no se expone en JSON; la API usa cookies `HttpOnly` y CSRF.
- Toda creación financiera (ingreso/gasto, aporte a meta, aporte al fondo o
  retiro del fondo) exige `Idempotency-Key`.

### 1.8 Idempotencia de creaciones financieras

`Idempotency-Key` es **obligatorio** en `POST /movements/`,
`POST /savings-goals/{id}/contributions/`,
`POST /savings-fund/contributions/` y
`POST /savings-fund/withdrawals/`. El valor debe ser un UUID válido generado
por el cliente para cada acción del usuario; el cliente debe reutilizar la misma
clave al reintentar esa acción. Las claves de las distintas operaciones no son
intercambiables: como el fingerprint incluye la ruta, la misma clave usada en
endpoints distintos produce `409 idempotency_conflict`.

Comportamiento:

1. La clave se guarda en `IdempotencyRecord` junto con un fingerprint SHA-256 del
   método, la operación, la ruta normalizada y el cuerpo canónico.
2. Si ya existe un registro confirmado para `(user_id, idempotency_key)` con el
   **mismo fingerprint**, se reproducen el código HTTP y el cuerpo originales, con
   `Idempotent-Replay: true`. No se crea otro movimiento.
3. Si existe con un fingerprint distinto, se devuelve
   `409 idempotency_conflict`.
4. Si no existe, se crea el movimiento, se serializa la respuesta y se inserta el
   registro de idempotencia **completo** dentro de la misma transacción atómica.
   El movimiento y la respuesta quedan confirmados o revertidos juntos.
5. Si dos peticiones concurrentes usan la misma clave, PostgreSQL arbitra mediante
   `UNIQUE (user_id, idempotency_key)`. Una confirma la transacción; la otra
   recibe `IntegrityError` al insertar, hace rollback, consulta el registro
   confirmado en una transacción nueva y reproduce la respuesta o devuelve
   `409 idempotency_conflict` si el fingerprint no coincide. Si la operación
   ganadora revirtió, la inserción de la otra no encuentra conflicto y la
   operación puede completarse.
6. No se devuelve un 409 de «procesamiento en curso»: no hay una fila intermedia
   visible ni se promete ese comportamiento. La segunda petición espera la
   resolución de la restricción única.
7. Los errores de validación no se almacenan: el cliente puede corregir el
   payload y reintentar. Los errores 500 tampoco se almacenan.
8. La clave expira a las 24 horas. El registro se elimina en una tarea de
   limpieza; el cliente debe generar una clave nueva por acción y no reutilizarla
   después de ese plazo.
9. La clave no viaja en el cuerpo ni en la respuesta; solo en el header.
10. Una respuesta completada se reproduce aunque el movimiento se edite o elimine
    después dentro de la ventana de 24 h. La clave representa una operación ya
    aceptada; para una operación nueva el cliente debe generar otra clave.

La tabla y las restricciones están en `database-design.md` §4.6. La creación del
movimiento y el registro idempotente deben confirmarse en la **misma**
transacción.

## 2. Resumen de endpoints

| # | Método | Ruta | Descripción | Auth |
| --- | --- | --- | --- | --- |
| 1 | POST | `/auth/register/` | Registrar usuario, crear categorías predeterminadas y devolver access token. | No |
| 2 | POST | `/auth/login/` | Iniciar sesión con email y contraseña. | No |
| 3 | POST | `/auth/refresh/` | Renovar el access token usando la cookie de refresh. | No (cookie + CSRF) |
| 4 | POST | `/auth/logout/` | Revocar el refresh token y borrar la cookie. | Cookie + CSRF |
| 5 | GET | `/auth/csrf/` | Obtener o renovar la cookie CSRF. | No |
| 6 | GET | `/users/me/` | Consultar el perfil autenticado. | Sí |
| 7 | PATCH | `/users/me/` | Actualizar el perfil autenticado. | Sí |
| 8 | POST | `/users/me/password/` | Cambiar la contraseña. | Sí |
| 9 | POST | `/users/me/deactivate/` | Desactivar la cuenta conservando sus datos. | Sí |
| 10 | DELETE | `/users/me/` | Anonimizar la cuenta y conservar la historia financiera. | Sí |
| 11 | GET | `/categories/` | Listar categorías del usuario. | Sí |
| 12 | POST | `/categories/` | Crear categoría. | Sí |
| 13 | GET | `/categories/{id}/` | Consultar una categoría. | Sí |
| 14 | PATCH | `/categories/{id}/` | Editar nombre o grupo 50/30/20. | Sí |
| 15 | DELETE | `/categories/{id}/` | Eliminar una categoría sin uso. | Sí |
| 16 | GET | `/movements/` | Listar y sumar movimientos filtrados. | Sí |
| 17 | POST | `/movements/` | Crear ingreso o gasto (`income`/`expense`). | Sí |
| 18 | GET | `/movements/{id}/` | Consultar un movimiento. | Sí |
| 19 | PATCH | `/movements/{id}/` | Editar un movimiento sin cambiar su tipo. | Sí |
| 20 | DELETE | `/movements/{id}/` | Anular lógicamente un movimiento (incluye aportes; no retiros). | Sí |
| 21 | GET | `/budgets/` | Listar presupuestos y resumen del periodo. | Sí |
| 22 | POST | `/budgets/` | Crear presupuesto mensual por categoría. | Sí |
| 23 | GET | `/budgets/{id}/` | Consultar un presupuesto. | Sí |
| 24 | PATCH | `/budgets/{id}/` | Editar límite y/o periodo. | Sí |
| 25 | DELETE | `/budgets/{id}/` | Eliminar un presupuesto. | Sí |
| 26 | GET | `/savings-goals/` | Listar metas y resumen global. | Sí |
| 27 | POST | `/savings-goals/` | Crear meta de ahorro. | Sí |
| 28 | GET | `/savings-goals/{id}/` | Consultar meta con progreso. | Sí |
| 29 | PATCH | `/savings-goals/{id}/` | Editar meta. | Sí |
| 30 | DELETE | `/savings-goals/{id}/` | Archivar meta (conserva historia). | Sí |
| 31 | GET | `/savings-goals/{id}/contributions/` | Historial de aportes de la meta. | Sí |
| 32 | POST | `/savings-goals/{id}/contributions/` | Crear un aporte a una meta (`savings_transfer`). | Sí |
| 33 | GET | `/dashboard/summary/` | Resumen del dashboard por mes. | Sí |
| 34 | GET | `/reports/overview/` | Datos consolidados de reportes por rango. | Sí |
| 35 | GET | `/savings-fund/` | Consultar el fondo principal (representación en cero si no está inicializado). | Sí |
| 36 | POST | `/savings-fund/` | Inicializar el fondo de forma idempotente. | Sí |
| 37 | GET | `/savings-fund/contributions/` | Historial de aportes al fondo. | Sí |
| 38 | POST | `/savings-fund/contributions/` | Aportar al fondo (`savings_transfer`). | Sí |
| 39 | GET | `/savings-fund/movements/` | Historial combinado de aportes y retiros del fondo. | Sí |
| 40 | POST | `/savings-fund/withdrawals/` | Retirar del fondo (`savings_withdrawal`) con motivo obligatorio. | Sí |
| 41 | DELETE | `/savings-fund/contributions/{id}/` | Anular un aporte al fondo registrado por error (lógico). | Sí |

**Estado de implementación:** los 41 endpoints están implementados y cubiertos
por pruebas de API contra PostgreSQL. `POST /savings-fund/` es idempotente por
naturaleza: `201` la primera vez y `200` después. Los tres endpoints nuevos del
fondo (historial combinado, retiro y anulación de aporte) comparten los mismos
filtros y garantías de aislamiento que el resto.

**Orden de entrega:** el agrupamiento de la tabla no es el orden de
implementación. La secuencia de modelos y migraciones está en
[arquitectura, §13](./backend-architecture.md) y
[diseño de base de datos, §3.2](./database-design.md).
A nivel de API se traduce en:

| Fase | Endpoints habilitados |
| --- | --- |
| 1 | Autenticación y perfil (`/auth/*`, `/users/me/*`) y registro completo con categorías predeterminadas. |
| 2 | `/categories/*` y finalización del registro con catálogo inicial. |
| 3 | `/savings-goals/*` sin aportes. |
| 4 | `/movements/*` para `income`/`expense`, con `Idempotency-Key`. |
| 5 | `/budgets/*` y consumo mensual. |
| 6 | `/savings-goals/{id}/contributions/*` y `/savings-fund/*`; canales de `savings_transfer`, retiros y anulación de aportes. |
| 7 | `/dashboard/*` y `/reports/*`. |

La autenticación JWT/cookies/CSRF es transversal a todos los recursos. Las fases
descritas ya están implementadas; la suite del backend (205 pruebas) ejerce los
endpoints con `APIClient` y PostgreSQL 15 efímero.

Quedan **fuera del MVP** y no tienen endpoint: retiros de metas, cuentas
bancarias, saldos iniciales, cambio de correo, recuperación de contraseña,
verificación de correo, exportación de reportes e integraciones bancarias
externas. Los retiros existen solo para el fondo principal. Se documentan solo
como mejoras futuras.

El registro crea automáticamente el catálogo de categorías de
`database-design.md` §4.2.1. El usuario puede editar o eliminar esas categorías
como cualquier categoría propia, respetando `PROTECT`.

## 3. Recursos de respuesta

### 3.1 `UserResource`

```json
{
  "id": "8a1f3c2e-1b2c-4d5e-9f6a-7b8c9d0e1f2a",
  "email": "laura@example.com",
  "full_name": "Laura Gómez",
  "is_active": true,
  "terms_accepted_at": "2026-11-11T15:30:00Z",
  "date_joined": "2026-11-11T15:30:00Z",
  "updated_at": "2026-11-11T15:30:00Z"
}
```

Nunca incluye `password`, `is_staff`, `is_superuser`, `deactivated_at` ni
`anonymized_at`. `terms_accepted_at` es la prueba de aceptación registrada por el
servidor.

### 3.2 `CategoryResource`

```json
{
  "id": "c1a2b3c4-d5e6-4f70-8a91-b2c3d4e5f601",
  "name": "Alimentación",
  "kind": "expense",
  "rule_503020_group": "needs",
  "created_at": "2026-11-01T12:00:00Z",
  "updated_at": "2026-11-01T12:00:00Z"
}
```

`rule_503020_group` es `"needs"`, `"wants"` o `null`. En categorías de ingreso
siempre es `null`.

### 3.3 `MovementResource`

Ingreso o gasto:

```json
{
  "id": "d1e2f3a4-b5c6-4d7e-8f90-a1b2c3d4e5f6",
  "movement_type": "expense",
  "amount": "145000.00",
  "description": "Supermercado Éxito",
  "movement_date": "2026-11-10",
  "category": {
    "id": "c1a2b3c4-d5e6-4f70-8a91-b2c3d4e5f601",
    "name": "Alimentación",
    "kind": "expense"
  },
  "savings_goal": null,
  "savings_fund": null,
  "created_at": "2026-11-10T18:22:00Z",
  "updated_at": "2026-11-10T18:22:00Z"
}
```

Transferencia a una meta de ahorro:

```json
{
  "id": "e1f2a3b4-c5d6-4e7f-9a80-b1c2d3e4f5a6",
  "movement_type": "savings_transfer",
  "amount": "800000.00",
  "description": "Aporte quincenal al fondo",
  "movement_date": "2026-11-11",
  "category": null,
  "savings_goal": {
    "id": "f1a2b3c4-d5e6-4f70-8a91-b2c3d4e5f607",
    "name": "Fondo de Emergencia"
  },
  "savings_fund": null,
  "created_at": "2026-11-11T14:00:00Z",
  "updated_at": "2026-11-11T14:00:00Z"
}
```

Transferencia al fondo principal:

```json
{
  "id": "f2a3b4c5-d6e7-4f80-9a91-b2c3d4e5f608",
  "movement_type": "savings_transfer",
  "amount": "250000.00",
  "description": "Aporte al fondo principal de ahorro",
  "movement_date": "2026-11-12",
  "category": null,
  "savings_goal": null,
  "savings_fund": {
    "id": "a2b3c4d5-e6f7-4a80-8b91-c2d3e4f5a609",
    "name": "Fondo principal de ahorro"
  },
  "created_at": "2026-11-12T13:00:00Z",
  "updated_at": "2026-11-12T13:00:00Z"
}
```

Retiro del fondo principal:

```json
{
  "id": "a3b4c5d6-e7f8-4a91-8ba2-c3d4e5f6a709",
  "movement_type": "savings_withdrawal",
  "amount": "180000.00",
  "description": "Reparación de emergencia del hogar",
  "movement_date": "2026-11-14",
  "category": null,
  "savings_goal": null,
  "savings_fund": {
    "id": "a2b3c4d5-e6f7-4a80-8b91-c2d3e4f5a609",
    "name": "Fondo principal de ahorro"
  },
  "created_at": "2026-11-14T16:00:00Z",
  "updated_at": "2026-11-14T16:00:00Z"
}
```

La transferencia **no tiene categoría** y tiene **exactamente un destino**: una
meta o el fondo principal, nunca ambos. Esa es la garantía visible de que no
entra en presupuestos ni en gastos. El retiro siempre apunta al fondo, tampoco
tiene categoría y su `description` es el motivo obligatorio que se conserva en
el historial. Este recurso permite leer los tres tipos; la **creación** de una
transferencia se hace exclusivamente por
`POST /savings-goals/{id}/contributions/` o
`POST /savings-fund/contributions/`, la de un retiro por
`POST /savings-fund/withdrawals/`, y `POST /movements/` solo crea
`income`/`expense`. `voided_at` no se expone en la API: las filas anuladas
tampoco aparecen en este recurso.

### 3.4 `BudgetResource`

```json
{
  "id": "a1b2c3d4-e5f6-4a70-8b91-c2d3e4f5a607",
  "period": "2026-11",
  "category": {
    "id": "c1a2b3c4-d5e6-4f70-8a91-b2c3d4e5f601",
    "name": "Alimentación"
  },
  "limit_amount": "300000.00",
  "spent_amount": "181500.00",
  "remaining_amount": "118500.00",
  "exceeded_amount": "0.00",
  "usage_percent": 60.5,
  "status": "normal",
  "created_at": "2026-11-01T12:00:00Z",
  "updated_at": "2026-11-01T12:00:00Z"
}
```

`spent_amount` solo suma movimientos `expense` de la misma categoría y mes. Los
`savings_transfer` nunca se incluyen.

### 3.5 `SavingsGoalResource`

```json
{
  "id": "f1a2b3c4-d5e6-4f70-8a91-b2c3d4e5f607",
  "name": "Fondo de Emergencia",
  "description": "Cubrir tres meses de gastos esenciales.",
  "target_amount": "3000000.00",
  "saved_amount": "1800000.00",
  "remaining_amount": "1200000.00",
  "progress_percent": 60.0,
  "status": "in_progress",
  "deadline": "2027-02-28",
  "contributions_count": 2,
  "archived_at": null,
  "created_at": "2026-10-01T12:00:00Z",
  "updated_at": "2026-11-11T14:00:00Z"
}
```

`saved_amount`, `remaining_amount`, `progress_percent`, `status` y
`contributions_count` son **campos calculados de respuesta**; no son columnas ni
se almacenan. `status` deriva de `target_amount`, `deadline` y la suma de
transferencias; `archived_at` indica el archivo y no añade un cuarto estado.
`status` nunca se acepta en un request. `progress_percent` puede
superar 100 si hay sobreahorro; el backend no recorta el valor. `status` usa la
fecha de negocio en `America/Bogota`.

### 3.6 `SavingsContributionResource`

Es el mismo `MovementResource` de tipo `savings_transfer`, pero el endpoint de
aportes garantiza la forma y añade comodidad:

```json
{
  "movement": {
    "id": "e1f2a3b4-c5d6-4e7f-9a80-b1c2d3e4f5a6",
    "movement_type": "savings_transfer",
    "amount": "800000.00",
    "description": "Aporte quincenal al fondo",
    "movement_date": "2026-11-11",
    "category": null,
    "savings_goal": {
      "id": "f1a2b3c4-d5e6-4f70-8a91-b2c3d4e5f607",
      "name": "Fondo de Emergencia"
    },
    "created_at": "2026-11-11T14:00:00Z",
    "updated_at": "2026-11-11T14:00:00Z"
  },
  "goal": {
    "id": "f1a2b3c4-d5e6-4f70-8a91-b2c3d4e5f607",
    "name": "Fondo de Emergencia",
    "saved_amount": "1800000.00",
    "remaining_amount": "1200000.00",
    "progress_percent": 60.0,
    "status": "in_progress"
  }
}
```

### 3.7 `SavingsFundResource`

```json
{
  "id": "a2b3c4d5-e6f7-4a80-8b91-c2d3e4f5a609",
  "name": "Fondo principal de ahorro",
  "initialized": true,
  "balance": "1250000.00",
  "total_contributed": "1430000.00",
  "total_withdrawn": "180000.00",
  "contributions_count": 3,
  "withdrawals_count": 1,
  "last_contribution_date": "2026-11-12",
  "last_withdrawal_date": "2026-11-14",
  "last_movement_date": "2026-11-14",
  "created_at": "2026-11-01T12:00:00Z",
  "updated_at": "2026-11-14T16:00:00Z"
}
```

`balance = total_contributed - total_withdrawn`; todos esos campos, los dos
contadores y las tres fechas son calculados y no son columnas. El fondo no tiene
objetivo, fecha límite, progreso, importe restante ni saldo máximo. Si aún no
está inicializado, `GET` devuelve una representación en cero:

```json
{
  "id": null,
  "name": "Fondo principal de ahorro",
  "initialized": false,
  "balance": "0.00",
  "total_contributed": "0.00",
  "total_withdrawn": "0.00",
  "contributions_count": 0,
  "withdrawals_count": 0,
  "last_contribution_date": null,
  "last_withdrawal_date": null,
  "last_movement_date": null,
  "created_at": null,
  "updated_at": null
}
```

Un retiro no se puede editar ni eliminar: `PATCH` y `DELETE` sobre el
`MovementResource` responden `409 withdrawal_immutable`. Los aportes al fondo
pueden anularse con `DELETE /savings-fund/contributions/{id}/` o el endpoint
genérico; la anulación es lógica y conserva la auditoría.

### 3.8 `SavingsFundContributionResource`

```json
{
  "movement": { "...MovementResource de tipo savings_transfer con savings_fund" },
  "fund": {
    "id": "a2b3c4d5-e6f7-4a80-8b91-c2d3e4f5a609",
    "name": "Fondo principal de ahorro",
    "balance": "1250000.00",
    "total_contributed": "1430000.00",
    "total_withdrawn": "180000.00",
    "contributions_count": 3,
    "withdrawals_count": 1
  }
}
```

Es el mismo `Movement` de §3.3 vinculado a `savings_fund`; no existe una tabla
independiente de aportes. La respuesta de un retiro usa la misma forma
`SavingsFundContributionResource` (`movement` + `fund`), pero el movimiento es
de tipo `savings_withdrawal`, y su `description` es el motivo obligatorio.

## 4. Autenticación

### 4.1 POST `/auth/register/`

> **Estado:** habilitado. El registro crea la cuenta, fija
> `terms_accepted_at` y crea el catálogo de categorías predeterminadas en la
> misma transacción.

| Atributo | Valor |
| --- | --- |
| Descripción | Crea una cuenta, registra la aceptación de términos, crea las categorías predeterminadas y devuelve el access token. |
| Autenticación | No |
| Éxito | `201 Created` |

**Request**

```json
{
  "full_name": "Laura Gómez",
  "email": "laura@example.com",
  "password": "MiClaveSegura123",
  "accept_terms": true
}
```

| Campo | Tipo | Obligatorio | Validación |
| --- | --- | --- | --- |
| `full_name` | string | Sí | 2–150 caracteres, `TRIM`. |
| `email` | string | Sí | Formato válido, único sin distinguir mayúsculas, se normaliza a minúsculas. |
| `password` | string | Sí | Mínimo 8 caracteres; validadores de Django; nunca se devuelve. |
| `accept_terms` | boolean | Sí | Debe ser `true`. El servidor fija `terms_accepted_at` con la hora actual; no acepta una fecha del cliente. |

La creación del usuario, la aceptación de términos y las categorías
predeterminadas de `database-design.md` §4.2.1 se ejecutan en una sola
transacción. Si falla cualquier paso, no se crea la cuenta.

**Response `201`**

```json
{
  "user": { "...UserResource": true },
  "access": "eyJhbGciOi...",
  "token_type": "Bearer",
  "expires_in": 900
}
```

**Cookies de respuesta**

```http
Set-Cookie: refresh_token=<jwt>; HttpOnly; Secure; SameSite=Lax; Path=/api/v1/auth/; Max-Age=604800
Set-Cookie: csrftoken=<csrf>; Secure; SameSite=Lax; Path=/
```

En desarrollo se omite `Secure`; en un despliegue cross-site se usa
`SameSite=None; Secure`.

**Errores**: `400 validation_error` (incluye `accept_terms` falso),
`409 duplicate_resource`, `429 throttled`.

### 4.2 POST `/auth/login/`

| Atributo | Valor |
| --- | --- |
| Descripción | Autentica por correo y contraseña. |
| Autenticación | No |
| Éxito | `200 OK` |

**Request**

```json
{
  "email": "laura@example.com",
  "password": "MiClaveSegura123"
}
```

**Response `200`**: misma estructura que el registro; el refresh y el CSRF se
entregan mediante cookies, nunca en el JSON.

**Errores**: `400 validation_error`, `401 invalid_credentials` con mensaje
genérico («Credenciales inválidas»), `429 throttled`. Una cuenta desactivada o
anonimizada responde igual que credenciales inválidas.

### 4.3 POST `/auth/refresh/`

| Atributo | Valor |
| --- | --- |
| Descripción | Obtiene un nuevo access token y rota el refresh token de la cookie. |
| Autenticación | No (cookie `refresh_token` + header `X-CSRFToken`) |
| Éxito | `200 OK` |

**Request**: sin cuerpo. El navegador envía las cookies `refresh_token` y
`csrftoken`; el SPA envía `X-CSRFToken` con el valor de la cookie CSRF.

**Headers**

```http
X-CSRFToken: <valor de la cookie csrftoken>
```

**Response `200`**

```json
{
  "access": "eyJhbGciOi...",
  "token_type": "Bearer",
  "expires_in": 900
}
```

Con rotación activada se emite un refresh nuevo en `Set-Cookie` y el anterior se
invalida en la lista negra. **Errores**: `401 invalid_token` si falta/está
vencido/está revocado, `403 csrf_failed`. Si el refresh es inválido, el servidor
borra la cookie.

### 4.4 POST `/auth/logout/`

| Atributo | Valor |
| --- | --- |
| Descripción | Invalida el refresh token y borra las cookies de sesión. |
| Autenticación | Cookie `refresh_token` + `X-CSRFToken`; no requiere access token vigente. |
| Éxito | `204 No Content` |

**Request**: sin cuerpo. Se envía `X-CSRFToken`. **Errores**: `401 invalid_token`,
`403 csrf_failed`. El servidor agrega el refresh a la lista negra y responde con
`Set-Cookie` de expiración para `refresh_token`.

### 4.5 GET `/auth/csrf/`

| Atributo | Valor |
| --- | --- |
| Descripción | Establece o renueva la cookie `csrftoken` para el SPA. |
| Autenticación | No |
| Éxito | `204 No Content` con `Set-Cookie: csrftoken=...` |

Se usa al cargar la aplicación si no existe la cookie CSRF y antes de llamar a
refresh/logout. La cookie no es `HttpOnly`; el SPA la lee y envía su valor en
`X-CSRFToken`. No devuelve el refresh token.

## 5. Usuarios

### 5.1 GET `/users/me/`

| Atributo | Valor |
| --- | --- |
| Descripción | Devuelve el perfil del usuario autenticado. |
| Autenticación | Sí |
| Éxito | `200 OK` con `UserResource`. |

### 5.2 PATCH `/users/me/`

| Atributo | Valor |
| --- | --- |
| Descripción | Actualiza el perfil. |
| Autenticación | Sí |
| Éxito | `200 OK` con `UserResource`. |

**Request** (todos opcionales, al menos uno):

```json
{
  "full_name": "Laura Gómez Restrepo"
}
```

El correo no se modifica en el MVP. Intentar enviar `email`, `password`,
`is_active` o `is_staff` produce `400`. El cambio de correo con verificación queda
como mejora futura.

### 5.3 POST `/users/me/password/`

| Atributo | Valor |
| --- | --- |
| Descripción | Cambia la contraseña del usuario. |
| Autenticación | Sí |
| Éxito | `204 No Content` |

**Request**

```json
{
  "current_password": "MiClaveSegura123",
  "new_password": "NuevaClaveSegura456"
}
```

Reglas: contraseña actual correcta, nueva distinta, mínimo 8 caracteres y
validadores de Django. El cambio invalida los access tokens emitidos antes del
cambio mediante la verificación de revocación de SimpleJWT. **Errores**:
`400 reauth_failed` si la contraseña actual no coincide; `400 validation_error`
si la nueva no cumple las reglas.

### 5.4 POST `/users/me/deactivate/`

| Atributo | Valor |
| --- | --- |
| Descripción | Desactiva la cuenta sin borrar datos financieros. |
| Autenticación | Sí |
| Éxito | `204 No Content` |

**Request**

```json
{
  "current_password": "MiClaveSegura123"
}
```

Efectos: `is_active = false`, `deactivated_at = now()`, revocación de todos los
refresh tokens y borrado de la cookie de refresh. Los movimientos, categorías,
presupuestos y metas se conservan. La cuenta no puede iniciar sesión; la
reactivación es administrativa y no tiene endpoint público en el MVP.
**Errores**: `400 reauth_failed` si la contraseña no coincide, `401`.

### 5.5 DELETE `/users/me/`

| Atributo | Valor |
| --- | --- |
| Descripción | Elimina la identidad de la cuenta mediante anonimización, conservando la historia financiera. |
| Autenticación | Sí |
| Éxito | `204 No Content` |

**Request**

```json
{
  "current_password": "MiClaveSegura123",
  "confirm": true
}
```

Efectos: `is_active = false`, `deactivated_at = now()`, `anonymized_at = now()`,
`email` se reemplaza por `deleted-{uuid}@example.invalid`, `full_name` por
`"Usuario eliminado"`, se revocan todos los refresh tokens y se borra la cookie.
La fila `User` **no se borra físicamente**: sigue siendo propietaria de
movimientos, categorías, presupuestos y metas, por lo que no quedan registros
huérfanos. No se puede volver a iniciar sesión con la cuenta anonimizada.

La purga física posterior a un plazo legal no forma parte del MVP; requeriría un
proceso administrativo transaccional. **Errores**: `400 reauth_failed`,
`400 validation_error` si `confirm` no es `true`, `401`.

## 6. Categorías

### 6.1 GET `/categories/`

| Atributo | Valor |
| --- | --- |
| Descripción | Lista las categorías del usuario, incluidas las predeterminadas creadas al registrarse. |
| Autenticación | Sí |
| Éxito | `200 OK` paginado con `CategoryResource`. |

**Query params**

| Parámetro | Tipo | Descripción |
| --- | --- | --- |
| `kind` | `income` \| `expense` | Filtra por tipo. |
| `search` | string | Busca por nombre (contiene, sin distinguir mayúsculas). |
| `ordering` | string | `name` o `-name`. |
| `page`, `page_size` | int | Paginación. |

### 6.2 POST `/categories/`

| Atributo | Valor |
| --- | --- |
| Descripción | Crea una categoría privada. |
| Autenticación | Sí |
| Éxito | `201 Created` con `CategoryResource`. |

**Request**

```json
{
  "name": "Mascotas",
  "kind": "expense",
  "rule_503020_group": "wants"
}
```

| Campo | Tipo | Obligatorio | Validación |
| --- | --- | --- | --- |
| `name` | string | Sí | 2–80 caracteres, `TRIM`, único por usuario + tipo sin distinguir mayúsculas. |
| `kind` | enum | Sí | `income` o `expense`. Inmutable después. |
| `rule_503020_group` | enum/null | No | `needs`, `wants` o `null`; debe ser `null` si `kind="income"`. |

**Errores**: `400 validation_error`, `409 duplicate_resource`.

### 6.3 GET `/categories/{id}/`

`200 OK` con `CategoryResource`; `404 not_found` si no existe o es de otro usuario.

### 6.4 PATCH `/categories/{id}/`

**Request**: `name` y/o `rule_503020_group`. No se acepta `kind` (responde 400).
**Response `200`** con el recurso actualizado. **Errores**: `400`, `404`, `409`.

Cambiar `name` o `rule_503020_group` afecta cómo se muestran y clasifican los
movimientos históricos de esa categoría en Reportes; no se guarda un snapshot en
cada movimiento. Una categoría de ingreso debe mantener
`rule_503020_group = null`.

### 6.5 DELETE `/categories/{id}/`

| Atributo | Valor |
| --- | --- |
| Descripción | Elimina una categoría si no tiene movimientos ni presupuestos. |
| Autenticación | Sí |
| Éxito | `204 No Content` |

Las categorías predeterminadas también se pueden eliminar si no están en uso; no
se recrean automáticamente. **Errores**: `404`, `409 resource_in_use` si está
referenciada. No existe archivado de categorías en el MVP; la categoría en uso se
conserva para no romper el historial.

## 7. Movimientos

### 7.1 GET `/movements/`

| Atributo | Valor |
| --- | --- |
| Descripción | Lista movimientos y calcula totales del filtro. |
| Autenticación | Sí |
| Éxito | `200 OK` paginado con `MovementResource` + `totals`. |

**Query params**

| Parámetro | Tipo | Descripción |
| --- | --- | --- |
| `movement_type` | enum | `income`, `expense`, `savings_transfer` o `savings_withdrawal`. |
| `category` | UUID | Filtra por categoría (para ingresos/gastos). |
| `savings_goal` | UUID | Filtra aportes de una meta. |
| `savings_fund` | UUID | Filtra aportes y retiros del fondo principal. |
| `month` | `YYYY-MM` | Atajo para el mes calendario completo. |
| `date_from` | `YYYY-MM-DD` | Desde, inclusive. |
| `date_to` | `YYYY-MM-DD` | Hasta, inclusive. |
| `search` | string | Busca en descripción y nombre de categoría. |
| `ordering` | string | Por defecto `-movement_date,-created_at`; permitir `amount`, `-amount`. |
| `page`, `page_size` | int | Paginación. |

`month` y `date_from/date_to` son mutuamente excluyentes; si se combinan,
responder `400`.

**Response `200`**

```json
{
  "count": 12,
  "next": null,
  "previous": null,
  "results": [ { "...MovementResource": true } ],
  "totals": {
    "income_total": "2450000.00",
    "expense_total": "1120000.00",
    "savings_contributions": "300000.00",
    "savings_withdrawals": "0.00",
    "savings_total": "300000.00",
    "net_balance": "1330000.00",
    "available_money": "1030000.00"
  }
}
```

`totals` resume el conjunto filtrado completo, no solo la página. Los
`savings_transfer` y `savings_withdrawal` nunca entran en `expense_total`;
`savings_total` es el neto (`savings_contributions - savings_withdrawals`) y
`available_money` lo resta del balance. Si se filtra por un tipo de ahorro, los
brutos y el neto reflejan solo ese subconjunto.

### 7.2 POST `/movements/`

| Atributo | Valor |
| --- | --- |
| Descripción | Crea un ingreso o gasto. Los aportes y retiros de ahorro no se crean aquí. |
| Autenticación | Sí |
| Header obligatorio | `Idempotency-Key: <UUID>` |
| Éxito | `201 Created` con `MovementResource`; en un replay, el mismo `201` con `Idempotent-Replay: true`. |

**Request (solo `income` o `expense`)**

```json
{
  "movement_type": "expense",
  "amount": "145000.00",
  "description": "Supermercado Éxito",
  "movement_date": "2026-11-10",
  "category_id": "c1a2b3c4-d5e6-4f70-8a91-b2c3d4e5f601"
}
```

| Campo | Tipo | Obligatorio | Regla |
| --- | --- | --- | --- |
| `movement_type` | enum | Sí | Solo `income` o `expense` en este endpoint. |
| `amount` | string decimal | Sí | > 0, máximo 14 dígitos y 2 decimales. |
| `description` | string | Sí | 2–255 caracteres. |
| `movement_date` | date | No | Por defecto la fecha actual en `America/Bogota`. Fecha contable `YYYY-MM-DD`. |
| `category_id` | UUID | Sí | Categoría del usuario cuyo `kind` coincida con el tipo. |

**Validaciones**

- La categoría debe ser del usuario y su `kind` debe coincidir con el tipo.
- `savings_transfer` y `savings_withdrawal` se rechazan con
  `400 validation_error`; el mensaje debe indicar que se usen los endpoints
  dedicados de aportes o de retiros del fondo.
- `savings_goal_id` y `savings_fund_id` no forman parte de este request y se
  rechazan si se envían. Un retiro tampoco se crea aquí.
- `Idempotency-Key` debe ser un UUID y es obligatorio; ver §1.8. La operación
  registrada es `create_income_expense`.
- Internamente usa `movements.services.create_income_expense`, que delega en el
  servicio común `persist_movement`; no duplica la lógica de persistencia.
- Todo dentro de una transacción atómica, incluida la inserción del registro de
  idempotencia.

**Errores**: `400 validation_error`, `400 idempotency_key_required`,
`400 invalid_idempotency_key`, `404 not_found` (categoría ajena),
`409 idempotency_conflict`.

### 7.3 GET `/movements/{id}/`

`200 OK` con `MovementResource`; `404` si no existe o pertenece a otro usuario.

### 7.4 PATCH `/movements/{id}/`

| Atributo | Valor |
| --- | --- |
| Descripción | Edita un movimiento existente; no crea movimientos nuevos. |
| Autenticación | Sí |
| Éxito | `200 OK` con `MovementResource`. |

**Request** (campos opcionales, al menos uno):

```json
{
  "amount": "150000.00",
  "description": "Supermercado actualizado",
  "movement_date": "2026-11-11",
  "category_id": "c1a2b3c4-d5e6-4f70-8a91-b2c3d4e5f601"
}
```

Reglas:

- `movement_type` es inmutable; enviarlo produce `400`.
- Para un ingreso/gasto se puede cambiar `category_id`; `savings_goal_id` debe
  permanecer `null`.
- Para una transferencia a una meta se puede cambiar `savings_goal_id` (si es del
  usuario y está activa) o los campos comunes; `category_id` debe permanecer
  `null`. Si la meta destino está archivada, responde `409 archived_goal`.
- Una transferencia al fondo no puede convertirse en aporte a una meta ni
  cambiar de fondo: `savings_fund_id` es inmutable y `savings_goal_id` se rechaza
  con `400` en un aporte al fondo. Sí se pueden editar `amount`, `description` y
  `movement_date`.
- El cambio de importe de una transferencia a una meta cambia el progreso de la
  meta; el de una transferencia al fondo cambia el saldo del fondo. Ambos son
  cálculos derivados. Si el cambio dejaría el saldo del fondo negativo, responde
  `409 fund_correction_blocked`.
- Un retiro (`savings_withdrawal`) es **inmutable**: cualquier `PATCH` responde
  `409 withdrawal_immutable`; no se puede convertir en aporte, gasto o ingreso.
- Este endpoint no crea aportes ni retiros nuevos. Para crear un
  `savings_transfer` se usa `POST /savings-goals/{id}/contributions/` o
  `POST /savings-fund/contributions/`; para un retiro,
  `POST /savings-fund/withdrawals/`; `POST /movements/` solo crea
  `income`/`expense`.
- Error `400` si la nueva relación no respeta la forma del tipo.

### 7.5 DELETE `/movements/{id}/`

| Atributo | Valor |
| --- | --- |
| Descripción | Anula lógicamente el movimiento. Si es un aporte, reduce el progreso de la meta o el saldo del fondo. Los retiros no se pueden anular. |
| Autenticación | Sí |
| Éxito | `204 No Content` |

La anulación se ejecuta en transacción atómica y no borra la fila: fija
`voided_at`, por lo que deja de contar en listados, saldos, presupuestos,
reportes y metas. No se puede anular un movimiento de otro usuario (`404`).
Para un aporte al fondo que ya fue parcialmente consumido por retiros, si anularlo
dejaría el saldo negativo se responde `409 fund_correction_blocked` sin cambios.
Un retiro responde `409 withdrawal_immutable`; nunca se elimina silenciosamente.
Un segundo `DELETE` sobre un movimiento ya anulado responde `404 not_found`.

## 8. Presupuestos

### 8.1 GET `/budgets/`

| Atributo | Valor |
| --- | --- |
| Descripción | Lista presupuestos y calcula el consumo real del periodo. |
| Autenticación | Sí |
| Éxito | `200 OK` paginado con `BudgetResource` + `summary`. |

**Query params**

| Parámetro | Tipo | Descripción |
| --- | --- | --- |
| `period` | `YYYY-MM` | Periodo a consultar; por defecto el mes actual. |
| `category` | UUID | Filtra por categoría. |
| `page`, `page_size` | int | Paginación. |

**Response `200`**

```json
{
  "count": 4,
  "next": null,
  "previous": null,
  "results": [ { "...BudgetResource": true } ],
  "summary": {
    "period": "2026-11",
    "budgeted_total": "530000.00",
    "spent_total": "181500.00",
    "remaining_total": "348500.00",
    "exceeded_total": "0.00",
    "usage_percent": 34.25,
    "budgets_count": 4
  }
}
```

`spent_total` suma los gastos de las categorías que tienen presupuesto en el
periodo. No incluye transferencias a ahorro, retiros del fondo ni gastos de
categorías sin presupuesto.

### 8.2 POST `/budgets/`

| Atributo | Valor |
| --- | --- |
| Descripción | Crea un presupuesto mensual para una categoría de gasto. |
| Autenticación | Sí |
| Éxito | `201 Created` con `BudgetResource`. |

**Request**

```json
{
  "category_id": "c1a2b3c4-d5e6-4f70-8a91-b2c3d4e5f601",
  "period": "2026-11",
  "limit_amount": "300000.00"
}
```

| Campo | Tipo | Obligatorio | Validación |
| --- | --- | --- | --- |
| `category_id` | UUID | Sí | Categoría del usuario con `kind="expense"`. |
| `period` | `YYYY-MM` | Sí | Mes válido; se guarda como primer día. |
| `limit_amount` | string | Sí | > 0, 2 decimales. |

**Errores**: `400 validation_error`, `404 not_found`, `409 duplicate_resource`.

### 8.3 GET `/budgets/{id}/`

`200 OK` con `BudgetResource`; `404` si no existe o es de otro usuario.

### 8.4 PATCH `/budgets/{id}/`

**Request** (opcional): `limit_amount` y/o `period`. No se permite cambiar
`category_id` ni el usuario; si se necesita otra categoría, se crea otro
presupuesto. Validar el nuevo periodo y el duplicado. **Errores**: `400`, `404`,
`409`.

### 8.5 DELETE `/budgets/{id}/`

`204 No Content`. No afecta movimientos. `404` si no pertenece al usuario.

## 9. Ahorro: metas y fondo principal

Las metas (§9.1–§9.7) y el fondo principal (§9.8–§9.11) son destinos de ahorro
independientes. Un aporte pertenece a exactamente uno de los dos y nunca se
mezcla con gastos ni presupuestos.

### 9.1 GET `/savings-goals/`

| Atributo | Valor |
| --- | --- |
| Descripción | Lista metas con progreso calculado y resumen global. |
| Autenticación | Sí |
| Éxito | `200 OK` paginado con `SavingsGoalResource` + `summary`. |

**Query params**

| Parámetro | Tipo | Descripción |
| --- | --- | --- |
| `status` | `in_progress`, `completed`, `expired` | Filtro calculado. |
| `include_archived` | boolean | Por defecto `false`; `true` incluye archivadas. |
| `page`, `page_size` | int | Paginación. |

**Response `200`**

```json
{
  "count": 3,
  "next": null,
  "previous": null,
  "results": [ { "...SavingsGoalResource": true } ],
  "summary": {
    "total_saved": "4900000.00",
    "total_target": "6700000.00",
    "goals_in_progress": 1,
    "goals_completed": 1,
    "goals_expired": 1,
    "goals_total": 3
  }
}
```

`summary` considera las metas incluidas por los filtros. `total_saved` es la
suma del progreso de esas metas, no los aportes de un periodo.

### 9.2 POST `/savings-goals/`

| Atributo | Valor |
| --- | --- |
| Descripción | Crea una meta de ahorro. |
| Autenticación | Sí |
| Éxito | `201 Created` con `SavingsGoalResource`. |

**Request**

```json
{
  "name": "Fondo de Emergencia",
  "description": "Cubrir tres meses de gastos esenciales.",
  "target_amount": "3000000.00",
  "deadline": "2027-02-28"
}
```

| Campo | Tipo | Obligatorio | Validación |
| --- | --- | --- | --- |
| `name` | string | Sí | 2–100 caracteres, único entre metas activas del usuario sin distinguir mayúsculas. |
| `description` | string/null | No | Máximo 2000 caracteres; texto libre. |
| `target_amount` | string | Sí | > 0, 2 decimales. |
| `deadline` | date | Sí | Fecha válida y no anterior a la fecha de negocio actual en `America/Bogota` al crear. Al editar se acepta una fecha pasada y el estado se recalcula. |

No se aceptan `status`, `saved_amount`, `remaining_amount`, `progress_percent` ni
`archived_at` en el request; son campos calculados o de archivo. Enviarlos produce
`400 validation_error`.

**Errores**: `400 validation_error`, `409 duplicate_resource`.

### 9.3 GET `/savings-goals/{id}/`

`200 OK` con `SavingsGoalResource` para una meta del usuario, esté activa o
archivada; `archived_at` indica si está archivada. `404` si no existe o es de otro
usuario. No requiere cargar los aportes; el historial tiene su propio endpoint.

### 9.4 PATCH `/savings-goals/{id}/`

**Request**: `name`, `description`, `target_amount` y/o `deadline`. Recalcular
progreso y estado automáticamente. Si el nuevo objetivo queda por debajo de lo
ahorrado, la meta pasa a `completed`. Una meta archivada es de solo lectura y
responde `409 archived_goal`. `status`, `saved_amount` y `archived_at` son de
solo lectura; si se envían, `400`. **Errores**: `400`, `404`, `409`.

No se permite desarchivar desde este endpoint en v1.

### 9.5 DELETE `/savings-goals/{id}/`

| Atributo | Valor |
| --- | --- |
| Descripción | Archiva la meta (`archived_at = now()`). |
| Autenticación | Sí |
| Éxito | `204 No Content` |

La meta deja de aparecer en el listado por defecto, pero **sus transferencias se
conservan** y siguen contando en el ahorro histórico y en los reportes. No se
borran movimientos financieros. La operación es idempotente: si la meta ya está
archivada, responde `204` sin cambios. Si se intenta aportar o editar una meta
archivada: `409 archived_goal`.

### 9.6 GET `/savings-goals/{id}/contributions/`

| Atributo | Valor |
| --- | --- |
| Descripción | Historial de aportes (movimientos `savings_transfer`) de la meta. |
| Autenticación | Sí |
| Éxito | `200 OK` paginado con `MovementResource`. |

**Query params**: `date_from`, `date_to`, `ordering` (por defecto
`-movement_date,-created_at`), `page`, `page_size`. Devuelve solo aportes del
usuario y de esa meta. Se puede consultar el historial de una meta archivada;
solo la creación de nuevos aportes está bloqueada.

### 9.7 POST `/savings-goals/{id}/contributions/`

| Atributo | Valor |
| --- | --- |
| Descripción | Registra un aporte como `Movement` tipo `savings_transfer`. |
| Autenticación | Sí |
| Header obligatorio | `Idempotency-Key: <UUID>` |
| Éxito | `201 Created` con `SavingsContributionResource`; replay con el mismo `201` y `Idempotent-Replay: true`. |

**Request**

```json
{
  "amount": "800000.00",
  "movement_date": "2026-11-11",
  "description": "Aporte quincenal al fondo"
}
```

| Campo | Tipo | Obligatorio | Validación |
| --- | --- | --- | --- |
| `amount` | string | Sí | > 0, 2 decimales. |
| `movement_date` | date | No | Por defecto la fecha actual en `America/Bogota`. |
| `description` | string | No | Si se omite: `"Aporte a {nombre de la meta}"`. |

**Idempotencia**: el header `Idempotency-Key` es obligatorio, con operación
`create_savings_transfer`, y se aplica al movimiento creado y a la respuesta
completa (`movement` + `goal`). El registro idempotente se inserta completo en la
misma transacción que el movimiento. Un
reintento con la misma clave y payload reproduce la respuesta; una clave usada
con otro payload devuelve `409 idempotency_conflict`. No se devuelve un 409 de
«procesamiento en curso».

**Efectos transaccionales**

1. Valida que la meta exista, sea del usuario y no esté archivada.
2. Crea el `Movement` mediante `movements.services.create_savings_transfer`, que
   delega en el servicio común `persist_movement`, con
   `movement_type="savings_transfer"`, `category=null`, `savings_goal=meta`.
3. Serializa la respuesta y confirma el registro de idempotencia en la misma
   transacción.
4. Devuelve el movimiento y la meta recalculada.

No crea gasto, no toca presupuestos y no modifica totales de gasto. La operación
se ejecuta con `transaction.atomic()`. Este endpoint es uno de los dos canales de
creación de transferencias a ahorro (el otro es el fondo principal); `Movement`
sigue siendo la única fuente de verdad y no existe una tabla adicional de
aportes.

**Errores**: `400 validation_error`, `400 idempotency_key_required`,
`400 invalid_idempotency_key`, `404 not_found`, `409 archived_goal`,
`409 idempotency_conflict`.

### 9.8 GET `/savings-fund/`

| Atributo | Valor |
| --- | --- |
| Descripción | Devuelve el fondo principal del usuario. Si aún no existe, devuelve la representación con `initialized=false` y saldo `0.00`; no crea la fila. |
| Autenticación | Sí |
| Éxito | `200 OK` con `SavingsFundResource` (§3.7). |

El fondo es único por usuario y no tiene objetivo, fecha límite, progreso,
importe restante ni saldo máximo. `balance`, `total_contributed`,
`total_withdrawn`, `contributions_count`, `withdrawals_count` y las fechas se
derivan de sus movimientos activos `savings_transfer` y `savings_withdrawal`. La
respuesta incluye la representación en cero descrita en §3.7.

### 9.9 POST `/savings-fund/`

| Atributo | Valor |
| --- | --- |
| Descripción | Inicializa el fondo principal del usuario de forma idempotente. |
| Autenticación | Sí |
| Request | Sin cuerpo; se puede enviar `{}`. No requiere `Idempotency-Key` porque la operación es idempotente por naturaleza. |
| Éxito | `201 Created` la primera vez; `200 OK` en llamadas posteriores, con el mismo recurso. |

**Efectos**

1. Crea como máximo una fila `SavingsFund` por usuario (`UNIQUE (user_id)`).
2. Si dos peticiones concurrentes intentan crearlo, una gana y la otra relee el
   fondo confirmado; no se produce un segundo fondo ni un error 500.
3. El primer aporte también inicializa el fondo de forma perezosa dentro de la
   misma operación, por lo que no es obligatorio llamar antes a este endpoint.
4. No modifica movimientos, gastos, presupuestos ni metas.

**Errores**: `401 authentication_required`, `429 throttled`.

### 9.10 GET `/savings-fund/contributions/`

| Atributo | Valor |
| --- | --- |
| Descripción | Historial de aportes al fondo principal. |
| Autenticación | Sí |
| Éxito | `200 OK` paginado con `MovementResource`. |

**Query params**: `date_from`, `date_to`, `ordering` (por defecto
`-movement_date,-created_at`), `page` y `page_size`. Devuelve solo movimientos
`savings_transfer` del fondo del usuario; nunca aportes a metas, retiros ni
gastos. Si el fondo no está inicializado, devuelve una página vacía. Para el
historial completo con retiros se usa `GET /savings-fund/movements/`. Un aporte
puede anularse por `/movements/{id}/` o por el endpoint específico
`DELETE /savings-fund/contributions/{id}/`.

### 9.11 POST `/savings-fund/contributions/`

| Atributo | Valor |
| --- | --- |
| Descripción | Registra un aporte al fondo como `Movement` tipo `savings_transfer`. |
| Autenticación | Sí |
| Header obligatorio | `Idempotency-Key: <UUID>` |
| Éxito | `201 Created` con `SavingsFundContributionResource`; en un replay, el mismo `201` con `Idempotent-Replay: true`. |

**Request**

```json
{
  "amount": "250000.00",
  "movement_date": "2026-11-12",
  "description": "Aporte al fondo principal"
}
```

| Campo | Tipo | Obligatorio | Validación |
| --- | --- | --- | --- |
| `amount` | string | Sí | > 0, máximo 14 dígitos y 2 decimales. |
| `movement_date` | date | No | Por defecto la fecha actual en `America/Bogota`. |
| `description` | string | No | Si se omite: `"Aporte al fondo principal de ahorro"`. Entre 2 y 255 caracteres si se envía. |

**Idempotencia**: el header es obligatorio y la operación registrada es
`create_savings_transfer`. El fingerprint incluye la ruta, por lo que una clave
usada antes en el endpoint de aportes a metas produce
`409 idempotency_conflict`. El registro idempotente se inserta completo en la
misma transacción que el movimiento.

**Efectos transaccionales**

1. Inicializa el fondo si es el primer aporte.
2. Crea un `Movement` con `movement_type="savings_transfer"`, `category=NULL`,
   `savings_goal=NULL` y `savings_fund=fondo`.
3. Serializa el movimiento y el fondo recalculado, y confirma el registro de
   idempotencia en la misma transacción.
4. Aumenta el saldo del fondo, `total_contributed` y
   `savings_contributions` del periodo; reduce el ahorro neto y
   `available_money`; **no** altera `expense_total`, **no** consume presupuestos
   y **no** modifica ninguna meta. `net_balance` tampoco cambia.
5. `Movement` sigue siendo la única fuente de verdad; no existe una tabla de
   aportes al fondo.

Un retiro del fondo tiene su propio endpoint (§9.13) y nunca se modela como un
aporte negativo. La anulación de un aporte no crea un retiro compensatorio:
solo marca `voided_at` y revierte sus efectos.

**Errores**: `400 validation_error`, `400 idempotency_key_required`,
`400 invalid_idempotency_key`, `401 authentication_required`,
`409 idempotency_conflict`.

### 9.12 GET `/savings-fund/movements/`

| Atributo | Valor |
| --- | --- |
| Descripción | Historial combinado de aportes y retiros del fondo principal. |
| Autenticación | Sí |
| Éxito | `200 OK` paginado con `MovementResource`. |

**Query params**: `movement_type` (`savings_transfer` o `savings_withdrawal`),
`date_from`, `date_to`, `ordering` (por defecto `-movement_date,-created_at`),
`page` y `page_size`. Cada elemento distingue el tipo y muestra `amount`, fecha y
`description` (motivo en retiros). Solo devuelve movimientos activos del fondo
del usuario autenticado; nunca incluye aportes a metas, anulados ni filas de otro
usuario. Si el fondo no está inicializado, devuelve una página vacía.

**Errores**: `400 validation_error` por filtro inválido, `401`.

### 9.13 POST `/savings-fund/withdrawals/`

| Atributo | Valor |
| --- | --- |
| Descripción | Registra un retiro del fondo como `Movement` tipo `savings_withdrawal`. |
| Autenticación | Sí |
| Header obligatorio | `Idempotency-Key: <UUID>` |
| Éxito | `201 Created` con `SavingsFundContributionResource`; replay con el mismo `201` y `Idempotent-Replay: true`. |

**Request**

```json
{
  "amount": "180000.00",
  "description": "Reparación de emergencia del hogar",
  "movement_date": "2026-11-14"
}
```

| Campo | Tipo | Obligatorio | Validación |
| --- | --- | --- | --- |
| `amount` | string | Sí | > 0, máximo 14 dígitos y 2 decimales; además ≤ saldo actual del fondo. |
| `description` | string | **Sí** | Motivo del retiro, entre 2 y 255 caracteres; se persiste y se devuelve en el historial. |
| `movement_date` | date | No | Por defecto la fecha actual en `America/Bogota`. |

No se acepta `savings_fund_id`, `fund_id`, `user` ni `movement_type`: el fondo
siempre es el del usuario autenticado y el tipo lo fija el servidor. Tampoco se
acepta `category_id` ni `savings_goal_id`.

**Efectos transaccionales**

1. Inicializa el fondo si aún no existe.
2. Bloquea la fila del fondo (`SELECT ... FOR UPDATE`), calcula el saldo activo
   y valida `amount <= balance` antes de insertar. Dos retiros concurrentes se
   serializan y no producen sobregiro.
3. Crea el `Movement` con `movement_type="savings_withdrawal"`,
   `category=NULL`, `savings_goal=NULL` y `savings_fund=fondo`.
4. Reduce `balance` y aumenta `available_money`. Reduce `savings_total` neto y
   `savings_accumulated`. **No** altera `income_total`, `expense_total`,
   `net_balance`, presupuestos, metas ni las secciones Necesidades/Deseos.
5. Inserta el registro idempotente completo en la misma transacción. La
   operación registrada es `create_savings_withdrawal`; la misma clave con otro
   payload devuelve `409 idempotency_conflict`.

El retiro es **append-only**. No se puede editar ni eliminar: `PATCH` y `DELETE`
sobre su movimiento responden `409 withdrawal_immutable`. No se crea un ingreso,
gasto ni aporte compensatorio.

**Errores**: `400 validation_error`, `400 insufficient_funds`,
`400 idempotency_key_required`, `400 invalid_idempotency_key`,
`401 authentication_required`, `409 idempotency_conflict`.

### 9.14 DELETE `/savings-fund/contributions/{id}/`

| Atributo | Valor |
| --- | --- |
| Descripción | Anula un aporte al fondo registrado por error. No es un retiro. |
| Autenticación | Sí |
| Éxito | `204 No Content` |
| Errores | `404 not_found`, `409 fund_correction_blocked` |

Identifica el aporte por su `Movement.id` dentro del fondo del usuario; un ID de
otro usuario, un retiro, un aporte a meta o un aporte ya anulado responde `404`.
No se exige cuerpo y no se crea un movimiento compensatorio.

Efectos: fija `voided_at`, reduce `balance`, `total_contributed`,
`contributions_count` y `savings_contributions`; aumenta `available_money` y el
ahorro histórico neto se recalcula. **No** altera `expense_total`, `net_balance`,
presupuestos ni metas. Si el saldo actual es menor que el importe del aporte
(porque ya hubo retiros), responde `409 fund_correction_blocked` sin modificar
nada. La fila permanece en `Movement.all_objects` para auditoría.

**Errores**: `401 authentication_required`, `404 not_found`,
`409 fund_correction_blocked`.

## 10. Dashboard

### 10.1 GET `/dashboard/summary/`

| Atributo | Valor |
| --- | --- |
| Descripción | Resumen financiero del mes para la pantalla Dashboard. |
| Autenticación | Sí |
| Éxito | `200 OK` |

**Query params**

| Parámetro | Tipo | Default | Descripción |
| --- | --- | --- | --- |
| `period` | `YYYY-MM` | mes actual | Mes del resumen. |
| `recent_limit` | int | 5 | Movimientos recientes a devolver (1–20). |

**Response `200`**

```json
{
  "period": {
    "value": "2026-11",
    "from": "2026-11-01",
    "to": "2026-11-30"
  },
  "summary": {
    "income_total": "2450000.00",
    "expense_total": "1120000.00",
    "savings_contributions": "300000.00",
    "savings_withdrawals": "0.00",
    "savings_total": "300000.00",
    "net_balance": "1330000.00",
    "available_money": "1030000.00",
    "savings_accumulated": "2900000.00"
  },
  "budget_summary": {
    "budgeted_total": "530000.00",
    "spent_total": "181500.00",
    "remaining_total": "348500.00",
    "exceeded_total": "0.00",
    "usage_percent": 34.25,
    "budgets_count": 4
  },
  "rule_503020": {
    "base_income": "2450000.00",
    "sections": [
      {
        "key": "needs",
        "label": "Necesidades",
        "percentage": 50,
        "actual_percent": 30.0,
        "actual_amount": "735000.00",
        "recommended_amount": "1225000.00",
        "difference_percent": -20.0,
        "difference_amount": "-490000.00"
      },
      {
        "key": "wants",
        "label": "Deseos",
        "percentage": 30,
        "actual_percent": 12.0,
        "actual_amount": "294000.00",
        "recommended_amount": "735000.00",
        "difference_percent": -18.0,
        "difference_amount": "-441000.00"
      },
      {
        "key": "savings",
        "label": "Ahorro",
        "percentage": 20,
        "actual_percent": 12.24,
        "actual_amount": "300000.00",
        "recommended_amount": "490000.00",
        "difference_percent": -7.76,
        "difference_amount": "-190000.00"
      }
    ],
    "unclassified_expense": "91000.00"
  },
  "recent_movements": [ { "...MovementResource": true } ]
}
```

`savings_contributions` = aportes brutos del mes a metas y al fondo principal.
`savings_withdrawals` = retiros brutos del fondo en el mes.
`savings_total` = ahorro neto del mes (`savings_contributions - savings_withdrawals`).
`savings_accumulated` = todos los aportes históricos menos todos los retiros
históricos, no solo del mes. `available_money` = ingresos − gastos − aportes +
retiros del mes; `net_balance` = ingresos − gastos (no resta ahorro). El saldo
del fondo se consulta en `GET /savings-fund/`; no se reconstruye desde el
Dashboard. El periodo es el mes calendario completo y usa los mismos límites y
fórmulas que Reportes.

Si no hay ingresos, las tres secciones devuelven `actual_percent = 0`,
`recommended_amount = "0.00"` y `difference_percent = 0`; los importes reales
siguen visibles. Si una sección supera el porcentaje recomendado, la diferencia
es positiva y no se recorta.

## 11. Reportes

### 11.1 GET `/reports/overview/`

| Atributo | Valor |
| --- | --- |
| Descripción | Datos consolidados para los gráficos y la regla 50/30/20. |
| Autenticación | Sí |
| Éxito | `200 OK` |

**Query params**

| Parámetro | Tipo | Default | Descripción |
| --- | --- | --- | --- |
| `period` | enum | `current_month` | `current_month`, `previous_month`, `last_3_months`, `last_6_months`, `current_year`, `custom`. |
| `from` | date | — | Obligatorio si `period=custom`. |
| `to` | date | — | Obligatorio si `period=custom`; debe ser ≥ `from`. |

Los presets mensuales usan **meses calendario completos**:

- `current_month`: primer y último día del mes actual.
- `previous_month`: primer y último día del mes anterior.
- `last_3_months`: primer día del mes actual − 2 meses hasta el último día del
  mes actual.
- `last_6_months`: primer día del mes actual − 5 meses hasta el último día del
  mes actual.
- `current_year`: 1 de enero al 31 de diciembre del año actual.
- `custom`: rango inclusivo `from`–`to`; puede ser parcial y se calcula
  exactamente sobre ese rango.

`current_month` **no termina hoy**. Incluye movimientos futuros registrados
dentro del mes. El Dashboard usa el mismo mes calendario completo y las mismas
fórmulas. Los rangos se interpretan con fechas de negocio en `America/Bogota` y
límites inclusivos `movement_date >= from AND movement_date <= to`.

**Response `200`**

```json
{
  "period": {
    "preset": "current_month",
    "from": "2026-11-01",
    "to": "2026-11-30",
    "label": "Mes actual"
  },
  "summary": {
    "income_total": "2450000.00",
    "expense_total": "1120000.00",
    "savings_contributions": "300000.00",
    "savings_withdrawals": "0.00",
    "savings_total": "300000.00",
    "net_balance": "1330000.00",
    "available_money": "1030000.00"
  },
  "monthly": [
    {
      "period": "2026-11",
      "income_total": "2450000.00",
      "expense_total": "1120000.00",
      "savings_contributions": "300000.00",
      "savings_withdrawals": "0.00",
      "savings_total": "300000.00",
      "net_balance": "1330000.00",
      "available_money": "1030000.00"
    }
  ],
  "expenses_by_category": [
    {
      "category": {
        "id": "c1a2b3c4-d5e6-4f70-8a91-b2c3d4e5f601",
        "name": "Alimentación"
      },
      "amount": "181500.00",
      "percentage": 16.2
    }
  ],
  "balance_evolution": [
    {
      "period": "2026-11",
      "net_balance": "1330000.00",
      "accumulated_net_balance": "1330000.00",
      "available_money": "1030000.00",
      "accumulated_available_money": "1030000.00"
    }
  ],
  "rule_503020": {
    "base_income": "2450000.00",
    "sections": [
      {
        "key": "needs",
        "label": "Necesidades",
        "percentage": 50,
        "actual_percent": 30.0,
        "actual_amount": "735000.00",
        "recommended_amount": "1225000.00",
        "difference_percent": -20.0,
        "difference_amount": "-490000.00"
      },
      {
        "key": "wants",
        "label": "Deseos",
        "percentage": 30,
        "actual_percent": 12.0,
        "actual_amount": "294000.00",
        "recommended_amount": "735000.00",
        "difference_percent": -18.0,
        "difference_amount": "-441000.00"
      },
      {
        "key": "savings",
        "label": "Ahorro",
        "percentage": 20,
        "actual_percent": 12.24,
        "actual_amount": "300000.00",
        "recommended_amount": "490000.00",
        "difference_percent": -7.76,
        "difference_amount": "-190000.00"
      }
    ],
    "unclassified_expense": "91000.00"
  }
}
```

**Reglas de contenido**

- `expenses_by_category` solo incluye movimientos `expense`; las transferencias
  a ahorro y los retiros del fondo no aparecen porque no tienen categoría y no
  son gasto.
- `monthly` rellena los meses sin movimientos con ceros para que el gráfico no
  tenga huecos. Para `custom` parcial, el mes inicial/final puede cubrir solo la
  parte solicitada. `savings_total` es neto y los brutos
  `savings_contributions`/`savings_withdrawals` se envían por separado.
- `balance_evolution` acumula el balance neto del rango; `available_money` y
  `accumulated_available_money` usan ingresos − gastos − aportes + retiros. La
  acumulación empieza en cero al inicio del rango; no es un saldo bancario ni
  arrastra meses anteriores.
- `rule_503020` usa como base el total de ingresos del rango. La sección Ahorro
  usa el ahorro neto (aportes a metas y fondo menos retiros del fondo), puede ser
  negativo si los retiros superan los aportes, y se excluye de
  necesidades/deseos.
- Los gastos de categorías sin `rule_503020_group` se informan en
  `unclassified_expense` y no se reparten artificialmente.
- Si no hay ingresos, todos los porcentajes de la regla son `0`, los
  recomendados son `0` y las diferencias son `0`; no se usa el gasto como base.
- Si una sección supera el porcentaje recomendado, `difference_percent` es
  positivo; no se recorta ni se genera un error.

**Errores**: `400 validation_error` por rango inválido o preset desconocido.

## 12. Correspondencia con el frontend

El frontend está integrado con la API real. Los contextos y componentes consumen
los recursos del contrato y `services/adapters.js` traduce los nombres en inglés
y los importes string a la interfaz en español. La API mantiene nombres en inglés;
el adaptador traduce en ambos sentidos sin cambiar el contrato financiero.

| Frontend | API |
| --- | --- |
| `name` (registro) | `full_name` |
| `nombre` / `descripcion` | `description` |
| `valor` / `monto` | `amount` (string decimal) |
| `tipo: "ingreso"` | `movement_type: "income"` |
| `tipo: "gasto"` | `movement_type: "expense"` |
| aporte a meta | `movement_type: "savings_transfer"` |
| aporte al fondo | `movement_type: "savings_transfer"` con `savings_fund` |
| retiro del fondo | `movement_type: "savings_withdrawal"` con `description` = motivo |
| `tipo` de movimiento de ahorro | `movement_type` distingue aporte y retiro |
| `categoria` (nombre) | `category.id` + objeto `category` en respuesta |
| `mes: "YYYY-MM"` | `period: "YYYY-MM"` |
| `limite` | `limit_amount` |
| `objetivo` | `target_amount` |
| `ahorrado` | `saved_amount` (calculado) |
| `fechaLimite` | `deadline` |
| `aportes` | endpoint de contribuciones / movimientos |
| `fondo`, `saldoFondo` | `savings_fund` / `balance`; historial en `/savings-fund/movements/` |
| `estado: "en-progreso"` | `status: "in_progress"` |
| `estado: "completada"` | `status: "completed"` |
| `estado: "vencida"` | `status: "expired"` |
| `normal` / `alerta` / `superado` | `normal` / `warning` / `exceeded` |
| refresh en memoria/localStorage | cookie `HttpOnly`; access en memoria |
| `disponible` actual | `available_money` (resta aportes netos; suma retiros) |

El adaptador también:

- envía `credentials: "include"` para las llamadas a `/auth/refresh/` y
  `/auth/logout/`;
- lee la cookie `csrftoken` y envía `X-CSRFToken` en refresh/logout;
- genera un UUID nuevo por cada acción de creación de ingreso/gasto, aporte o
  retiro y lo reutiliza solo al reintentar esa misma acción; el motivo del retiro
  se envía en `description` y es obligatorio;
- ajusta los presets de Reportes al último día del mes, no a la fecha actual;
- no guarda el refresh token en `localStorage` ni en `sessionStorage`;
- distingue en el historial del fondo aportes y retiros, y solo ofrece anulación
  de aportes; los retiros no muestran acción de eliminación.

## 13. Decisiones pendientes (no bloqueantes)

1. **Versionado de términos y privacidad.** El MVP registra
   `terms_accepted_at`, pero no la versión aceptada. Si legal exige demostrar la
   versión, se añadirá al `User` y al payload de registro; no cambia los cálculos
   financieros.
2. **Retención legal y purga física.** El MVP desactiva o anonimiza la cuenta y
   conserva la historia. Una purga física futura requiere un plazo legal y un
   proceso administrativo transaccional que no deje movimientos sin propietario.

Ninguna de estas decisiones cambia las rutas ni las fórmulas del MVP. El
versionado, si se exige, solo añadiría campos al registro y a `User`; la purga
física sería un proceso administrativo fuera de la API pública. La documentación
de modelo, API y reglas está alineada en las decisiones oficiales.

## M?dulo de suscripciones (Fase 3 - implementado parcialmente, sin bloqueo financiero global)

> Estado: endpoints implementados localmente (Fase 3). **No activa bloqueo global financiero** (HasActiveSubscription no se aplica a endpoints financieros existentes). Requiere aprobaci?n PostgreSQL de Fase 2 (gate overrideado por instrucci?n expl?cita del usuario).

### Convenciones
- Auth: Bearer access token (JWT), salvo donde se indique.
- Permisos usuario: IsActiveAccount (autenticado, cuenta activa, no anonimizada). No requiere suscripci?n activa para consultar estado propio.
- Permisos admin: IsAuthenticated + IsAdminRole (is_staff=true, D-03 pendiente para endurecer rol m?nimo).
- Errores: formato est?ndar {"error": {code,message,details,request_id}}.
- Los pagos de suscripci?n **no** crean movimientos financieros (Movement).

### Endpoints usuario

#### GET /api/v1/subscriptions/me/
- Auth: s?.
- Descripci?n: estado de suscripci?n propia y evaluaci?n de acceso.
- Respuesta 200:
`json
{
  "has_subscription": true,
  "status": "pending|active|expired|suspended|canceled|null",
  "access_allowed": false,
  "access_state": "pending|active|expired|suspended|canceled|subscription_missing|account_inactive|password_change_required|terms_required",
  "access_reason": "string|null",
  "coverage_start": "YYYY-MM-DD|null",
  "coverage_end": "YYYY-MM-DD|null",
  "days_remaining": 0,
  "message": "string|null",
  "latest_payment": { "id":"uuid","status":"pending|approved|rejected|voided","method":"nequi|cash","source":"user_report|admin_manual","amount":"10000.00","currency":"COP","reference":"","reported_paid_at":"YYYY-MM-DD|null","period_start":"YYYY-MM-DD|null","period_end":"YYYY-MM-DD|null","created_at":"...","approved_at":"...|null","rejected_at":"...|null" }
}
`

#### GET /api/v1/subscriptions/me/payments/
- Auth: s?.
- Descripci?n: lista pagos propios (orden desc por created_at). [] si no hay suscripci?n.
- Respuesta 200: arreglo de pagos propios (campos p?blicos; sin motivos internos admin).

#### POST /api/v1/subscriptions/me/payments/
- Auth: s?.
- Descripci?n: reporta pago manual (queda pending, no activa suscripci?n).
- Body:
`json
{ "method": "nequi|cash", "reference": "opcional", "note": "opcional", "reported_paid_at": "YYYY-MM-DD|null" }
`
- Validaciones: m?todo v?lido; 
eported_paid_at no futura; una suscripci?n pendiente por usuario (409 pending_payment_exists); referencia duplicada activa (409 duplicate_payment_reference).
- Respuesta 201: pago creado (estado pending).
- Errores: 400 validaci?n, 401/403 auth, 404 subscription_not_found, 409 conflicto.

#### GET /api/v1/subscriptions/me/events/
- Auth: s?.
- Descripci?n: eventos visibles propios (m?x 100, desc). Campos: id,event_type,message,created_at. No expone metadata interna.

### Endpoints administrativos

> Requieren is_staff (D-03 pendiente). No exponen datos financieros personales (movimientos/presupuestos/ahorros/metas).

#### GET /api/v1/admin/subscriptions/
- Lista suscripciones. Filtros query: status, user_id.

#### GET /api/v1/admin/subscriptions/{id}/
- Detalle administrativo de suscripci?n.

#### GET /api/v1/admin/subscriptions/{id}/payments/
- Historial de pagos de la suscripci?n.

#### POST /api/v1/admin/subscriptions/{id}/payments/
- Registra pago manual admin (pending).
- Body: {method, reference?, note?, review_note?, reported_paid_at?, amount?, amount_override_reason?}.
- Si mount difiere del plan activo, requiere mount_override_reason.

#### POST /api/v1/admin/subscription-payments/{id}/approve/
- Aprueba pago pendiente. Body: {review_note?}.
- Idempotente si ya est? aprobado. 409 si transici?n inv?lida/cancelada/solape.

#### POST /api/v1/admin/subscription-payments/{id}/reject/
- Rechaza pago pendiente. Body: {reason, review_note?}.

#### POST /api/v1/admin/subscription-payments/{id}/void/
- Anula ?ltimo pago aprobado. Body: {reason}.
- 409 si no es el ?ltimo o hay extensi?n posterior.

#### POST /api/v1/admin/subscriptions/{id}/suspend/
- Suspende suscripci?n. Body: {reason, user_message}.

#### POST /api/v1/admin/subscriptions/{id}/reactivate/
- Reactiva suscripci?n suspendida expl?citamente. Body: {reason?}.

#### POST /api/v1/admin/subscriptions/{id}/extensions/
- Crea extensi?n manual. Body: {days, reason}. days en [-365..365], != 0.

#### GET /api/v1/admin/subscriptions/{id}/audit/
- Auditor?a admin asociada a la suscripci?n (m?x 100).

### Seguridad / notas
- No se activ? bloqueo global de endpoints financieros existentes.
- No se us? IdempotencyRecord para nuevas operaciones (no se ampliaron choices; pendiente justificar migraci?n).
- No hay endpoints de bootstrap D-01/backfill/reconciliaci?n.
- Decisiones pendientes afectan comportamiento final: D-03, D-05, D-08, D-13, D-15.


## Idempotencia de suscripciones (Fase 5.3/5.4)

### Endpoints que requieren `Idempotency-Key`
- `POST /api/v1/subscriptions/me/payments/` (`report_subscription_payment`)
- `POST /api/v1/admin/subscriptions/{id}/payments/` (`register_subscription_admin_payment`)
- `POST /api/v1/admin/subscriptions/{id}/extensions/` (`create_subscription_extension`)

### Contrato
- Header: `Idempotency-Key: <UUID>` (obligatorio en endpoints protegidos).
- Formato: UUID v?lido; inv?lido/ausente => error de validaci?n (`invalid_idempotency_key` / `idempotency_key_required`).
- Alcance: por usuario autenticado + clave. No reusable entre usuarios.
- Fingerprint: SHA-256 de m?todo + operaci?n + path normalizado + body JSON can?nico.
- Misma clave + mismo usuario + misma operaci?n + mismo payload => **replay** de la respuesta original (mismo status/body).
- Replay: header `Idempotent-Replay: true`.
- Misma clave con payload/operaci?n/fingerprint diferente => **409** `idempotency_conflict`.
- Concurrencia: `UNIQUE(user,idempotency_key)` + transacci?n; el perdedor re-lee registro del ganador y devuelve replay/conflicto.
- Errores de validaci?n/500 no se almacenan como ?xito.

### Frontend
- `api.postIdempotente()` genera UUID por intenci?n y reutiliza la misma clave en reintentos de red/5xx de la misma llamada.
- No generar nueva clave en reintento de la misma intenci?n; s? generar nueva clave para una intenci?n nueva.

### TTL / retenci?n (pol?tica aprobada Fase 5.5)
- `create_subscription_extension`: `expires_at = NULL` (sin expiraci?n autom?tica). El registro nunca se elimina por TTL/purge.
- `report_subscription_payment`: 365 d?as.
- `register_subscription_admin_payment`: 365 d?as.
- Operaciones de movimientos financieros (`create_income_expense`, `create_savings_transfer`, `create_savings_withdrawal`): `IDEMPOTENCY_TTL_HOURS` (default 24h).
- `run_idempotent` elimina registros expirados solo cuando `expires_at` no es NULL y ya venci?.
- `purge_expired_records()` solo elimina registros con `expires_at IS NOT NULL AND expires_at <= now`.
- **Consecuencia controlada**: extensiones no pueden duplicarse por reutilizaci?n tard?a de la misma clave; pagos de suscripci?n quedan protegidos 365 d?as; movimientos mantienen ventana corta.
