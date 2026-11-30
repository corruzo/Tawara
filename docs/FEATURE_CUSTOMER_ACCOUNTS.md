# Diseño técnico — Consumos y cuentas de clientes

**Estado:** Diseño propuesto, listo para revisión técnica antes de implementar.
**Etapa:** 3 — diseño de arquitectura de la primera función comercial.
**Rama:** `feat/customer-ledger-architecture`
**Base revisada:** `main` (monolito local-first, FastAPI/Jinja, SQLite, Python 3.12).
**Alcance:** Clientes, catálogo mínimo, consumos, pagos/abonos, saldo e historial. No implementa todavía código de negocio.

> Este documento es una especificación de ingeniería, no una afirmación de que el módulo ya exista. Los nombres de tablas, permisos y reglas son propuestos; deben convertirse en código y migraciones con pruebas en la siguiente etapa.

## 1. Objetivo del módulo

Eliminar los registros manuales de consumos y cuentas de clientes y reducir los pasos del empleado. Un operador debe poder localizar o crear un cliente, registrar un consumo con pocos controles, cobrar/abonar y consultar la cuenta sin cálculos manuales.

**Objetivos de calidad**
- Correctitud financiera: ninguna operación duplica, pierde o modifica silenciosamente un movimiento.
- Auditabilidad: toda operación financiera tiene autor, hora UTC, motivo/metadata y un movimiento inmutable.
- Offline-first: todas las operaciones funcionan en la instalación local sin Internet.
- LAN multiusuario: solicitudes concurrentes se serializan al modificar una cuenta y conservan consistencia.
- UI: formularios cortos, búsqueda rápida, estados normalizados y responsive; usar el Design System compartido cuando la rama de UI esté integrada.
- Bajo consumo: HTML server-rendered; JavaScript solo para mejora progresiva; paginación server-side; sin polling permanente.

## 2. Alcance de la primera entrega

### Incluido
1. Crear, buscar, ver y editar datos básicos de clientes; activar/desactivar sin borrar historial.
2. Catálogo mínimo de productos consumibles: nombre, código opcional, precio y estado. Sin stock/inventario.
3. Registrar consumo de uno o varios productos y cantidades; snapshot del nombre, precio y total en el consumo.
4. Registrar pago/abono, incluyendo efectivo, transferencia u otro método seleccionado; método y referencia opcional.
5. Cuenta de cliente: balance, movimientos, filtros, detalle de consumo/pago y estado (a favor, debe, saldada).
6. Reversión autorizada de consumo o pago, nunca edición o eliminación de movimientos originales.
7. Historial y auditoría con actor y trazabilidad.
8. Idempotencia de comandos de escritura y protección contra doble envío.
9. Permisos por rol y respuestas de error de negocio claras.

### Fuera de alcance deliberado (MVP)
- Control de inventario, lotes, merma, costo, compras y proveedores.
- Caja/turno, arqueo, apertura/cierre de caja, conciliación de efectivo.
- Facturación fiscal, impresión fiscal, impuestos y exportaciones contables.
- Descuentos promocionales, precios por cliente, crédito límite, aprobación de deuda, cuotas.
- Multi-sucursal, sincronización cloud, operación offline independiente por tablet, licencias.
- Notificaciones push, WebSocket y SSE. La pantalla se actualiza tras la respuesta; SSE se evalúa cuando exista una necesidad comprobada.
- Gestión de moneda/precios VES nativos en catálogo. El catálogo y las cuentas usan moneda base USD en la primera entrega; los pagos podrán recibirse en USD o VES con tasa capturada por operación.

Estos límites evitan que la primera función se convierta en inventario, caja o ERP antes de validar el flujo de cuentas.

## 3. Modelo monetario y reglas de saldo

### Moneda de cuenta
- Moneda base inicial de la instalación: **USD**.
- Todos los productos se configuran en USD, con precio en centavos (integer).
- Los pagos se aceptan en USD o VES. Para VES se exige tasa explícita de bolívares por USD capturada en el momento de la operación; no se consulta un proveedor externo ni se usa una tasa futura.
- Cada movimiento conserva moneda y monto original, tasa aplicada, valor convertido y moneda de cuenta; el historial nunca recalcula con una tasa actual.
- Las cantidades monetarias se manejan con integer minor units y/o `Decimal`, nunca `float`. USD/VES se almacenan con 2 decimales para MVP; validar la escala de moneda en un helper único.
- Redondeo de conversión: `ROUND_HALF_UP` al minor unit de cuenta. Tasa guardada con precisión definida (propuesta: 6 decimales) como string decimal o integer escalado; no float.

### Signo de saldo (regla única)
- Balance **positivo**: dinero a favor del cliente (prepago/crédito disponible).
- Balance **negativo**: deuda del cliente.
- Balance **cero**: cuenta saldada.
- Consumo: ledger entry negativo.
- Pago/abono: ledger entry positivo.
- Reversión: ledger entry con signo opuesto al original, enlazada al original y con razón; original permanece.
- Ajuste manual: entry positiva o negativa, solo Supervisor/Owner, motivo obligatorio y auditoría.

Ejemplo: abono USD 20 (+20), consumo USD 8 (-8), consumo USD 15 (-15), pago USD 3 (+3) => saldo USD 0. No existe edición directa de saldo desde UI.

### Validaciones financieras
- Cantidad de producto > 0; límites razonables por petición configurable y validado servidor.
- Precio de producto no negativo; el precio se lee al iniciar el comando y se snapshot en cada línea.
- Consumo no puede tener cero líneas ni cantidades no válidas.
- Reversión única por movimiento original (si se admite reversión parcial en el futuro, será un caso de uso distinto).
- Pago: monto recibido > 0; currency permitida; método de pago requerido; tasa requerida y positiva para VES.
- Ajuste: razón obligatoria; no se permiten ajustes sin permiso.
- Los productos y clientes inactivos no se ofrecen en nuevo consumo; el historial se conserva.
- No bloquear deuda en MVP. El cliente puede pasar de saldo a favor a negativo. El límite de crédito es futura configuración explícita, no una condición implícita.

## 4. Entidades y límites

### Customer
- `CustomerId` UUID/ULID estable (texto); no ID autoincremental expuesto en URL.
- Nombre requerido; búsqueda por nombre normalizado.
- Teléfono opcional, notas opcionales; no guardar datos personales innecesarios.
- Estado activo/inactivo; timestamps UTC.
- No eliminar hard-delete; desactivación conserva referencias.

### Product
- `ProductId`, nombre, código opcional único si se define, precio USD minor units, activo, timestamps.
- No contiene stock ni lógica de inventario.
- Precio mutable por comando administrativo; consumo conserva snapshot de precio/nombre.

### CustomerAccount
- Una cuenta por cliente, moneda base USD en MVP.
- Balance cacheado integer minor units, actualizado solo dentro de la misma transacción que el ledger.
- Balance no editable por CRUD; fuente de verdad es ledger.
- `version` opcional para optimistic checks; SQLite serializa escritores con BEGIN IMMEDIATE, pero la versión ayuda a detectar stale UI.

### Consumption
- Cabecera con ID, account/customer, timestamp UTC, actor, idempotency key, total minor units y estado por reversión (derivado o relación).
- Items: product ID, snapshot de nombre, quantity (integer en MVP), unit price minor, line total minor.
- La suma de líneas debe igualar total; la cabecera y items son inmutables después de registrar.
- La reversión se representa con registro de reversal, no cambiando el consumo original.

### Payment
- ID, account, timestamp UTC, actor, amount received in original currency/minor units, currency (USD/VES), FX rate snapshot, converted account amount, payment method, reference optional, idempotency key.
- No guardar datos de tarjeta ni credenciales de transferencia.
- Un pago no es automáticamente una venta ni una caja: es un abono a cuenta. El flujo de caja queda fuera de MVP.

### AccountLedgerEntry (libro de movimientos)
- ID estable, account ID, timestamp UTC, signed amount minor in account currency, entry type, source entity reference, actor, idempotency key, reversal-of ID (nullable), reason/metadata.
- Solo insertar; prohibir UPDATE/DELETE con triggers SQLite.
- Unique idempotency key (scope: installation/module operation).
- Una operación financiera y su entry, cache balance, auditoría y evento outbox (si se implementa) deben persistirse en la misma transacción.
- Índice por account+timestamp/id y por actor/tipo si las consultas lo necesitan.

### Audit
- Reutilizar la cadena de auditoría existente. Registrar eventos de negocio sin incluir PIN, hash de secretos, token de sesión ni payloads personales completos.
- Eventos mínimos: customer_created/updated/disabled, product_created/updated/disabled, consumption_posted, payment_posted, account_adjustment, consumption_reversed, payment_reversed.
- Actor, entity ID, operation ID, timestamp y campos de delta mínimos. Auditoría y movimiento deben confirmar o rollback juntos.

## 5. Esquema relacional propuesto (migraciones futuras)

No crear ni ejecutar migraciones en esta etapa. El diseño asume el siguiente conjunto; simplificar tablas solo si la normalización no pierde auditabilidad.

### `customer`
- `id TEXT PRIMARY KEY`
- `name TEXT NOT NULL`
- `normalized_name TEXT NOT NULL`
- `phone TEXT NULL`
- `notes TEXT NULL`
- `is_active INTEGER NOT NULL CHECK (is_active IN (0,1))`
- `created_at_utc TEXT NOT NULL`, `updated_at_utc TEXT NOT NULL`
- Index `normalized_name`; index active+normalized_name.

### `product`
- `id TEXT PRIMARY KEY`
- `name TEXT NOT NULL`
- `sku TEXT NULL UNIQUE`
- `price_minor INTEGER NOT NULL CHECK(price_minor >= 0)`
- `currency TEXT NOT NULL CHECK(currency = 'USD')` (MVP)
- `is_active INTEGER NOT NULL CHECK (is_active IN (0,1))`
- timestamps; index active+name.

### `customer_account`
- `id TEXT PRIMARY KEY`
- `customer_id TEXT NOT NULL UNIQUE REFERENCES customer(id)`
- `currency TEXT NOT NULL CHECK(currency = 'USD')`
- `balance_minor INTEGER NOT NULL DEFAULT 0`
- `version INTEGER NOT NULL DEFAULT 0`
- `created_at_utc TEXT NOT NULL`, `updated_at_utc TEXT NOT NULL`

### `consumption`
- `id TEXT PRIMARY KEY`
- `account_id TEXT NOT NULL REFERENCES customer_account(id)`
- `total_minor INTEGER NOT NULL CHECK(total_minor > 0)`
- `occurred_at_utc TEXT NOT NULL`
- `created_by INTEGER NOT NULL REFERENCES user(id)`
- `idempotency_key TEXT NOT NULL UNIQUE`
- `note TEXT NULL`
- `reversal_entry_id TEXT NULL UNIQUE` (prefer reversal relationship table if schema requires avoiding circular references)

### `consumption_item`
- `id TEXT PRIMARY KEY`
- `consumption_id TEXT NOT NULL REFERENCES consumption(id)`
- `product_id TEXT NULL REFERENCES product(id)` (nullable only to preserve snapshot after future product removal; products should be soft-disabled)
- `product_name_snapshot TEXT NOT NULL`
- `quantity INTEGER NOT NULL CHECK(quantity > 0)`
- `unit_price_minor INTEGER NOT NULL CHECK(unit_price_minor >= 0)`
- `line_total_minor INTEGER NOT NULL CHECK(line_total_minor >= 0)`
- check `line_total_minor = quantity * unit_price_minor`; verify integer overflow bounds in application layer.
- Index consumption_id.

### `payment`
- `id TEXT PRIMARY KEY`
- `account_id TEXT NOT NULL REFERENCES customer_account(id)`
- `amount_received_minor INTEGER NOT NULL CHECK(amount_received_minor > 0)`
- `received_currency TEXT NOT NULL CHECK(received_currency IN ('USD','VES'))`
- `fx_rate_scaled INTEGER NULL` (required when VES; scale documented constant)
- `account_credit_minor INTEGER NOT NULL CHECK(account_credit_minor > 0)`
- `method TEXT NOT NULL` (enum allowlist)
- `reference TEXT NULL`
- `occurred_at_utc TEXT NOT NULL`
- `created_by INTEGER NOT NULL REFERENCES user(id)`
- `idempotency_key TEXT NOT NULL UNIQUE`
- `note TEXT NULL`

### `account_ledger_entry`
- `id TEXT PRIMARY KEY`
- `account_id TEXT NOT NULL REFERENCES customer_account(id)`
- `entry_type TEXT NOT NULL CHECK (...)`
- `signed_amount_minor INTEGER NOT NULL CHECK(signed_amount_minor <> 0)`
- `currency TEXT NOT NULL CHECK(currency = 'USD')`
- `source_type TEXT NOT NULL`, `source_id TEXT NOT NULL`
- `actor_user_id INTEGER NOT NULL REFERENCES user(id)`
- `occurred_at_utc TEXT NOT NULL`
- `idempotency_key TEXT NOT NULL UNIQUE`
- `reversal_of_entry_id TEXT NULL REFERENCES account_ledger_entry(id)`
- `reason TEXT NULL`
- Unique reversal-of entry to prevent double reversal.
- Index account+occurred_at+id; index source_type+source_id.

### Reversal and adjustment
Prefer a small `account_operation` or dedicated `account_adjustment` / `account_reversal` table to store required reason, supervisor authorization, original operation ID, and reversal metadata. Ledger entry is the authoritative signed balance movement. A reversal must not be partial in MVP and must be unique per original ledger entry.

### Referential and transaction constraints
- Foreign keys ON; unique operation/idempotency keys.
- Enforce valid entry types, positive amount on source consumption/payment, negative on consumption ledger, positive on payment ledger.
- Database triggers prevent ledger updates/deletes.
- Do not rely solely on CHECK constraints for derived arithmetic or cross-table totals; enforce in domain service and verify with tests.
- Use UTC ISO-8601 timestamps with timezone; display in configured business timezone (initial recommendation `America/Caracas`).
- All monetary writes use explicit transaction boundaries; no nested transaction helpers.

## 6. Use cases / application layer

Application services are command/query use cases, not a single broad service with CRUD methods.

### Commands
- `CreateCustomer`: validates name and normalized search fields; creates customer and account atomically.
- `UpdateCustomerProfile`: edits allowed profile data only; does not rewrite transactions.
- `DeactivateCustomer`: prevents new consumption but allows lookup/history/payments according to policy; no hard delete.
- `CreateProduct` / `UpdateProduct` / `DeactivateProduct`: price and active state; soft-disable.
- `PostConsumption`: validates active customer/account and active product IDs, quantities, current price; computes totals server-side; snapshots items; creates negative ledger entry; updates account cache; writes audit. Single transaction.
- `PostPayment`: validates payment currency/method, converts at captured rate; creates payment + positive ledger entry; updates balance cache; audit.
- `ReverseConsumption`: supervisor/owner, reason; verifies original exists and not already reversed; creates reversal consumption ledger entry and reversal metadata; update balance cache; audit. Never deletes original.
- `ReversePayment`: supervisor/owner, reason; creates negative reversal entry; if a payment was applied, the customer's balance may go negative; no cash refund workflow in MVP.
- `AdjustAccount`: supervisor/owner, reason, signed delta; create ledger entry; audit.
- `ReconcileAccountBalance`: read-only service/admin diagnostics; compare cached balance with ledger sum, flag mismatch; must not silently repair.
- `SearchCustomers`, `GetCustomerAccount`, `GetAccountHistory`, `ListProducts`: queries with bounded pagination and search.

### Application service boundary
Each command owns authorization, input validation, idempotency, UoW, domain rule execution, repository operations, audit event and return DTO. No HTTP request/response, template, SQLite cursor or SQL in domain/use-case layer. Route handlers translate HTTP form/JSON to commands and DTOs; they do not calculate totals, mutate balance or query tables directly.

## 7. Permissions and roles (proposal)

Expand existing `Permission` enum and role-permission mapping in domain auth; avoid inline role-name checks in routes. Fail closed. Route and use-case authorization both checked (route for UX, use case for correctness).

| Capability | Cashier | Supervisor | Owner |
|---|---:|---:|---:|
| Search/view active customers and account | Yes | Yes | Yes |
| Create customer | Yes | Yes | Yes |
| Edit customer contact/name | Yes (limited fields) | Yes | Yes |
| Deactivate/reactivate customer | No | Yes | Yes |
| View active product list and price | Yes | Yes | Yes |
| Create/edit/deactivate products/prices | No | Yes | Yes |
| Post consumption | Yes | Yes | Yes |
| Post payment/abono | Yes | Yes | Yes |
| View account history | Yes | Yes | Yes |
| Reverse consumption/payment | No | Yes, reason required | Yes, reason required |
| Manual account adjustment | No | Yes, reason required | Yes, reason required |
| Export/report accounts | No (not in MVP) | No (not in MVP) | No (not in MVP) |

Audit events capture actor and target. Permission tests should assert both allowed and denied use cases, not only route status.

## 8. Transaction strategy, concurrency and idempotency

- Use existing SQLite UoW/connection-scoped transaction architecture; do not introduce global DB connections or a new ORM.
- For write commands: `BEGIN IMMEDIATE` (or existing UoW's supported immediate mode), then check idempotency key, load account/product/customer, calculate domain result, write source records + ledger + cached balance + audit, commit.
- The account cache update is `balance_minor = balance_minor + delta` and version increment in SQL within the transaction. Do not perform read-modify-write outside transaction.
- Idempotency: client-generated UUID per submission; store unique key with command. Duplicate key returns original result; if same key is reused with a different payload, return conflict rather than treating it as same command. Store canonical payload hash alongside key or verify original request fingerprint.
- Server revalidates prices, active status, permissions and account balance state; client-sent totals/prices are ignored.
- Two tablets registering consumption/payments to same account must not lose updates. Test simultaneous writes, repeated key, changed payload, failure midway, rollback, and retry after SQLITE_BUSY.
- No retry loops without a bounded policy; expose a safe retry result and do not tell the operator the transaction succeeded unless commit completed.

## 9. Audit / immutability / privacy

- Ledger is append-only; SQLite triggers reject UPDATE/DELETE. Business source records/items and payment detail are immutable once posted (customer/product profile can be edited, movement snapshots cannot).
- Reverse operations create linked entries and require reason. Reversal reason and actor are audited.
- Audit event plus ledger entry plus account cache update commit together. If current audit service writes outside the UoW, refactor its interface before feature implementation so transaction atomicity can be guaranteed.
- Audit details include operation IDs, entity IDs, signed delta, reason and minimal identifiers; avoid duplicating phone/name unless necessary.
- IDs are opaque; no secrets in URLs/logs. Avoid exposing raw SQL/tracebacks. CSRF applies to every write.
- The application never trusts browser-calculated amount, balance, FX, product prices, user identity or permission.

## 10. Proposed package structure

Use a feature slice with bounded files and explicit dependencies. Keep existing package layout; do not reorganize unrelated modules in this feature.

```
src/tawar/
  domain/
    accounts/
      entities.py          # Customer, Product, CustomerAccount, ledger concepts
      money.py             # Money, Currency, FX conversion/rounding
      rules.py             # invariants and policy
      errors.py
  application/
    accounts/
      commands.py           # typed command inputs
      queries.py
      dto.py
      use_cases/
        create_customer.py
        post_consumption.py
        post_payment.py
        reverse_operation.py
        adjust_account.py
      ports.py              # repositories, UoW, clock, idempotency, audit
  infrastructure/
    repositories/
      customers.py
      products.py
      accounts.py
      ledger.py
    db/
      migrations/
        0006_customer_accounts.sql
        0007_account_ledger.sql # sequence may change after schema review
  interfaces/web/
    routes/
      customers.py
      products.py
      accounts.py
    templates/
      customers/
      accounts/
      products/
    static/
      # only feature-specific JS if native HTML/server-side cannot suffice
tests/
  unit/
    domain/accounts/
    application/accounts/
  integration/
    accounts/
  web/
    accounts/
```

Structure is illustrative; avoid empty packages and premature abstractions. Reuse existing ports/UoW and dependency wiring rather than creating parallel patterns.

## 11. UI workflows (desktop and tablet)

### A. Register consumption (primary happy path)
1. Search customer by normalized name/phone. Keyboard-first; search results bounded.
2. Select customer; compact account summary (balance label and signed amount).
3. Add products with quantity controls. Product selection and total updates; no keyboard forced to navigate per line.
4. Confirm once. Server validates and posts. If failure/timeout, show explicit “not confirmed” and retry using same idempotency key.
5. Success: show amount, new balance, and action to view account. No blocking modal unless confirmation is genuinely needed.

### B. Quick payment
1. From customer account or global search, choose “Registrar pago”.
2. Enter amount and currency; if VES, show required rate and calculated USD credit before submit.
3. Choose method (cash, transfer, other), optional reference.
4. Confirm and post; success toast + updated balance + payment history.
5. Duplicate submit must not duplicate payment.

### C. Account/history
- Balance headline: “A favor”, “Debe”, “Saldada” based on sign; always show exact amount and USD.
- Timeline/list rows use shared UI system: type badge, date, actor, amount signed, details, reversal state.
- Search/filter/pagination on server. Empty states distinct: no account activity vs no search matches.
- Reversal flow dialog shows original movement, resulting delta and mandatory reason; clear danger/secondary action, supervisor role.
- Payment/consumption forms use cards only for logical grouping, not dashboard clutter.

## 12. API / route shape (proposal)

Prefer server-rendered routes and form actions first. Route naming follows existing project style; exact endpoint contracts to be finalized with templates.

- `GET /customers`: search/list, bounded page.
- `GET /customers/new`, `POST /customers`: create.
- `GET /customers/{customer_id}`: customer profile + account summary.
- `POST /customers/{customer_id}/update`, `POST /customers/{customer_id}/deactivate`.
- `GET /products`, `POST /products`, `POST /products/{product_id}/update`, `POST /products/{product_id}/deactivate`.
- `GET /customers/{customer_id}/consumption/new`, `POST /customers/{customer_id}/consumptions`.
- `GET /customers/{customer_id}/payments/new`, `POST /customers/{customer_id}/payments`.
- `GET /customers/{customer_id}/account` and history query.
- `POST /account-operations/{operation_id}/reverse` and `POST /accounts/{account_id}/adjustments`.

Routes return server-rendered views and redirect after POST (PRG). CSRF, permission checks and idempotency are mandatory. Avoid exposing a JSON API layer unless a real client need emerges.

## 13. Migration and deployment safety

- Existing migrations are numbered 0001–0005 in main. Proposed new migrations start at 0006; sequence must be rechecked immediately before coding because branches may advance.
- Migration should be additive, idempotent at migrator level, transactional and checksum-tracked. Never rewrite already-applied migration files.
- Create tables/indexes/triggers without changing auth/audit schema unless required. Do not delete or recreate existing data tables.
- Existing installations: backup pre-migration, migrate on startup using established migration runner, run integrity and foreign-key checks. Restore procedure already exists; test backup and rollback against a copy.
- Fresh install and upgrade-from-current-schema tests required.
- Seed no fake customers/products in production. Optional development fixtures only in tests.
- Migration failure must rollback and leave existing app usable on previous schema; startup should fail closed and log actionable error without leaking DB path.

## 14. Testing plan and acceptance criteria

### Unit tests
- Money parsing, decimal precision, currency validation, rounding, VES conversion, invalid/zero/negative amounts.
- Account balance semantics, sign, consumption total, snapshots, reversal uniqueness and reason.
- Customer/product validation and normalization.

### Integration tests
- Consumption writes header/items/negative ledger, cache balance and audit in one transaction.
- Payment writes payment/+ledger/cache/audit with correct FX snapshot.
- Reverse consumption/payment links original, correct sign and rejects second reversal.
- Adjustments reason required and permission denied cashier.
- Ledger triggers reject update/delete.
- Cache reconciliation returns mismatch and never silently changes it.
- Idempotent duplicate request returns original result; changed payload/key conflict.
- Forced exception after partial writes rolls back all records.
- Concurrent requests for one account preserve sum/cache; no lost update.
- Search/list pagination bounds; disabled customers/products cannot be used for new consumption.
- Audit includes actor and operation ID but excludes sensitive values.

### Web/security tests
- CSRF on all writes, authorization at route and use-case boundary, no direct route SQL.
- Form ignores tampered total, price, balance, currency conversion and actor fields.
- POST/Redirect/GET; toast success only after committed operation.
- Accessibility basics: labels, keyboard, focus, errors linked to inputs, dialogs focus/escape semantics.
- UI responsive at small tablet/mobile widths; no JS required for basic form submit.

### Release gates
- CI passes Windows and Linux with supported Python.
- Migration tested on clean DB and copy of existing schema; backup verified.
- Domain and integration coverage target 90%+ for financial invariants/use cases (not overall project percentage).
- No P0/P1 security defects; concurrency/idempotency suite green.
- Manual LAN smoke test on low-spec Windows server and at least one tablet/browser.
- Load test with realistic dataset/device mix before publishing supported concurrency/SLA. Do not claim numbers before measurement.

## 15. Open product decisions to confirm before coding

These are the only material business questions left; engineering defaults below avoid blocking the next implementation stage:

1. **Currency:** MVP account/catalog USD, payments USD or VES converted with transaction-time rate. Default recommendation: accept this model; if the business must price products in VES too, treat as separate design change before schema coding.
2. **Rate entry:** cashier enters rate for VES payment; supervisor/owner may set daily rate in a future enhancement. Default: manual per-payment rate with validation and snapshot.
3. **Customer matching:** search by name/phone; no automatic merge. Default: duplicates can be detected/suggested but merge is not automatic.
4. **Reversals:** full reversal only, no partial. Default: full reversal with reason and supervisor approval.
5. **Debt:** negative balance allowed, no credit limit in MVP. Default: yes, report clearly.
6. **Payment method:** cash/transfer/other; no card data. Default: these three.
7. **Payment reversal:** reversal reduces account credit and may create debt; it does not imply a cash refund workflow. Refund/cashbox is out-of-scope.
8. **Catalog ownership:** supervisor/owner can manage prices; cashier cannot. Default: yes.

## 16. Implementation sequence (next stage)

1. **3A — Domain model:** money/currency, IDs, domain rules, account/ledger invariants and unit tests. No database or web imports.
2. **3B — Schema/migrations:** customer, product, account, consumption/items, payment, ledger, reversal/adjustment metadata; constraints/triggers/indexes. Backup/upgrade tests.
3. **3C — Application ports/UoW:** repositories, transaction boundaries, idempotency, audit atomicity. Refactor audit port only if necessary.
4. **3D — Use cases:** customer/product commands, consumption, payment, history, reversals, adjustment and reconciliation.
5. **3E — Web/UI:** routes, server-rendered templates, normalized components, permission affordances, forms, PRG and idempotent keys.
6. **3F — Validation:** unit/integration/web, Windows/Linux CI, concurrency, LAN smoke, performance baseline.

**Definition of ready for implementation:** product defaults in §15 accepted or changed, migration/schema review done, idempotency/audit transaction design verified against existing UoW, and test matrix agreed.

## 17. Decision summary

The feature is designed as a **customer-account ledger**, not a mutable balance field. Consumption and payments are immutable source operations, with ledger entries as financial truth and a transactional balance cache for quick UI. The local SQLite database remains authoritative. No microservices, cloud dependency, ORM, inventory or cashbox are introduced for this MVP.
