# Estrategia local-first y operación LAN

## Propósito y estado

El objetivo de producto es una instalación independiente por comercio: una computadora local mantiene la verdad de los datos y sirve la interfaz a los dispositivos de la LAN. Las operaciones comerciales normales no deben requerir Internet.

- **Implementado:** FastAPI sirve páginas y API desde el equipo local; SQLite usa un archivo local, WAL, `synchronous=FULL`, claves foráneas y `busy_timeout`; cada request no estático posee una conexión exclusiva con cierre contextual; hay autenticación, migraciones y auditoría.
- **Parcial:** configuración del host/puerto y cookie de dispositivo existen, pero no hay descubrimiento de servidor ni administración de direcciones.
- **No implementado:** las funciones comerciales, reconexión/sincronización de UI, SSE, copia/restauración y despliegue como servicio.
- **Riesgos pendientes:** TLS/firewall por instalación, backups, reconexión de UI y prueba de carga LAN. CSRF, cabeceras y configuración de host/transporte están implementados; HTMX real sigue pendiente.

## Red local: modo operativo

### Comportamiento actual

El punto de entrada `python -m tawar` aplica migraciones y levanta Uvicorn con valores predeterminados `0.0.0.0:8000`. Los dispositivos acceden con navegador por la IP LAN del servidor, pero Tawara no anuncia esa IP. No hay cliente instalable ni enlace de descubrimiento; la IP debe conocerse externamente. La configuración admite archivo TOML o variables `TAWAR_*`, con rutas relativas al directorio de trabajo actual.

La aplicación no necesita servicios cloud para iniciar ni tiene un flujo de ventas que dependa de ellos. Esto describe el estado técnico, no certifica que el producto comercial terminado opere offline: aún no hay operaciones comerciales implementadas.

### Objetivo de instalación

1. El asistente local inicia el proceso y comprueba la base, las migraciones, la carpeta de datos y el puerto.
2. El instalador presenta una URL LAN estable y una prueba accesible desde otro dispositivo. Recomendar reserva DHCP para el servidor; el producto no debe confiar en que la dirección obtenida por DHCP sea permanente.
3. El firewall se configura para permitir el puerto únicamente en perfil/red privada y no mediante apertura pública automática.
4. El navegador realiza las operaciones contra el servidor; nunca abre, monta ni copia la base directamente.
5. Ante pérdida de Wi-Fi o reinicio del servidor, la UI informa desconexión, evita indicar éxito no confirmado y ofrece reintento. Los comandos no idempotentes incluyen una clave para que un reintento no duplique la operación.
6. El servidor reanuda con el estado duradero confirmado en SQLite. El cliente recupera su sesión según su validez y vuelve a leer el estado del servidor; no hay escritura offline independiente en cada tablet ni sincronización eventual de libros comerciales.

El descubrimiento por mDNS puede evaluarse posteriormente, siempre con URL/IP manual de respaldo. No añadir una dependencia de descubrimiento antes de resolver IP estable y configuración de firewall.

## Persistencia, transacciones y concurrencia

### Real hoy

- Una única base `data/tawar.db` por instancia; `data/` y los ficheros `.db` están ignorados por Git.
- Cada conexión creada por `create_connection` aplica WAL, FULL, foreign keys y busy timeout. `connection_scope` asegura el cierre al salir de su ámbito.
- La unidad de trabajo implementa `BEGIN IMMEDIATE` para escritura y `BEGIN` para lectura. Migraciones tienen checksum y se aplican transaccionalmente.
- El middleware crea una conexión por request no estático; dependencias/repositorios de ese request leen la misma conexión exclusiva desde `request.state`. La conexión se cierra al terminar la respuesta.
- `check_same_thread=False` permite el cambio secuencial entre el hilo ASGI y los workers síncronos de FastAPI; no se comparte una conexión entre requests.
- `SQLITE_BUSY`/`SQLITE_LOCKED` al procesar una escritura se responde como HTTP 503 con `Retry-After`; el `busy_timeout` de producción es 5000 ms.
- `SqliteAuditLog.record` usa `BEGIN IMMEDIATE` propio si el llamador aún no tiene una transacción; si ya hay una, conserva la atomicidad del UoW exterior.
- El estado de login fallido se vuelve a leer dentro de `BEGIN IMMEDIATE`, evitando perder el umbral de bloqueo entre intentos concurrentes.
- La consulta de versión de esquema de `/health` es de solo lectura y ya no inicia una transacción de escritura.
- Las pruebas concurrentes crean conexiones distintas por request y hilo y verifican escrituras/auditoría, lectura mientras se escribe, rollback y reintento tras liberar un lock.
- La prueba de recuperación ejecuta un proceso hijo que termina con una transacción sin commit y verifica que SQLite vuelve a abrir la base sin el registro incompleto. Esto no reproduce un corte de energía del equipo ni una avería de disco.
- No hay idempotency keys de operaciones comerciales ni esquema comercial que validar.

### Riesgo concreto de concurrencia

La causa original era que `main()` creaba una conexión y la pasaba a `create_app`, que la publicaba en `app.state`; todas las dependencias construían repositorios y UoW sobre la misma conexión. `check_same_thread=False` desactiva una comprobación de afinidad, pero no aisla las secuencias de transacción de requests concurrentes.

**Solución aplicada en Fase 1.1:** el lifespan usa una conexión exclusiva para migrar y la cierra; el middleware abre un contexto SQLite separado para cada request, expone la conexión en el estado del request y el contexto la cierra al completar o fallar. No se modificaron WAL/FULL/foreign keys; el timeout de conexión se alineó con el `busy_timeout` efectivo de 5 segundos. Los locks agotados producen un fallo explícito y reintentable, no un éxito falso.

El UoW ahora rechaza comenzar si la conexión ya tiene una transacción, para no confirmar trabajo ajeno; revierte ante excepciones. El desbloqueo de sesión y su auditoría comparten una transacción. El repositorio de auditoría hace atómica su lectura-asignación-escritura de secuencia incluso cuando se le invoca fuera de otro UoW.

Esta estrategia conserva un proceso de aplicación por base y serialización de escritores propia de SQLite. No es una afirmación de capacidad para una cantidad determinada de clientes; se requiere benchmark en el hardware y red objetivo antes de establecer un límite.

### Respaldo y recuperación propuestos

- Usar la API de backup de SQLite o snapshot coherente; no copiar solo `tawar.db` mientras WAL está activo y tratarlo como backup completo.
- Guardar snapshots con retención en un destino local distinto del disco del servidor; exportación externa cifrada puede añadirse opcionalmente, nunca como requisito para operar.
- Verificar cada snapshot (`integrity_check`, versión del esquema y auditoría) y practicar restauración en una ubicación nueva, sin sobrescribir la única copia.
- Mostrar último backup satisfactorio, espacio disponible y estado de recuperación. Alertar si no hay copia reciente.
- Al reiniciar tras corte, SQLite/WAL recupera commits válidos; el backup cubre fallos que WAL no puede remediar.
- Proteger tanto la base como copias: incluyen identificadores, datos comerciales y hashes de credenciales.

No usar una carpeta sincronizada/cloud como la ubicación activa de la base ni colocar SQLite WAL sobre un recurso compartido de red.

## Interfaz y actualización en vivo

### Hallazgo verificado sobre HTMX

El archivo de [HTMX local](../src/tawar/interfaces/web/static/vendor/htmx.min.js) contiene el comentario `HTMX local placeholder` y `console.log`; mide 152 bytes y su SHA-256 es `056a62f31b89fca522c718ff98cee52aa79a367220ab7c5ad0f66f2541f54377`. `base.html` lo carga con `defer`. `admin_audit.html` tiene `hx-get` y `hx-target`, y rutas revisan `HX-Request`, pero el script no implementa HTMX y la interacción no puede funcionar como está. No declarar HTMX instalado hasta sustituirlo por una versión real, fijada y con licencia/hash registrados.

La plantilla base tampoco implementa indicación real de conexión: muestra estáticamente «En línea». No se detecta SSE, EventSource o WebSocket.

### Estrategia propuesta para eventos

Preferir SSE para mensajes del servidor a los navegadores y HTTP para comandos. SSE funciona sobre HTTP y evita un protocolo bidireccional innecesario. Usar un outbox persistente, no solo una cola Python en memoria:

1. El caso de uso valida y escribe el cambio, auditoría, clave de idempotencia y evento del outbox en una transacción.
2. Al commit, el endpoint SSE hace disponible un evento con identificador ordenado, tipo de recurso y versión; evitar incluir datos sensibles.
3. El navegador recibe eventos para invalidar/refrescar la vista pertinente. No aplicar el mismo evento comercial más de una vez.
4. Al reconectar tras desconexión/reinicio, el cliente envía `Last-Event-ID`. Si el cursor ya no está disponible o se detecta un salto, volver a consultar el estado autoritativo por HTTP.
5. Cada flujo valida la sesión/permiso, usa heartbeat y limpieza de suscripción. Los errores se reflejan como desconectado; los comandos no se aceptan como exitosos hasta confirmación del servidor.

Los cambios que requieren actualización incluyen, según el dominio futuro: caja/turno y responsable, saldo/movimientos de cuenta, catálogo, actividad crítica y estado de conexión. No refrescar toda la aplicación por cada evento ni enviar el libro completo a todos los dispositivos.

No agregar todavía una extensión SSE a HTMX: primero obtener y verificar HTMX real. Una implementación nativa `EventSource` evita otra dependencia, pero se elegirá cuando exista una pantalla comercial real que necesite el flujo.

## Seguridad y sesiones en LAN

- Login de dueño por contraseña y login de personal por PIN, sesiones de 256 bits y solo el hash persistido; secretos hasheados con scrypt; roles ligados a permisos.
- Cookies centralizadas: sesión `HttpOnly`, `SameSite=Strict`, 12 h; dispositivo `HttpOnly`, `SameSite=Lax`, 365 días; semilla CSRF preautenticación `HttpOnly`, `SameSite=Strict`, una hora. `Secure` se activa en modo `https_proxy`; HTTP LAN no cifra credenciales ni sesión.
- Métodos inseguros requieren token CSRF ligado a sesión o a semilla aleatoria previa al login. Origin/Referer se validan cuando existen; si faltan, el token y un Host confiable siguen siendo obligatorios.
- Host confiable incluye localhost e IP privadas/loopback/link-local; nombres DNS locales deben enumerarse exactamente en `trusted_hosts`. No se confían encabezados `X-Forwarded-*`; Uvicorn usa `proxy_headers=False`.
- Jinja2 autoescapa los valores; se retiraron interpolaciones HTML inseguras, scripts/estilos inline y se aplica CSP same-origin sin `unsafe-inline`.
- Las cabeceras centrales incluyen CSP, `nosniff`, política de referrer/permisos, framing denegado y `no-store` en páginas dinámicas. HSTS solo se envía en el modo HTTPS declarado.
- El límite por cuenta/identificador, dispositivo e IP se comprueba dentro de transacciones; el bypass por identificadores inexistentes de H-01 fue corregido y tiene pruebas de concurrencia.
- Aunque el JavaScript local adjunta CSRF a solicitudes HX, HTMX está simulado por un placeholder y `hx-*` no funciona realmente.
- El id de dispositivo es una cookie aleatoria del navegador, no una identidad fuerte del equipo; el cliente puede perderla o cambiarla. No usarlo como única autenticación.
- El hashchain detecta cambios locales solo si se verifica contra ancla fiable; no es una firma externa ni impide reemplazar toda la base.

Antes de habilitar una red de producción, desplegar HTTPS si la red no es de confianza, restringir el firewall, configurar los nombres exactos en `trusted_hosts`, probar recuperación/backups y validar la política de auditoría. Los controles web implementados no cifran HTTP ni sustituyen la seguridad del host local.

## Elección de motor

Mantener SQLite en esta fase y mantener el archivo en disco local del servidor. PostgreSQL será justificable si el benchmark de picos demuestra contención de escrituras fuera del SLA, o si se requiere DB multi-host/operación centralizada. Ambos modos deben funcionar sin Internet una vez instalados. No confundir “PostgreSQL local” con “depender de cloud”.
