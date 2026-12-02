# Reestructuración UI/UX de TAWAR — auditoría e implementación

Fecha de trabajo: 2 de diciembre de 2026  
Rama: `main`

## Alcance confirmado en el repositorio

La interfaz actual está construida con FastAPI, Jinja2, HTML semántico, HTMX y JavaScript/CSS propios. La reestructuración conserva este enfoque server-rendered y progressive enhancement; no introduce un framework de frontend, CDN ni dependencias visuales pesadas.

Vistas y áreas encontradas:

- Shell autenticado: navegación lateral, estado de conexión, perfil, cuenta y conexión de teléfono.
- Inicio / dashboard.
- Inventario: catálogo, filtros, importación CSV, detalle de producto, movimientos y administración de categorías.
- Personal: listado, búsqueda, creación, edición, cambio de estado, desbloqueo y restablecimiento de credenciales.
- Auditoría: filtros, historial y verificación de integridad.
- Acceso: configuración inicial, inicio de sesión y desbloqueo de sesión.
- Estados de error HTTP: 403, 404, 500 y 503.
- Actualizaciones parciales en vivo mediante HTMX/SSE.

Rutas y vistas administrativas deben seguir respetando los permisos, validaciones, CSRF y estado de servidor existentes.

## Hallazgos de auditoría

1. Ya existían tokens visuales, componentes base, navegación móvil, diálogos nativos, toasts y patrones contextuales; no era conveniente reemplazarlos por duplicados.
2. La guía de diseño y la implementación necesitaban mayor alineación en responsive, tamaños táctiles y consistencia de estados.
3. Los listados requieren densidad y acciones contextuales distintas según el módulo; no deben convertirse indiscriminadamente en tarjetas.
4. La navegación móvil debía controlar mejor el foco y el uso de teclado.
5. El menú de perfil necesitaba interacción de teclado predecible.
6. Las notificaciones podían acumular mensajes repetidos y competir visualmente con el trabajo.
7. Los estilos comunes y los estilos específicos del inventario están separados; ambos deben conservar contratos claros.
8. La arquitectura visual debe seguir siendo local-first y no depender de recursos externos.

## Cambios aplicados en esta intervención

- Se ampliaron los tokens compartidos de espaciado, foco y altura de controles.
- Se reforzaron reglas globales contra desbordamientos y para contenedores flexibles.
- Se normalizaron áreas táctiles, controles, tablas, diálogos, mensajes de ayuda y notificaciones.
- Se reforzó la altura dinámica completa de la barra lateral y la posición inferior del bloque de perfil.
- Se ajustó la distribución responsive de filtros, cabeceras, paginación y formularios.
- Se redujo la repetición visual de etiquetas superiores redundantes en cabeceras de página.
- El drawer móvil ahora administra mejor el foco, el cierre con Escape y el ciclo de tabulación.
- El menú de perfil admite apertura y navegación mediante teclado, además de cierre con Escape y retorno del foco.
- Los toasts ahora normalizan el tipo, evitan duplicados simultáneos y limitan la cantidad visible.
- Se actualizaron las versiones de recursos estáticos para evitar que el navegador conserve JavaScript/CSS anterior.

## Reestructuración progresiva aplicada después de la auditoría inicial

La intervención dejó de centrarse exclusivamente en retoques globales y comenzó a cambiar estructuras concretas de trabajo:

- Inicio ahora presenta los módulos disponibles como una lista de navegación jerarquizada, en lugar de una colección de tarjetas grandes. Conserva el filtrado por permisos.
- Inventario utiliza un único diálogo reutilizable para registrar movimientos, configurado con el producto seleccionado. Se elimina la generación de un diálogo oculto por cada fila del catálogo, reduciendo el DOM y el coste de renderizado en catálogos grandes.
- Personal utiliza un único diálogo compartido para editar usuarios y otro para restablecer credenciales. Los formularios se configuran mediante delegación de eventos al seleccionar una fila, evitando duplicar dos diálogos por cada cuenta.
- La búsqueda de personal y la auditoría tienen regiones de búsqueda semánticas y una sola acción clara para retirar filtros.
- Catálogo ofrece una acción explícita para limpiar filtros, sin alterar los filtros activos mientras el usuario consulta los resultados.
- Configuración inicial comunica el requisito real de contraseña de propietario y activa la validación mínima del navegador, manteniendo la validación del servidor.
- El detalle de producto ya no duplica el retorno al catálogo cuando existe una ruta de navegación superior; además, diferencia un producto inactivo de una existencia disponible.
- Se añadieron pruebas de integración para comprobar que los diálogos compartidos se renderizan una sola vez y que los nuevos nombres de módulos se muestran según permisos.

Estos cambios mantienen las rutas POST, los identificadores de producto/usuario, los permisos, CSRF, la persistencia y el modelo server-rendered existente.

## Contratos que se deben preservar

- Backend como autoridad de permisos, validación, CSRF y persistencia.
- HTMX/SSE existente y sus protecciones frente a reemplazos de regiones con interacción activa.
- Diálogos nativos y formularios POST existentes.
- Operación offline y ausencia de dependencias visuales remotas.
- Acciones destructivas con confirmación y errores de formulario persistentes.
- Catálogo y auditoría con tablas dentro de contenedores de scroll, nunca con desbordamiento de toda la página.

## Validación pendiente

Los cambios fueron escritos en GitHub sobre `main`, pero esta intervención no dispone de un entorno local de ejecución del proyecto ni de un navegador Playwright conectado al servidor TAWAR. Por tanto, no se declara que las pruebas automatizadas o la inspección visual en 360, 768, 1024, 1366 y 1920 px hayan sido ejecutadas.

La validación de aceptación pendiente incluye:

- Ejecutar `ruff check .`, `ruff format --check .`, `mypy` y `pytest` según el flujo del repositorio.
- Ejecutar la aplicación y revisar autenticación, bloqueo, cuenta, conexión QR, dashboard, catálogo, categorías, detalle, importación, personal y auditoría.
- Probar HTMX/SSE con una edición activa y diálogos abiertos para verificar que no se pierdan cambios.
- Inspeccionar 360×640, 768×1024, 1024×768, 1366×768 y 1920×1080.
- Comprobar navegación por teclado, Escape, foco visible, reduced motion y scroll horizontal confinado a tablas.
- Revisar visualmente densidad, alineación y consistencia de cada módulo y corregir cualquier regresión detectada.

Este documento registra una intervención inicial y no marca la reestructuración integral como finalizada hasta completar esa validación.
