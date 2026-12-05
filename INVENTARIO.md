# Inventario Tawara — estado de implementación

**Rama:** `feature/inventario-2026-12-04`  
**Base:** `auditoria/tawara-2026-12-04`, commit `1c6e89d6f202d98af5f5677588f21eff307ae745`.  
**Último cambio funcional:** kardex, valorización, exportación CSV/XLSX e informe operativo.  
**Estado:** implementación avanzada, todavía no lista para desplegar en datos reales hasta completar la verificación de migración en una copia de la base local.

## 1. Estado inicial y stack

### Stack detectado en el repositorio

- Python 3.12+.
- FastAPI + Uvicorn; Jinja2, JavaScript y CSS propios.
- SQLite mediante `sqlite3` y SQL explícito; no hay ORM.
- Migraciones SQL secuenciales en `src/tawar/infrastructure/db/migrations`, con checksum SHA-256.
- Gestor `uv`; pruebas con pytest; Ruff para lint/formato; mypy estricto; empaquetado Hatchling.
- Sin nuevas dependencias ni servicios externos añadidos.

### Módulo previo

El inventario original se basaba en `inventory_product`, `inventory_category` e `inventory_movement`. El producto mantenía un único `stock_milli` agregado; los movimientos eran principalmente saldo inicial, entrada, salida y ajuste. Las categorías eran planas. No existían almacenes, stock por ubicación, lotes, proveedores, conversiones, costos, monedas/tasas históricas, aprobación de ajustes, transferencias ni conteo físico. Los permisos se reducían a consulta y administración general.

### Línea base antes de tocar el módulo

La rama de trabajo parte de la rama de auditoría previa, no de `main`, para conservar las correcciones ya hechas en esa auditoría. CI registrado para el árbol base:

| Validación | Ubuntu | Windows |
|---|---:|---:|
| pytest | 141 passed, 1 warning | 139 passed, 2 skipped, 1 warning |
| Ruff check | OK | OK |
| Ruff format --check | OK | OK |
| mypy | OK | OK |
| uv build | OK | OK |
| Browser UI Chromium | OK | — |

Los skips de Windows son pruebas condicionadas por plataforma. La advertencia de pytest ya existía en la línea base (deprecación de Starlette/httpx). No se afirma ejecución local en el PC del usuario: esta sesión puede modificar el repositorio y consultar GitHub Actions, pero no leer la base privada del equipo.

## 2. Arquitectura y decisiones

- Se conserva SQLite/SQL explícito y la estructura del proyecto.
- Cantidades: enteros en milésimas. Dinero y tasa: `Decimal`, costos internos en micro-USD; no se usa `float` para cálculos monetarios.
- Un almacén principal se crea como destino por defecto para los saldos históricos.
- `inventory_ledger` es el libro canónico append-only. UPDATE/DELETE se bloquean mediante triggers; un error se corrige con movimiento de reverso.
- `inventory_stock` es una proyección transaccional por producto/almacén. Triggers mantienen `inventory_product.stock_milli` como agregado compatible con código anterior.
- Cada operación crítica usa transacción SQLite inmediata, valida stock dentro de la transacción y admite clave de idempotencia.
- Stock negativo bloqueado. La opción de habilitarlo no está activa: el campo agregado legado `inventory_product.stock_milli` conserva una restricción CHECK no negativa y el servicio falla de forma cerrada. Habilitar negativos requiere una migración posterior que reconstruya esa compatibilidad sin invalidar el kardex.
- El costo promedio ponderado (WAC) es el método implementado. El modelo registra el método de costeo para permitir ampliar a FIFO, pero FIFO no está implementado.
- Los movimientos históricos se migran con su fecha, actor y referencia de origen. Se asignan al almacén principal y se marcan como migrados; no se inventa costo ni tasa para operaciones antiguas.
- La tasa queda congelada por operación. Cambiar la tasa de presentación del reporte no reescribe costos históricos.
- CASHIER consulta; SUPERVISOR opera; OWNER aprueba ajustes/conteos. Los servicios vuelven a validar autorización, no dependen de ocultar botones.
- Sin sincronización cloud ni colas externas: el diseño sigue siendo local/offline.

## 3. Fases implementadas y pendientes

| Fase | Implementación | Estado |
|---|---|---|
| 1. Permisos | Permisos separados para catálogo, entradas, salidas, ajustes, aprobación, transferencias, costos y reportes. Validación en rutas y servicios. Auditoría central del sistema para acciones de negocio. | Implementado; falta ampliar el diff before/after normalizado para cada campo de cada maestro |
| 2. Modelo | SKU/barcode únicos, descripción, estados, mínimos/máximos/reorden, jerarquía de categorías, conversiones, almacenes, saldos independientes, lotes/vencimiento, proveedores y relaciones. | Implementado |
| 3. Kardex | Tipos de movimiento, actor/fecha, saldo anterior/posterior, costo/moneda/tasa, documento/motivo, reversos, saldos transaccionales, concurrencia e idempotencia. | Implementado |
| 4. Costeo | Promedio ponderado, costo congelado en salidas y valorización USD/Bs con tasa elegida. | Implementado; FIFO queda como evolución |
| 5. Operaciones | Órdenes de compra, recepciones parciales, transferencias con despacho/recepción y diferencias, solicitudes de ajuste, aprobación y conteos físicos, mermas/devoluciones. | Implementado en servicios y flujos principales; el formulario de alta rápida de orden presenta una línea por envío y no hay carga de evidencia adjunta |
| 6. Alertas | Sin stock, bajo mínimo, sobrestock, vencimientos, sugerencia de reposición, ABC y falta de rotación. | Implementado |
| 7. Reportes | Kardex filtrable por producto/almacén/tipo/fecha y exportable CSV/XLSX; valorización por producto/almacén/categoría en USD/Bs, exportable CSV/XLSX e imprimible. | Parcial: no existe todavía un reporte consolidado de movimientos/mermas por período |
| 8. Interfaz | Workspace operativo, catálogo/detalle, formularios de movimientos, ajustes, transferencias, conteos, proveedores/compras, alertas y valorización. Lectores USB tipo teclado pueden escribir en la búsqueda. | Parcial: revisar aceptación móvil en dispositivos reales; cámara no está habilitada porque LAN HTTP no es contexto seguro; `image_path` existe en esquema pero no hay flujo de carga/gestión de imágenes |
| 9. Migración/cierre | Migración aditiva 0009, conciliación de saldo, tests de concurrencia/idempotencia/costos/operaciones y documentación. | Parcial: migración aún no ejecutada en copia de la base privada del usuario; faltan seed operativo explícito y conciliación real de esa base |

### Funcionalidad concreta disponible

- Catálogo: `/inventory/catalog`; ficha de producto: `/inventory/products/{product_id}`.
- Workspace de operaciones: `/inventory/workspace`.
- Valorización: `/inventory/reports/valuation`.
- Kardex CSV: `/inventory/reports/kardex.csv`; XLSX: `/inventory/reports/kardex.xlsx`.
- Valorización CSV: `/inventory/reports/valuation.csv`; XLSX: `/inventory/reports/valuation.xlsx`.
- Guía de modelo, permisos y operación: [docs/INVENTORY.md](docs/INVENTORY.md).

## 4. Respaldo, migración y restauración

**Bloqueo real:** el archivo privado `data/tawar.db` no está versionado ni es accesible desde GitHub. No puedo copiarlo ni verificar sus datos desde esta sesión. No se ha ejecutado una migración sobre la base real del usuario.

La migración 0009 es aditiva. Antes de aplicarla sobre una base existente, el arranque crea un snapshot SQLite con `SqliteBackupManager`, valida el snapshot y detiene el arranque si no puede garantizar el respaldo. El respaldo predeterminado se guarda en `data/backups`.

Comandos desde la raíz del proyecto:

```powershell
uv run python -m tawar.interfaces.cli backup-create
uv run python -m tawar.interfaces.cli backup-list
uv run python -m tawar.interfaces.cli backup-validate <UUID>
```

Restaurar con el servidor detenido:

```powershell
uv run python -m tawar.interfaces.cli backup-restore <UUID>
```

La restauración valida el snapshot y crea una copia preventiva de la base actual. Consultar [docs/BACKUP_AND_RECOVERY.md](docs/BACKUP_AND_RECOVERY.md). No borrar manualmente archivos WAL/SHM.

El rollback estructural de 0009 está en `docs/migrations/0009_inventory_enterprise_down.sql`. Incluye una guarda que aborta si detecta datos nuevos. No ejecutar en producción sin respaldo validado. Si ya existen operaciones empresariales, preferir restauración controlada o migración compensatoria; nunca forzar DROP para “volver atrás”.

## 5. Pruebas y validación

Pruebas añadidas para:
- WAC y costo histórico de salida.
- Idempotencia y reverso.
- Bloqueo de stock negativo.
- Aprobación de ajustes por OWNER.
- Transferencia y conteo físico.
- Ventas concurrentes sin sobreventa.
- Valorización, ABC, reposición y vencimientos.
- Orden de compra con recepción parcial y cierre.
- Conversiones de unidad.
- Generación de XLSX OOXML sin dependencia adicional.

En el último CI completado antes del ajuste de imports (commit `37adc53789225953fa31115d68140bd44eb25a4f`), pytest pasó en Ubuntu y Windows y Browser UI pasó. Ruff falló por orden/formato de imports y una línea de importación de más de 100 caracteres. Se corrigió en `5df55f37744085f7a527da0243aff664e8ca27a2`; el nuevo CI de Ubuntu/Windows y Browser UI quedó en ejecución al actualizar este informe. No declarar la validación final verde hasta que esos workflows terminen.

Línea base y comandos reproducibles:

```powershell
uv sync --all-groups
uv run pytest
uv run ruff check .
uv run ruff format --check .
uv run mypy
uv build
```

## 6. Hallazgos abiertos y bloqueos

| ID | Severidad | Hallazgo | Estado / acción |
|---|---|---|---|
| INV-001 | Alta | No se puede acceder a la base privada `data/tawar.db` desde esta sesión. | Requiere verificación local: crear y validar backup antes de primer arranque con migración |
| INV-002 | Alta | Conciliación histórica real no puede certificarse sin ejecutar migración en copia de la base del usuario. | Requiere verificación local: comparar stock agregado antes/después y revisar `inventory_migration_reconciliation` |
| INV-003 | Media | La bitácora central no presenta todavía diff normalizado de campos antes/después para toda edición de maestro. | Pendiente |
| INV-004 | Media | Importación masiva de catálogo existe en CSV, pero no hay flujo de previsualización/aplicación de saldos iniciales desde XLSX/CSV. | Pendiente |
| INV-005 | Media | Formulario rápido de órdenes de compra presenta una línea por orden; el modelo/servicio soporta múltiples líneas. | Pendiente |
| INV-006 | Media | No hay activación de cámara para código de barras en LAN HTTP. | Requiere HTTPS confiable en los teléfonos; lector USB/teclado es compatible |
| INV-007 | Media | Reportes avanzados de mermas/ajustes por período y exportación XLSX con rango de fechas no están completos. | Pendiente |
| INV-008 | Baja | No hay comando seed específico para crear un catálogo demostrativo; las pruebas crean datos de fixture. | Pendiente |
| INV-009 | Media | La política de stock negativo no se puede habilitar sin reconstruir la restricción CHECK heredada del saldo agregado. | Pendiente: mantener bloqueado por seguridad hasta diseñar migración compatible |

## 7. Guía de prueba manual

Hacer primero una copia de la base de desarrollo o usar una instalación de prueba. No ejecutar con datos reales antes de validar el backup.

1. **Permisos:** iniciar como CASHIER y comprobar que puede consultar catálogo pero no registrar movimientos. Iniciar como SUPERVISOR y confirmar operaciones. Como OWNER, aprobar o rechazar ajustes/conteos.
2. **Entrada:** crear/seleccionar producto y almacén; registrar compra de 10 unidades con costo USD 2 y tasa; comprobar stock y costo promedio.
3. **Idempotencia:** reenviar la misma solicitud con la misma clave; debe existir un solo movimiento y el saldo no debe duplicarse.
4. **Salida:** registrar venta/consumo de 3 unidades; comprobar saldo 7 y costo de salida congelado. Intentar retirar más del disponible y confirmar rechazo.
5. **Ajuste aprobado:** como SUPERVISOR solicitar ajuste a 6 unidades con motivo; comprobar que el saldo no cambia. Como OWNER aprobar; comprobar movimiento de ajuste y saldo 6.
6. **Transferencia:** crear segundo almacén, solicitar traslado, despachar y recibir una cantidad distinta para verificar diferencia; comprobar ambos saldos y el kardex.
7. **Conteo físico:** iniciar sesión de conteo, introducir existencia contada, enviar diferencias y aprobar como OWNER.
8. **Reverso:** revertir un movimiento de prueba; el original debe seguir visible y debe aparecer el movimiento compensatorio.
9. **Compra:** crear proveedor y orden borrador, enviarla, recibir parcialmente y completar; revisar estado y movimientos.
10. **Reportes:** filtrar valorización por almacén/categoría y tasa; imprimir y descargar CSV/XLSX. Descargar kardex CSV/XLSX y contrastar movimientos, saldos y costos según permiso.

## 8. Próximo trabajo recomendado

1. Esperar el resultado de CI y Browser UI del commit actual; corregir cualquier regresión.
2. Ejecutar el flujo de migración en una copia de la base real y registrar conteos/saldos conciliados.
3. Completar importación validada de saldos iniciales, seed demo y edición de maestros con auditoría before/after.
4. Completar reportes restantes y prueba móvil real con lector USB; cámara requiere HTTPS confiable.
5. No fusionar esta rama a `main` hasta resolver los hallazgos altos y completar la aceptación local.
