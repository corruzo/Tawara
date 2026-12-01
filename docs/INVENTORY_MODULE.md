# Módulo de inventario de Tawara

**Estado:** diseño funcional inicial; la implementación debe avanzar por entregas verificables.  
**Prioridad:** primer módulo comercial después de la base técnica y de autenticación.

## Objetivo

Permitir que el comercio mantenga un catálogo único de productos y conozca las existencias reales disponibles, con trazabilidad de cada entrada, salida y ajuste. El inventario vive en la base SQLite del servidor local y se comparte en tiempo real entre los dispositivos conectados a la LAN.

## Alcance de la primera entrega

1. **Catálogo**
   - Crear, consultar, editar y desactivar productos.
   - Nombre obligatorio; código interno y código de barras opcionales y únicos cuando se informen.
   - Categoría y unidad de medida.
   - Existencia actual y nivel mínimo.
   - Búsqueda por nombre, código o código de barras; filtros por categoría y estado.
2. **Existencias**
   - Registrar existencia inicial al crear un producto.
   - Registrar entradas, salidas y ajustes con motivo obligatorio.
   - No permitir que una salida deje existencia negativa.
   - No permitir editar ni eliminar movimientos ya confirmados.
   - Calcular la existencia a partir del saldo y los movimientos dentro de una transacción.
3. **Alertas operativas**
   - Identificar productos sin existencia y por debajo del mínimo.
   - Mostrar cantidades y unidad de medida; no inventar indicadores comerciales sin datos.
4. **Trazabilidad**
   - Registrar actor, fecha, tipo, cantidad y motivo en cada movimiento.
   - Escribir movimiento, saldo del producto y evento de auditoría en una sola transacción.
   - Rechazar reintentos duplicados de una misma operación mediante clave de idempotencia.
5. **Acceso**
   - Propietario y supervisor: administrar catálogo y movimientos.
   - Cajero: consultar catálogo y existencias; no modificar inventario directamente en esta primera entrega.
   - Aplicar autorización en servidor, no solo ocultar controles en la interfaz.

## Reglas de dominio

- La existencia no se cambia editando el formulario del producto: solo mediante movimientos.
- Cada movimiento conserva el saldo anterior, el delta y el saldo resultante para facilitar auditoría y conciliación.
- Cantidades se almacenan como enteros en milésimas de unidad; no usar float para cálculos de inventario.
- Una categoría o producto con historial no se elimina físicamente; se desactiva.
- Los códigos SKU y de barras se normalizan antes de validar unicidad.
- Una operación confirmada debe ser atómica: o se guardan todos sus efectos o ninguno.
- El navegador nunca escribe directamente en SQLite; todas las operaciones pasan por el servidor local.

## Interfaz

- Nueva sección principal **Inventario** en la navegación.
- Vista inicial con búsqueda, filtros, estado de existencias y tabla de productos.
- Acción primaria **Nuevo producto**.
- Ficha de producto con datos generales y movimientos recientes.
- Acciones de stock explícitas: **Registrar entrada**, **Registrar salida** y **Ajustar existencia**; ajuste exige motivo.
- Estados vacíos, errores de validación y confirmaciones con el mismo sistema visual de Tawara.
- Diseño adaptable a escritorio, tablet y móvil, sin tablas que provoquen desbordamiento horizontal global.

## Fuera de la primera entrega

- Compras, proveedores y recepción automática de facturas.
- Ventas, despachos, devoluciones y consumo de caja.
- Costeo promedio/FIFO, valoración contable y cierres.
- Conversión monetaria BCV y precios multimoneda.
- Importación masiva y sincronización cloud.

Estos procesos se conectarán al libro de movimientos en fases posteriores; no deben crear ni modificar existencias por rutas paralelas.

## Criterios de aceptación

- Dos dispositivos LAN ven el mismo saldo confirmado.
- Dos movimientos concurrentes sobre el mismo producto no pierden actualizaciones.
- No se puede confirmar una salida superior a la existencia.
- Repetir una solicitud no duplica el movimiento.
- Una falla entre validación y persistencia no deja saldo sin movimiento ni movimiento sin saldo.
- Las pruebas cubren permisos por rol, límites de cantidad, búsquedas, filtros, concurrencia, idempotencia, auditoría y migración desde una instalación existente.
- El sistema sigue operando sin Internet.
