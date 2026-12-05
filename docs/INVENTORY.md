# Tawara — Módulo de inventario

Este documento describe el módulo de inventario incorporado en la rama `feature/inventario-2026-12-04`. Está diseñado para SQLite local, conectividad intermitente y operación en USD/Bs sin servicios externos.

## 1. Arquitectura y datos

Tawara mantiene Python 3.12+, FastAPI, Jinja2, SQLite mediante `sqlite3` y SQL explícito. No usa ORM. Las cantidades se guardan en enteros de milésimas; los costos se guardan en micro-USD y los importes/tasas originales como texto decimal. No se utiliza `float` para operaciones monetarias.

### Tablas principales

| Tabla | Responsabilidad |
|---|---|
| `inventory_product` | Maestro de producto, SKU/barcode, descripción, unidad base, mínimos, máximos, reorden y control de lotes |
| `inventory_category` | Categorías y subcategorías mediante `parent_id`; la baja es lógica |
| `inventory_warehouse` | Almacenes, uno marcado como principal |
| `inventory_stock` | Saldo por producto/almacén y costo promedio ponderado |
| `inventory_ledger` | Kardex append-only; saldos antes/después, actor, fecha, lote, moneda/tasa y costo |
| `inventory_unit_conversion` | Presentaciones convertidas a unidad base |
| `inventory_lot`, `inventory_stock_lot` | Lotes, vencimiento y saldo por lote |
| `inventory_supplier`, `inventory_product_supplier` | Proveedores y relación con productos |
| `inventory_purchase_order`, `inventory_purchase_order_line` | Orden de compra, cantidades solicitadas/recibidas y costo pactado |
| `inventory_purchase_receipt`, `inventory_purchase_receipt_line` | Recepciones parciales/totales y movimiento de kardex asociado |
| `inventory_transfer`, `inventory_transfer_line` | Transferencias solicitadas, despachadas y recibidas |
| `inventory_adjustment_request` | Ajustes pendientes de aprobación |
| `inventory_count_session`, `inventory_count_line` | Conteo físico y diferencias |
| `inventory_migration_reconciliation` | Diferencias históricas detectadas durante la migración |

### Fuente de verdad y compatibilidad

- `inventory_ledger` es el libro canónico y no permite UPDATE ni DELETE mediante triggers.
- `inventory_stock` es una proyección transaccional; los triggers mantienen `inventory_product.stock_milli` como agregado compatible con pantallas y reportes antiguos.
- La actualización del libro y del saldo ocurre dentro de la misma transacción `BEGIN IMMEDIATE`.
- Los movimientos heredados se copian con ID de origen, actor y fecha. Se marcan `legacy_migrated=1`; se asignan al almacén principal y no se inventa costo.
- Un ajuste, reverso o transferencia no elimina el movimiento original. El reverso crea una línea compensatoria con referencia al original.

## 2. Permisos

Los servicios validan los permisos, además de las dependencias HTTP. Ocultar un botón no concede ni revoca acceso.

| Permiso | Uso |
|---|---|
| `VIEW_INVENTORY` | Catálogo, saldos, kardex y alertas |
| `MANAGE_INVENTORY` | Categorías, almacenes y proveedores |
| `CREATE_INVENTORY_PRODUCTS` | Crear productos |
| `EDIT_INVENTORY_PRODUCTS` | Editar productos y conversiones |
| `REGISTER_INVENTORY_ENTRY` | Entradas y recepciones |
| `REGISTER_INVENTORY_EXIT` | Salidas |
| `ADJUST_INVENTORY` | Solicitar ajustes y registrar conteos |
| `APPROVE_INVENTORY_ADJUSTMENTS` | Aprobar/rechazar ajustes y conteos |
| `TRANSFER_INVENTORY` | Despachar/recibir transferencias |
| `VIEW_INVENTORY_COSTS` | Costos y valorización |
| `VIEW_INVENTORY_REPORTS` | Reportes y exportaciones |

Matriz vigente: CASHIER consulta; SUPERVISOR opera; OWNER opera y aprueba. La aprobación sensible queda reservada al propietario. Cambiar esta matriz requiere ajustar `domain/auth.py` y sus pruebas.

## 3. Flujos operativos

### Movimiento manual

Pantalla: `/inventory/workspace`.

1. Seleccionar producto, almacén, tipo y cantidad.
2. Para compra, introducir costo unitario, moneda y tasa de ese momento.
3. Para producto con lotes, registrar lote; el saldo por lote se valida en salidas.
4. Escribir motivo y documento si aplica.
5. Enviar. La clave de idempotencia impide duplicar una operación reenviada.
6. Para corregir un error, usar reverso; nunca editar ni borrar el movimiento original.

Tipos implementados: saldo inicial heredado, compra, venta, consumo, ajuste positivo/negativo, merma, devolución a proveedor/cliente, transferencia y reverso.

### Costos y moneda

- Método actual: costo promedio ponderado (WAC).
- Cada entrada con costo recalcula el promedio. Las salidas copian el costo promedio vigente al movimiento.
- La tasa USD/Bs queda congelada en la operación; no se recalculan movimientos históricos al cambiar la tasa.
- Los importes de Bs se convierten a USD con `Decimal`; la valorización permite elegir la tasa de presentación.
- Costos históricos ausentes se conservan como desconocidos/valor cero; el primer costo de entrada conocido inicializa el promedio.
- El campo `cost_method` deja preparada la distinción para un método FIFO futuro, pero FIFO no está implementado.

### Ajustes y conteos

1. Un usuario con `ADJUST_INVENTORY` solicita ajuste con cantidad contada y motivo.
2. La solicitud queda pendiente; el saldo no cambia.
3. OWNER aprueba o rechaza.
4. Conteo físico: iniciar sesión por almacén, guardar conteos por producto, enviar diferencias y esperar aprobación del propietario.
5. La aplicación de diferencias crea líneas de kardex.

### Transferencias

1. Crear almacén adicional desde Operaciones.
2. Solicitar transferencia entre origen y destino.
3. Despachar: descuenta el origen y registra costo de origen.
4. Recibir: suma al destino y conserva el costo promedio transportado.
5. Las diferencias entre enviado y recibido permanecen registradas en la línea de transferencia.

### Proveedores y compras

- Crear proveedor en Operaciones.
- Crear orden de compra en borrador con proveedor, almacén, producto, cantidad, costo, moneda y tasa.
- Enviar orden.
- Registrar una o varias recepciones parciales; cada recepción genera su entrada de kardex y actualiza cantidad recibida.
- Cerrar solo cuando la orden esté recibida completamente.
- El servicio admite varias líneas por orden; el formulario actual de creación rápida presenta una línea por envío. Para varias líneas, se puede extender el formulario sin cambiar el modelo.

## 4. Alertas y reportes

Alertas locales:
- Sin existencia, bajo mínimo y sobrestock.
- Lotes vencidos y próximos a vencer.
- Reposición sugerida usando punto de reorden y consumo de los últimos 30 días.
- Sin rotación (90 días) y clasificación ABC por valor de consumo.

Reportes:
- Valorización por producto/categoría/almacén en USD y Bs: `/inventory/reports/valuation`.
- CSV/XLSX de valorización.
- CSV/XLSX de kardex, con filtros por producto, almacén y tipo; CSV admite rango de fechas.
- Vista de valorización imprimible desde el navegador.
- XLSX se genera con biblioteca estándar de Python (OOXML mínimo con celdas inline); no añade paquetes.

## 5. Operación HTTP y conectividad

- La búsqueda existente del catálogo puede recibir lectores USB que escriben como teclado.
- Los formularios usan claves de idempotencia para movimientos, ajustes, conteos, transferencias, órdenes y recepciones.
- La operación de escritura usa transacciones inmediatas; una segunda salida concurrente vuelve a leer el saldo después de adquirir el lock.
- Stock negativo permanece bloqueado. El esquema legado mantiene un CHECK sobre el saldo agregado; no se permite activar negativos mediante configuración sin una migración de reconstrucción.
- El esquema incluye `image_path`, pero no hay todavía un flujo de carga, validación, almacenamiento ni presentación de imágenes de producto.
- No se usa sincronización cloud ni colas remotas.
- La cámara del teléfono no se activa en HTTP LAN: los navegadores exigen contexto seguro para `getUserMedia`/BarcodeDetector. Para habilitarla en red local hace falta configurar HTTPS y confiar el certificado en los teléfonos. No se debe prometer lectura por cámara hasta desplegar HTTPS.
- El formulario web conserva el texto mientras la página permanezca abierta; no hay todavía cola offline persistente de formularios ni sincronización en segundo plano.

## 6. Migración, respaldo y restauración

Migración aditiva: `0009_inventory_enterprise.sql`.

Antes de migrar una base existente, el arranque:
1. Lee la versión de esquema actual.
2. Crea un snapshot SQLite con `SqliteBackupManager`.
3. Valida el snapshot.
4. Solo entonces ejecuta la migración. Si no puede respaldar/validar, detiene el arranque.

Comandos manuales:

```powershell
uv run python -m tawar.interfaces.cli backup-create
uv run python -m tawar.interfaces.cli backup-list
uv run python -m tawar.interfaces.cli backup-restore <UUID>
```

El rollback estructural está en `docs/migrations/0009_inventory_enterprise_down.sql`. Incluye un guard que aborta si ya existen operaciones nuevas o maestros nuevos. Ejecutar solo después de backup verificado. Una vez que el módulo haya generado operaciones nuevas, no se debe forzar rollback: restaurar backup o diseñar una migración compensatoria/exportando primero el kardex.

## 7. Pruebas manuales

1. Iniciar sesión como CASHIER: abrir catálogo y Operaciones; confirmar consulta, ausencia de formularios de escritura y respuestas 403 al invocar endpoints sensibles directamente.
2. Iniciar sesión como SUPERVISOR: crear producto, registrar compra de 10 unidades a USD 2, repetir la misma petición y verificar que el stock solo sube una vez.
3. Registrar salida de 3 unidades; confirmar saldo 7 y costo de salida congelado.
4. Solicitar ajuste a 6 unidades como SUPERVISOR; comprobar que no cambia el saldo hasta aprobación OWNER.
5. Crear segundo almacén, transferir 4 unidades, despachar y recibir 3; verificar origen, destino y diferencia de 1.
6. Iniciar conteo físico, registrar cantidad contada, enviar y aprobar como OWNER.
7. Revertir un movimiento de prueba; comprobar que el original sigue en kardex y aparece la línea de reverso.
8. Crear proveedor y orden, enviar, recibir parcialmente y completar; revisar estado y entradas en kardex.
9. Exportar CSV/XLSX de kardex y valorización; abrir los archivos y comparar totales con la ficha del producto.

No ejecutar estas pruebas en datos reales hasta crear y verificar el backup.
