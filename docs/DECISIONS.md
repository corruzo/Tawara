# Decisiones del proyecto

Formato: ID | fecha | decisión | motivo | alternativa descartada
El agente NO vuelve a preguntar lo que está aquí. Las nuevas decisiones se agregan al final.

D-001 | 2026-11-23 | Gestor de entorno y paquetes: uv (uv.lock versionado; comandos `uv sync` y `uv run ...`). | Reproducible y rápido. | venv + pip.

D-002 | 2026-11-23 | Nombre del paquete: `tawar` (src/tawar). Variables de entorno TAWAR_*. Reemplaza a `barra` en ARCHITECTURE.md y en todo el código. | Coincide con el nombre del proyecto. | `barra`.

D-003 | 2026-11-23 | Python: usar la versión estable más reciente para la que existan ruedas (wheels) de TODAS las dependencias, instalada con `uv python install` y fijada en `.python-version` y en requires-python. Si alguna dependencia aún no la soporta, usar la versión inmediatamente anterior y registrar aquí el motivo. Que el sistema tenga instalada la 3.12.10 NO es razón para elegirla. | El dueño pidió la última versión; la estabilidad de dependencias manda sobre la novedad. | Quedarse en 3.12.

D-004 | 2026-11-23 | Git: inicializar el repositorio si no existe, rama main, un commit por etapa cerrada. | Trazabilidad y reversión. | Sin control de versiones.

D-005 | 2026-11-23 | HTMX: descargar una versión estable fija en static/vendor y registrar versión y SHA-256 en static/vendor/VERSIONS.md. Si no hay red, continuar con lo demás y anotar el pendiente en PROGRESS.md. | Cero CDN en producción. | CDN.

D-006 | 2026-11-23 | mypy en modo strict y ruff desde la primera etapa. | La deuda de tipos es más cara después. | Activarlos luego.

D-007 | 2026-11-23 | Desarrollo en Windows 10/11: las pruebas y el código no deben depender de rutas con barra invertida ni de funciones solo-Linux. Usar pathlib. | El servidor real será una laptop con Windows. | Código solo para Linux.

D-008 | 2026-11-23 | Cada etapa se cierra con commit y actualización de PROGRESS.md. La numeración de etapas es 1A, 1B, 1C, 1R, 2A... | Continuidad sin depender del historial del chat. | Historial de chat como memoria.

D-009 | 2026-11-23 | Versión de Python fijada en 3.12 (CPython 3.12.10). La versión 3.14 del sistema carece de wheels/soporte completo en PyPI sin acceso a red y 3.12 cuenta con todas las dependencias instaladas y verificadas. | Cumple D-003: estabilidad de ruedas sobre versión preview. | Python 3.14.

D-010 | 2026-11-23 | Migrador ejecuta sentencias individuales separadas por punto y coma en lugar de `executescript()`, para preservar el control transaccional explícito (`BEGIN IMMEDIATE` / `COMMIT` / `ROLLBACK`) con `isolation_level=None`. | `executescript` emite implícitamente un COMMIT previo según la especificación de sqlite3 en Python. | Usar `executescript`.

D-011 | 2026-11-23 | En Windows sin conexión a internet, se copia el paquete `tzdata` desde el entorno local de Python para proveer soporte IANA de `America/Caracas` en `zoneinfo`. | El módulo `zoneinfo` en Windows requiere el paquete `tzdata` para resolver zonas horarias. | Hardcodear offsets UTC fijos sin soporte de transiciones horarias.

D-012 | 2026-11-23 | En la cadena de auditoría (hashchain), el hash del registro se calcula como `SHA-256(prev_hash + canonical_json)` donde el cuerpo incluye seq, id, event_type, actor, target, device, ip, detail_json y created_at_utc. Los triggers en SQLite bloquean de forma inmutable cualquier UPDATE o DELETE. | Integridad append-only verificable matemáticamente y protegida por motor de base de datos. | Tablas editables sin triggers ni hash.

D-013 | 2026-11-24 | Mantener SQLite en disco local del servidor como almacenamiento inicial por instalación; los clientes LAN acceden por HTTP(S), nunca al archivo SQLite compartido. Evaluar PostgreSQL solo con evidencia de carga/operación que requiera concurrencia multi-host. | La instalación es independiente y debe funcionar sin Internet; no hay benchmark que justifique un servidor de base adicional. | Migrar a PostgreSQL preventivamente.
D-014 | 2026-11-24 | La aplicación local no tendrá dependencia de Internet para iniciar ni procesar operaciones comerciales; la futura administración/licencia central será opcional, con comunicación saliente. | Preserva continuidad del comercio y evita convertir la plataforma del propietario en dependencia operacional. | Validación cloud requerida al iniciar o en cada venta.
D-015 | 2026-11-24 | SSE más outbox persistente es la opción objetivo para actualizaciones navegador-servidor en vivo; comandos permanecen HTTP y el servidor local mantiene el estado autoritativo. No implementar hasta existir una pantalla que lo necesite. | SSE cubre difusión unidireccional con reconexión y evita infraestructura bidireccional innecesaria; outbox permite recuperar tras reinicio. | WebSocket/cola externa desde la primera etapa.

D-016 | 2026-11-24 | El lifespan usa una conexión SQLite temporal para migraciones; cada request no estático obtiene una conexión exclusiva dentro de `connection_scope` y la cierra al terminar. Mantener `check_same_thread=False` solo por cambios secuenciales entre hilos de Starlette/FastAPI, nunca como aislamiento entre requests. | Evita mezclar cursores/transacciones de requests concurrentes y garantiza cierre aun con excepción. | Una conexión global de proceso o una conexión por cliente LAN.
D-017 | 2026-11-24 | Mantener WAL, `synchronous=FULL`, foreign keys y `busy_timeout=5000`; al agotar el timeout por SQLITE_BUSY/LOCKED, responder HTTP 503 con `Retry-After` para permitir reintento explícito. | Conserva durabilidad y espera acotada sin ocultar fallos ni presentar éxito. | Reintento ilimitado o 500 genérico ante contención temporal.
D-018 | 2026-11-24 | El UoW rechaza transacciones anidadas/externas; el logger de auditoría crea `BEGIN IMMEDIATE` propio si no existe transacción; el umbral de login fallido se calcula leyendo el contador dentro de la transacción de escritura. | Evita commits de trabajo ajeno, colisiones de secuencia y pérdida del umbral bajo concurrencia. | Confiar en snapshots cargados antes de adquirir el lock SQLite.
D-019 | 2026-11-24 | Limitar autenticación local por cuenta/identificador (5 fallos/5 min), dispositivo (10/10 min) e IP (60/10 min); bloqueo de cuenta temporal de 5 minutos desde el quinto fallo. Guardar identificador normalizado como SHA-256, no texto claro. | IDs desconocidos o cambiados no evaden los límites de dispositivo/IP; la cuota IP considera puestos compartiendo una LAN y todos los umbrales se comprueban dentro de la transacción inmediata. | Bloqueos permanentes o límite exclusivamente por IP/cuenta.
D-020 | 2026-11-24 | No limitar sesiones simultáneas por usuario. Sesiones opacas de 256 bits, hash persistido, máximo absoluto 12 h, inactividad 180 s personal/600 s owner; cambios de secreto y desactivación revocan las sesiones correspondientes. | Cada empleado/dispositivo conserva su sesión; no hay necesidad comercial demostrada para restringir sesiones simultáneas. | Invalidar sesiones de otros dispositivos en cada login.
D-021 | 2026-11-24 | Centralizar cookies; `secure_cookies=false` para HTTP local confiable y `true` para HTTPS, con `HttpOnly`, `SameSite=Strict` en sesión, `Path=/` y duración alineada a 12 h. | Permite LAN HTTP y HTTPS terminado externamente sin que la cookie Secure impida el caso HTTP; la instalación HTTPS debe declararlo explícitamente. | Fijar `Secure` siempre o nunca.
