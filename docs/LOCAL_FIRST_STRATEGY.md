# Estrategia local-first y operación LAN

## Propósito y estado

El objetivo de producto es una instalación independiente por comercio: una computadora local mantiene la verdad de los datos y sirve la interfaz a los dispositivos de la LAN. Las operaciones comerciales normales no deben requerir Internet.

- **Implementado:** FastAPI sirve páginas y API desde el equipo local; SQLite usa un archivo local, WAL, `synchronous=FULL`, claves foráneas y `busy_timeout`; cada request no estático posee una conexión exclusiva con cierre contextual; hay autenticación, migraciones, auditoría y SSE con outbox para personal/auditoría.
- **Parcial:** la UI reconecta y refresca secciones de personal/auditoría; las funciones comerciales todavía no existen y no publican eventos. El modal de conexión genera localmente un QR con direcciones IPv4 privadas detectadas; no administra direcciones ni configura el firewall.
- **No implementado:** funciones comerciales, copia/restauración y despliegue como servicio.
- **Riesgos pendientes:** TLS/firewall por instalacion, backups, reconexion de UI y prueba de carga LAN. CSRF, cabeceras, config host/transporte y HTMX 2.0.8 local estan implementados; SHA-256 pendiente.

## Red local: modo operativo

### Comportamiento actual

El punto de entrada `python -m tawar` aplica migraciones y levanta Uvicorn con valores predeterminados `0.0.0.0:8000`. El modal «Conectar teléfono», disponible en el acceso y en el menú de cuenta, detecta direcciones IPv4 privadas compatibles con el enlace del servidor y genera un QR SVG sin servicios externos. Si hay varias, se debe elegir la que comparte la red Wi-Fi del teléfono; interfaces virtuales o VPN pueden no ser accesibles. Si el servidor escucha solo en localhost, no hay una dirección privada compatible o está configurado detrás de un proxy HTTPS, el modal informa que no puede generar un enlace directo. El puerto/firewall no se cambia automáticamente y debe permitirse solo en la red privada. La configuración admite archivo TOML o variables `TAWAR_*`, con rutas relativas al directorio de trabajo actual.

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

### Estado de la actualización en vivo

HTMX 2.0.8 se distribuye localmente en `static/vendor/htmx.min.js` (51,250 bytes; licencia Zero-Clause BSD registrada). El navegador confirmo que la biblioteca carga y que la verificacion de auditoria por HX funciona. Su SHA-256 sigue pendiente de verificar.

El navegador usa `EventSource` contra `/events`. La migración `0006_realtime_events.sql` añade un outbox duradero asociado a filas inmutables de auditoría. Cada cambio publicado comparte la transacción de su auditoría; los mensajes contienen solo el tema y la secuencia de auditoría, nunca nombres, credenciales ni datos de negocio.

La vista de personal se actualiza al recibir cambios de usuarios y la de auditoría al recibir actividad. El indicador de conexión y las notificaciones de interfaz informan estado y reconexión; si el cursor de replay no es válido o quedó demasiado atrás, la UI vuelve a consultar la sección actual. Los roles sin `MANAGE_USERS`/`VIEW_AUDIT` no reciben esos temas.

El flujo abre conexiones SQLite breves e independientes para leer el outbox. Revalida periódicamente sesión y permisos sin actualizar `last_seen_at_utc`, por lo que un stream o su heartbeat no mantiene viva una sesión inactiva. Los comandos continúan por HTTP y conservan la validación CSRF.

### Alcance pendiente

Ampliar el outbox a ventas, caja, inventario, tareas u otros módulos cuando existan sus modelos y operaciones. No refrescar toda la aplicación por cada evento ni enviar el libro completo a todos los dispositivos.

HTMX sigue limitado a solicitudes parciales; SSE es el canal unidireccional de invalidación. Verificar el SHA-256 de HTMX antes de publicar.

## Seguridad y sesiones en LAN

- Login de dueño por contraseña y login de personal por PIN, sesiones de 256 bits y solo el hash persistido; secretos hasheados con scrypt; roles ligados a permisos.
- Cookies centralizadas: sesión `HttpOnly`, `SameSite=Strict`, 12 h; dispositivo `HttpOnly`, `SameSite=Lax`, 365 días; semilla CSRF preautenticación `HttpOnly`, `SameSite=Strict`, una hora. `Secure` se activa en modo `https_proxy`; HTTP LAN no cifra credenciales ni sesión.
- Métodos inseguros requieren token CSRF ligado a sesión o a semilla aleatoria previa al login. Origin/Referer se validan cuando existen; si faltan, el token y un Host confiable siguen siendo obligatorios.
- Host confiable incluye localhost e IP privadas/loopback/link-local; nombres DNS locales deben enumerarse exactamente en `trusted_hosts`. No se confían encabezados `X-Forwarded-*`; Uvicorn usa `proxy_headers=False`.
- Jinja2 autoescapa los valores; se retiraron interpolaciones HTML inseguras, scripts/estilos inline y se aplica CSP same-origin sin `unsafe-inline`.
- Las cabeceras centrales incluyen CSP, `nosniff`, política de referrer/permisos, framing denegado y `no-store` en páginas dinámicas. HSTS solo se envía en el modo HTTPS declarado.
- El límite por cuenta/identificador, dispositivo e IP se comprueba dentro de transacciones; el bypass por identificadores inexistentes de H-01 fue corregido y tiene pruebas de concurrencia.
- HTMX 2.0.8 procesa hx-*; la configuracion evita que inyecte estilos bloqueados por CSP, y el boton de verificacion de auditoria fue probado en navegador.
- El id de dispositivo es una cookie aleatoria del navegador, no una identidad fuerte del equipo; el cliente puede perderla o cambiarla. No usarlo como única autenticación.
- El hashchain detecta cambios locales solo si se verifica contra ancla fiable; no es una firma externa ni impide reemplazar toda la base.

Antes de habilitar una red de producción, desplegar HTTPS si la red no es de confianza, restringir el firewall, configurar los nombres exactos en `trusted_hosts`, probar recuperación/backups y validar la política de auditoría. Los controles web implementados no cifran HTTP ni sustituyen la seguridad del host local.

## Elección de motor

Mantener SQLite en esta fase y mantener el archivo en disco local del servidor. PostgreSQL será justificable si el benchmark de picos demuestra contención de escrituras fuera del SLA, o si se requiere DB multi-host/operación centralizada. Ambos modos deben funcionar sin Internet una vez instalados. No confundir “PostgreSQL local” con “depender de cloud”.
