# Fase 1.1 — concurrencia, ciclo de vida e integridad SQLite

- **Fecha:** 2026-11-24
- **Base:** commit local de Fase 0 `56bd0a5`
- **Estado:** implementado y validado en Windows / Python 3.12.10 / SQLite 3.49.1.

## Problema y causa raíz

Antes del cambio, `main()` abría una sola `sqlite3.Connection`, se la pasaba a `create_app`, y `app.py` la guardaba como `app.state.db_connection`. Las dependencias web construían todos los repositorios y unidades de trabajo sobre esa conexión. FastAPI puede ejecutar rutas síncronas en hilos distintos; `check_same_thread=False` solo permitía el uso desde hilos distintos y no evitaba que dos requests compartieran estado transaccional, cursor o commits.

Además:

- el UoW no rechazaba una transacción preexistente en la conexión;
- `SqliteAuditLog.record` leía la última secuencia y la insertaba sin proteger ese par de operaciones cuando se llamaba fuera de un UoW;
- el desbloqueo de una sesión y su evento de auditoría eran commits separados;
- intentos fallidos concurrentes calculaban el lockout con un `failed_count` leído antes de adquirir el lock de escritura, pudiendo omitir el umbral;
- la comprobación de versión de esquema en `/health` iniciaba una transacción de escritura vía `Migrator`.

No hay tablas ni operaciones de ventas/saldos/despachos en el repositorio actual; esta fase asegura las operaciones existentes y la base para casos comerciales futuros, no certifica integridad de libros comerciales que aún no existen.

## Solución

1. **Conexión por request:** el lifespan abre una conexión solo para migraciones y la cierra antes de aceptar requests. El middleware abre un `connection_scope` por request no estático, lo registra en `request.state` para los repositorios del mismo request y lo cierra al salir incluso por excepción. Se elimina `app.state.db_connection` y la conexión inyectada desde `main()`.
2. **Afinidad de hilo:** se conserva `check_same_thread=False` porque middleware ASGI y endpoints síncronos pueden usar secuencialmente la conexión de un mismo request desde hilos diferentes. El aislamiento se obtiene con conexiones diferentes por request, no con esa opción.
3. **Configuración SQLite:** se conservan WAL, `synchronous=FULL`, foreign keys y `busy_timeout=5000`; el parámetro `timeout` de `sqlite3.connect` queda en 5 s para corresponder al busy timeout efectivo.
4. **Transacciones:** el UoW rechaza conexiones que ya están dentro de una transacción, usa `BEGIN IMMEDIATE` para escritura por defecto, confirma solo su propia transacción y revierte al fallar, también ante excepciones que derivan de `BaseException`.
5. **Locks visibles:** si SQLite agota espera por `SQLITE_BUSY`/`SQLITE_LOCKED`, el servidor devuelve HTTP 503 con `Retry-After: 1`; operaciones no se presentan como exitosas. Tras liberar el lock, el cliente puede repetir la solicitud.
6. **Auditoría y servicios:** una inserción de auditoría aislada abre su propia transacción inmediata para serializar secuencias; dentro de transacciones de negocio usa la transacción exterior. Desbloqueo de sesión y auditoría ahora confirman/revierten juntos.
7. **Carrera de lockout:** el contador de fallos se vuelve a leer después de tomar el lock `BEGIN IMMEDIATE`; el lockout se aplica al alcanzar el umbral incluso si varios intentos comenzaron sobre la misma lectura anterior.
8. **Lectura de salud:** obtener la versión de esquema consulta de forma read-only; no pide un lock de escritura en cada `/health`.

## Pruebas añadidas o fortalecidas

- Cuatro solicitudes HTTP sincronizadas con una barrera: cada una recibe una conexión distinta; todas responden y las conexiones están cerradas al completar.
- Cinco verificaciones de PIN incorrecto simultáneas sincronizadas antes de sus transacciones: el contador alcanza cinco y se crea un único evento de bloqueo.
- Doscientas escrituras de auditoría en ocho workers sincronizados: no hay pérdida/colisión y la cadena se verifica íntegra.
- Lectura desde otra conexión mientras una escritura `BEGIN IMMEDIATE` sigue sin confirmar: el lector ve solo datos confirmados; luego ve la escritura tras commit.
- Espera de lock con `busy_timeout=50` en prueba: el error deja la conexión recuperable; al liberar el escritor, una transacción posterior tiene éxito.
- Request HTTP bloqueado: devuelve 503 y `Retry-After`; repetir tras liberar el lock confirma exactamente una fila.
- Cierre de `connection_scope` tras salida normal y excepción.
- UoW rechaza una transacción externa sin confirmarla; rollback elimina su trabajo pendiente.
- Operación de usuario más evento de auditoría revierten juntos; fallo al auditar un desbloqueo deja la sesión bloqueada.
- `get_current_schema_version` es read-only, tanto con esquema ausente como aplicado.

Las pruebas usan SQLite real, archivos temporales, conexiones independientes, `ThreadPoolExecutor`, `Barrier` y `Event`; no representan concurrencia con ejecución secuencial. El timeout de 50 ms se configura solo en pruebas para producir un lock failure determinista; producción conserva 5000 ms.

## Decisiones y límites conocidos

- SQLite sigue siendo apropiado para un servidor local con archivo en disco local. No usar la DB activa en SMB/NAS/carpeta sincronizada.
- `BEGIN IMMEDIATE` reserva el escritor al inicio de la operación; no habilita escritores paralelos, evita que dos operaciones dejen sus lecturas-escrituras intercaladas. Las lecturas de WAL pueden continuar viendo la última versión confirmada.
- No se ha hecho benchmark en LAN, portátil de menor capacidad ni hardware comercial. Cuatro requests simultáneas de prueba verifican aislamiento funcional, no un número de usuarios soportado, latencia ni throughput.
- Solo se ha validado en Windows con Python 3.12.10 y SQLite 3.49.1; Linux aún requiere ejecución en CI/hardware objetivo.
- El middleware mantiene la conexión durante la duración de la respuesta ordinaria. No hay endpoints streaming actuales; futuras respuestas SSE/streaming no deben retener esa conexión/transacción y necesitarán un ciclo de vida dedicado.
- El esquema actual no modela operaciones comerciales. Al agregarlas, cada movimiento, saldo derivado, idempotency key, auditoría y evento/outbox deberá estar en la misma transacción; deben añadirse pruebas de invariantes comerciales específicas.
- La política HTTP 503 permite reintento controlado, no ejecuta reintentos ilimitados en servidor. El cliente debe preservar una clave idempotente para comandos comerciales futuros.
- Persisten riesgos de etapas previas: H-01 de rate-limit para IDs de personal inexistentes, CSRF/TLS, backups y restore; revisar la hoja [TECHNICAL_ROADMAP.md](./TECHNICAL_ROADMAP.md) antes de uso comercial.

## Validación de esta fase

- `python -m pytest`: **45 passed**, una advertencia de deprecación de `starlette.testclient` con `httpx`.
- `ruff check .`: **OK**.
- `ruff format --check .`: **OK**.
- `mypy`: **OK** (48 módulos fuente).

La suite y las comprobaciones se ejecutaron después de los últimos cambios en código y pruebas; tras esa validación solo se editó esta documentación.
