# Inventario Tawara — implementación y registro de cambios

**Rama:** `feature/inventario-2026-12-04`  
**Base de trabajo:** `auditoria/tawara-2026-12-04` (commit `1c6e89d6f202d98af5f5677588f21eff307ae745`). Esta base conserva las correcciones de auditoría que aún no están integradas en `main`.  
**Estado:** en desarrollo; no se ha aplicado ninguna migración a una base de datos de usuario.

## 1. Estado inicial y stack detectado

### Stack verificado en el repositorio

- Python 3.12+.
- FastAPI + Uvicorn; vistas HTML con Jinja2 y JavaScript/CSS propios (HTMX/SSE para actualizaciones parciales).
- SQLite con SQL explícito mediante `sqlite3`; **no hay ORM**.
- Migraciones SQL secuenciales en `src/tawar/infrastructure/db/migrations`, ejecutadas por `Migrator` con transacción por migración y checksum SHA-256.
- Gestor: `uv`; build: Hatchling / `uv build`.
- Calidad: `pytest`, Ruff (lint/format) y mypy estricto.
- Design system existente: `DESIGN.md` y `docs/FRONTEND_DESIGN_SYSTEM.md`; se deben respetar. No añadir dependencias ni servicios externos.

### Cómo funciona hoy

- Tablas originales: `inventory_category`, `inventory_product` e `inventory_movement` (migración 0007); migración 0008 conecta cambios de inventario con SSE.
- `InventoryService` contiene catálogo, categorías, importación CSV y registro simple de movimientos. Las rutas están en `src/tawar/interfaces/web/routes/inventory.py`.
- Los productos guardan un único `stock_milli` agregado y `minimum_stock_milli`; la cantidad usa enteros en milésimas.
- El movimiento simple acepta `opening`, `in`, `out` y `adjustment`; registra cantidad, delta, saldo antes/después, motivo, idempotencia, usuario y fecha. Triggers impiden UPDATE/DELETE del historial.
- La creación/importación de productos genera movimiento de saldo inicial; el detalle muestra los últimos movimientos.
- Categorías planas con desactivación; SKU y barcode únicos; productos con historial se archivan.
- Roles: CASHIER, SUPERVISOR y OWNER. Permisos actuales de inventario: `VIEW_INVENTORY` y `MANAGE_INVENTORY`. El cajero solo consulta; supervisor y dueño administran.
- Auditoría central encadenada SHA-256, escrita dentro de la transacción de negocio cuando el servicio la invoca.
- No hay almacenes, saldos por ubicación, lotes, proveedores, conversiones, costos, moneda/tasa, aprobaciones, transferencias, conteos, órdenes de compra ni reportes de valorización.
- Alertas actuales se limitan a stock agotado/bajo; el CSV existente importa catálogo y exporta productos, no un kardex/valorización.
- Las cantidades se procesan con Decimal y se almacenan como milésimas; no existe todavía modelo de coste monetario.

### Debilidades iniciales observadas

1. El saldo único en producto no permite separar existencias por almacén.
2. El libro existente no tiene semántica de compra/venta/merma/devoluciones/transferencias ni reversos.
3. No hay costo unitario, moneda, tasa histórica o costo promedio ponderado.
4. Las acciones sensibles comparten un permiso amplio y el registro de auditoría no conserva un diff normalizado de campos antes/después.
5. Los datos maestros de productos y categorías no soportan jerarquía, máximo/reorden, descripción, proveedor, lote ni conversión.
6. No existen flujos de aprobación de ajustes, conteo físico, recepción, compra o transferencia.
7. Las pantallas actuales se centran en catálogo y movimientos simples.

## 2. Línea base antes de modificar código

La rama se creó desde un commit cuyo contenido funcional coincide con el código auditado previamente. GitHub Actions registró para ese mismo árbol:

| Comprobación | Ubuntu | Windows |
|---|---:|---:|
| pytest | 141 passed, 1 warning | 139 passed, 2 skipped, 1 warning |
| Ruff check | OK | OK |
| Ruff format --check | OK | OK |
| mypy | OK | OK |
| uv build | OK | OK |
| Browser UI Chromium | OK | — |

Los dos skips de Windows son pruebas condicionadas por plataforma. La advertencia de pytest ya existía en la línea base (deprecación de Starlette/httpx). Se volverá a ejecutar CI después de cada grupo de cambios. No se afirma una ejecución local: este entorno de trabajo accede al repositorio y a GitHub Actions, no al PC de desarrollo.

## 3. Respaldo y seguridad de migración

**Bloqueo real inicial:** el archivo de desarrollo `data/tawar.db` no está versionado ni accesible mediante GitHub; el repositorio solo contiene el código. Por tanto, no puedo copiar ni verificar el contenido de la base de datos privada del equipo. No se ha ejecutado ninguna migración sobre esa base.

Medida prevista: antes de aplicar migraciones nuevas a una base ya existente, el arranque debe crear un snapshot SQLite con `SqliteBackupManager`, validarlo y detener el arranque si no puede garantizar el respaldo. El backup se guardará en `config.backup_storage_dir` (por defecto `data/backups`). En una instalación local se puede crear y validar manualmente:

```powershell
uv run python -m tawar.interfaces.cli backup-create
uv run python -m tawar.interfaces.cli backup-list
```

Para restaurar: detener el servidor y ejecutar `uv run python -m tawar.interfaces.cli backup-restore <UUID>`. La restauración valida el snapshot y crea una copia preventiva de la base actual. Consultar `docs/BACKUP_AND_RECOVERY.md`. No borrar `data/backups` ni archivos WAL/SHM manualmente.

## 4. Decisiones tomadas

- SQLite y SQL explícito se mantienen; no introducir ORM, colas, servicios cloud ni dependencias nuevas.
- Cantidades siguen almacenadas como enteros en milésimas; cálculos de dinero y tasas usan `Decimal` y representación decimal textual o enteros escalados.
- Un almacén principal se crea como destino por defecto para conservar el saldo histórico. Los saldos por almacén se convierten en la fuente operativa; el campo legado de producto se mantiene como agregado compatible.
- Los movimientos nuevos serán append-only; correcciones por reverso compensatorio.
- Los movimientos existentes se conservan y se migran con su ID/fecha/actor/saldo, marcados como legados y asignados al almacén principal. No se les inventan costo, moneda, lote ni documento.
- Las migraciones son forward-only en el arranque actual. Se documentará una restauración de backup como rollback seguro; no se ejecutará un DROP destructivo sobre datos nuevos.
- El acceso por rol se amplía de forma compatible: cajero consulta; supervisor opera inventario; dueño conserva aprobación de acciones sensibles. Los servicios vuelven a validar permisos.
- Para conectividad irregular: transacciones `BEGIN IMMEDIATE`, claves de idempotencia y formularios con reintento seguro; sin sincronización externa.

## 5. Fases y estado

Esta tabla se actualizará al completar cada fase.

| Fase | Alcance | Estado |
|---|---|---|
| 1 | Permisos granulares y auditoría before/after | Pendiente |
| 2 | Productos/categorías extendidos, unidades, almacenes, lotes, proveedores, moneda | Pendiente |
| 3 | Kardex inmutable, reversos, saldos atómicos, concurrencia e idempotencia | Pendiente |
| 4 | Costo promedio ponderado y valorización | Pendiente |
| 5 | Recepción/compra, transferencias, conteo y mermas | Pendiente |
| 6 | Alertas, reposición, ABC y rotación | Pendiente |
| 7 | Kardex y reportes CSV/Excel/imprimible | Pendiente |
| 8 | UI móvil, formularios operativos, estados y lector de barras | Pendiente |
| 9 | Migración de historial, conciliación, pruebas, seed y README | Pendiente |

## 6. Hallazgos y bloqueos

| ID | Severidad | Hallazgo / archivo | Estado |
|---|---|---|---|
| INV-001 | Alta | No existe acceso a la base local privada `data/tawar.db` para hacer el respaldo manual previo desde esta sesión. Se implementará backup automático validado antes de migrar; la copia local real deberá verificarse en el primer arranque. | Requiere verificación local |
| INV-002 | Alta | Esquema actual de stock por producto sin almacenes ni costo; migración aditiva necesaria. | Pendiente |
| INV-003 | Alta | Historial simple sin reversos ni tipos comerciales completos. | Pendiente |
| INV-004 | Media | Permisos actuales demasiado amplios para operaciones sensibles. | Pendiente |

## 7. Resultado de migración y validación

Aún no se ha ejecutado una migración en una base de usuario. Los conteos de movimientos y conciliación antes/después se registrarán después de aplicar la migración sobre una copia real. El objetivo es conservar todos los movimientos previos y comprobar que el saldo agregado por producto coincide exactamente.

## 8. Guía de prueba manual

Se completará con rutas y pasos reales al terminar las fases. No probar con datos reales antes de crear y validar un backup.
