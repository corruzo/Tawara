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

## Cobertura de auditoría y validación real

### Interfaces existentes revisadas

- **Shell autenticado:** sidebar, navegación activa, estado local, perfil, menú de cuenta, cierre de sesión y acceso a conexión móvil.
- **Inicio:** jerarquía del espacio de trabajo, accesos condicionados por permisos y presentación del estado del servidor local.
- **Catálogo e inventario:** segmentos de productos/categorías, filtros, búsqueda, creación y edición de productos, estados, movimientos, importación CSV, exportación, detalle e historial.
- **Categorías:** creación, renombrado, archivo/reactivación y consulta de productos.
- **Personal y usuarios:** listado, búsqueda, roles, estado, edición, bloqueo/desbloqueo, restablecimiento de credenciales y permisos.
- **Auditoría:** filtros por evento/usuario, historial, detalle de eventos y verificación de integridad.
- **Autenticación:** configuración inicial, inicio de sesión, cierre de sesión, bloqueo por inactividad y desbloqueo.
- **Cuenta:** actualización de perfil y cambio de contraseña/PIN.
- **Conexión:** diálogo de conexión desde teléfono y estados de disponibilidad.
- **Errores:** plantillas 403, 404, 500 y 503; rutas 403/404/503 también cuentan con cobertura automatizada específica en sus respectivos tests.

### Reestructuraciones y defectos corregidos

- Las listas de productos por categoría dejaron de precargarse en diálogos individuales. Se usa un único diálogo y un endpoint de consulta bajo demanda, con respuesta sin caché, validación de categoría y renderizado seguro mediante textContent.
- Los diálogos de movimientos de inventario y de edición/restablecimiento de usuarios son compartidos; ya no se multiplica el HTML oculto por cada fila.
- Las pantallas de detalle de producto y previsualización CSV ahora cargan explícitamente la hoja de estilos del espacio de inventario. La inspección visual había revelado que el detalle estaba apareciendo sin su diseño específico.
- El detalle del producto utiliza una jerarquía de dos columnas con resumen de existencia compacto, datos en una zona más amplia e historial tabular. En pantallas estrechas pasa a una columna.
- Las fechas de movimientos se presentan en formato legible y mantienen su valor UTC en el atributo datetime.
- Los formularios de alta, restablecimiento y cambio de clave muestran y validan en el navegador la política que corresponde al rol: PIN de cajero, PIN de supervisor o contraseña de propietario. El servidor sigue siendo la autoridad de validación.
- Las pantallas 403/404 ofrecen una salida coherente según exista una sesión; 503 permite reintentar la ruta actual.
- Los detalles desplegables de auditoría ya no muestran el marcador de flecha nativo.
- Las notificaciones se reubicaron para no tapar las acciones principales del encabezado. Se ajustó también el espacio del perfil lateral para mejorar la lectura del nombre.
- Se corrigió un bloque Jinja de permisos que impedía renderizar el Catálogo después de extraer el diálogo compartido.

### Flujos recorridos en Chromium con Playwright

La ejecución de navegador levanta una instancia aislada de Tawara con SQLite local y Chromium. Se recorrieron estos flujos:

1. Configuración inicial del comercio y creación de propietario.
2. Entrada al dashboard y navegación al catálogo.
3. Creación de categoría y producto, apertura del navegador de productos de la categoría y consulta del detalle.
4. Creación, edición y restablecimiento de credenciales de un usuario cajero.
5. Verificación de integridad del libro de auditoría.
6. Apertura de cuenta personal y comprobación de la política de contraseña.
7. Pantalla de sesión bloqueada, cierre de sesión, inicio de sesión y apertura del diálogo de conexión móvil.
8. Comprobación de que un cajero no puede abrir la administración de usuarios.
9. Revisión responsive del catálogo a 360, 390, 768, 1024, 1366 y 1920 px, comprobando que no aparezca desbordamiento horizontal a nivel de documento y que la barra lateral se oculte/visualice en el breakpoint correspondiente.

Las capturas del recorrido se publican como artefacto del workflow Browser UI. Se inspeccionaron visualmente capturas de Inicio, Catálogo, diálogo de categoría, detalle de producto, Personal, Auditoría, Cuenta, Login, Bloqueo y Catálogo móvil/tablet. Esa inspección permitió detectar y corregir el detalle de producto sin hoja de estilos y las notificaciones que tapaban acciones.

### Cobertura de pruebas automatizadas

- tests/integration/test_inventory.py: catálogo, permisos de cajero, movimientos, categorías, filtros, edición, importación CSV con previsualización, duplicados/atomicidad, exportación y formato de cantidades.
- tests/integration/test_auth.py: login, PIN, recuperación, navegación por permisos, bloqueo por intentos, expiración de sesión, permisos, último propietario, perfil y formularios de usuarios.
- tests/integration/test_web.py: health check, fallo de dependencia de base de datos, página 404 y respuesta JSON de error.
- Workflow Browser UI: recorrido real en Chromium y captura de pantallas.
- Workflow CI: tests, Ruff lint, Ruff format y Mypy en Linux y Windows.

### Funcionalidades que no existen todavía en este repositorio

La inspección del árbol completo de main no encontró rutas, vistas ni servicios de dominio para **Ventas, Compras, Proveedores o Clientes**. Tampoco existe una pantalla independiente de **Configuración comercial**: la configuración actual se limita al primer inicio, la cuenta personal y la conexión. La administración de usuarios está integrada en **Personal**.

No se añadieron módulos vacíos ni se simuló que esas áreas estuvieran reestructuradas. Incorporarlas requiere implementar primero sus flujos y reglas de negocio, no solo crear pantallas.

## Segunda revisión visual real y correcciones responsive

Se inspeccionaron capturas generadas por Chromium/Playwright en el workflow Browser UI, no solo el HTML renderizado. Esta revisión detectó defectos que las comprobaciones anteriores de desbordamiento de página no detectaban:

1. **Catálogo móvil:** la tabla mantenía un ancho mínimo y obligaba a desplazarse lateralmente para consultar datos básicos. Se transformaron sus filas en registros compactos con etiquetas por campo en pantallas de hasta 560 px. El escritorio conserva la tabla de alta densidad. Para perfiles sin permiso de gestión se muestra «Solo consulta» únicamente en el formato móvil, sin crear una columna vacía en escritorio.
2. **Personal móvil:** el listado también dependía de una tabla ancha. Se convirtió en registros apilados con Persona, Rol, Estado de acceso y Acciones claramente identificados. En escritorio se conserva la tabla.
3. **Auditoría móvil:** se mantuvo el desplazamiento horizontal porque el historial contiene columnas densas (fecha, evento, usuario, detalle y hash), pero ahora se indica expresamente que la tabla puede deslizarse para consultar los campos restantes. No se convierte el registro de auditoría en tarjetas.
4. **Notificaciones móviles:** las reglas responsive fijaban simultáneamente el borde superior e inferior del contenedor de toasts. Al estar posicionado de forma fija, el contenedor se expandía por toda la altura disponible y ocultaba la pantalla. Se fijó el borde inferior en automático cuando la notificación se ancla arriba. La captura posterior confirma que el aviso vuelve a ocupar solo su altura real.
5. **Capturas responsive:** se espera a que termine la transición del menú lateral antes de tomar capturas o medir la interfaz, evitando interpretar un estado intermedio de la animación como el diseño final.

## Cobertura ampliada en Chromium

La suite Playwright ahora recorre adicionalmente la edición de productos y el registro de salidas de inventario, y revisa la configuración inicial en móvil. Comprueba desbordamiento horizontal del documento en seis anchos: 360, 390, 768, 1024, 1366 y 1920 px para configuración inicial, catálogo, personal, auditoría, cuenta, bloqueo e inicio de sesión. El catálogo también comprueba que la tabla adaptada no tenga desbordamiento propio y que las columnas esenciales estén visibles a 360 px; personal comprueba sus cuatro campos principales en el formato apilado.

Capturas verificadas visualmente en esta última ejecución:
- Escritorio: configuración inicial, Inicio, Catálogo, detalle de producto, navegador de categorías, Personal, Auditoría, Cuenta, bloqueo, login y acceso denegado.
- Móvil (360 px): configuración inicial, Catálogo, Personal, Auditoría, Cuenta, bloqueo y login.
- Tablet (768 px): Catálogo.

Los flujos de importación CSV y sus validaciones se cubren mediante pruebas de integración del servidor; la previsualización CSV también se inspeccionó en la plantilla y su estructura. Los estados 404, 500 y 503 se inspeccionaron en sus plantillas y cuentan con cobertura de rutas/handlers en la suite de integración; no se declara que cada uno haya sido fotografiado en Chromium en esta ejecución.

## Validación de esta revisión

- Browser UI / Chromium: ejecución satisfactoria, con capturas publicadas en [el artefacto Browser UI](https://github.com/corruzo/Tawara/actions/runs/47000777940).
- CI Linux: 138 pruebas aprobadas; Ruff lint, Ruff format y Mypy aprobados.
- CI Windows: 136 pruebas aprobadas, 2 omitidas; Ruff lint, Ruff format y Mypy aprobados.
- Commit validado: `e15a27a6777cb6569c885e639948c9583c7c849c`.

La validación cubre las interfaces que están implementadas en el repositorio. Ventas, Compras, Proveedores y Clientes siguen sin rutas, vistas ni servicios en `main`; no se consideran módulos revisados ni terminados. Tampoco existe una pantalla independiente de configuración comercial.

### Criterio de finalización

Esta intervención cubre y valida las interfaces que existen hoy en el repositorio. No equivale a declarar terminados módulos comerciales que aún no están implementados. La última validación del código en main (commit f671d316207ba2ae06a2febb727f2587b315cc5e) terminó correctamente: CI en Linux y Windows, y Browser UI en Chromium. El recorrido visual generó capturas descargables en el artefacto del workflow [Browser UI](https://github.com/corruzo/Tawara/actions/runs/46998189297). La aceptación de despliegue aún requiere que el usuario actualice su instalación local y valide el funcionamiento en su equipo y en su red de dispositivos.
