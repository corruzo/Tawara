# TAWAR: arquitectura y reglas del proyecto

## 1. Qué es
Sistema OFFLINE para licorerías y expendios de licor que reemplaza el papel donde se anotan los despachos y consumos de clientes (cervezas por barra, saldos prepagados, cuentas). Corre en un servidor local (laptop con Windows 10/11 o Linux) y se usa desde tablets o celulares del personal por LAN, con un router con/sin internet. Debe seguir funcionando con apagones, WiFi inestable y mucho tráfico en horas pico.

Glosario: cliente, cuenta (account), credencial (credential: llave que identifica una cuenta), recarga (topup), despacho (dispatch), movimiento (movement), turno (shift), dispositivo (device), usuario/empleado (user).

## 2. Stack
- Última versión estable de Python. Fijar requires-python en pyproject.toml y verificar que cada dependencia la soporte.
- Ejecución: fastapi, uvicorn, jinja2, python-multipart. Cualquier otra dependencia requiere justificación escrita.
- Interfaz: Jinja2 + HTMX guardado localmente en static/vendor (versión fija). CSS propio, sin frameworks ni paso de compilación.
- Base de datos: SQLite con el módulo estándar sqlite3. Sin ORM, SQL plano en repositorios.
- Desarrollo: pytest, httpx, ruff, mypy.
- Prohibido en ejecución: llamadas a internet, CDNs, fuentes remotas, telemetría.

## 3. Capas (las dependencias solo apuntan hacia adentro)
domain -> application -> infrastructure -> interfaces
- domain: entidades, enums, permisos, errores y reglas puras. Sin I/O ni frameworks.
- application: casos de uso (un servicio por archivo) que dependen de puertos (typing.Protocol) definidos en application/ports.py.
- infrastructure: SQLite, unidad de trabajo, migraciones, hashing, contraseñas, reloj, logging. Implementa los puertos. Todo el SQL vive aquí.
- interfaces: web (rutas delgadas: validan entrada, llaman al servicio, renderizan) y CLI. Cero lógica de negocio.

Árbol propuesto:
src/tawar/{config.py, main.py, __main__.py}
src/tawar/domain/
src/tawar/application/{ports.py, services/}
src/tawar/infrastructure/{db/(connection, uow, migrator, migrations/), repositories/, security/, clock.py, logging.py}
src/tawar/interfaces/{web/(app.py, deps.py, routes/, templates/, static/), cli.py}
tests/{unit/, integration/, conftest.py}
data/ (base, respaldos y logs; fuera de git)

Variables de entorno: prefijo TAWAR_*.

## 4. Reglas de código
- Tipado completo y mypy sin errores. ruff sin errores.
- Funciones cortas y con una sola responsabilidad. Un archivo = una responsabilidad.
- Sin estado global mutable. Dependencias inyectadas (constructor o fábrica).
- Excepciones de dominio propias, convertidas a HTTP en UN solo módulo. Prohibido `except Exception` que oculte errores.
- Identificadores y comentarios técnicos en inglés. Textos de interfaz y docstrings en español.
- Los logs nunca contienen PIN, contraseñas, tokens ni cookies.

## 5. Integridad de datos
1. Dinero y cantidades siempre en enteros (nunca float).
2. Todo en UTC ISO-8601; la hora local de America/Caracas solo se calcula al mostrar.
3. Los registros críticos (auditoría y libro de movimientos) son SOLO-AGREGAR: triggers que abortan UPDATE y DELETE, seq consecutivo y cadena de hashes (hash = SHA-256 de prev_hash + JSON canónico del registro). Las correcciones son registros compensatorios.
4. Toda escritura crítica recibe una idempotency_key para que un reintento no duplique.
5. Escrituras en transacciones BEGIN IMMEDIATE. Una operación de negocio y su registro de auditoría se confirman en la MISMA transacción.

## 6. Seguridad
- Secretos con hashlib.scrypt, sal única por usuario, parámetros guardados en el hash, comparación en tiempo constante.
- Sesiones en base de datos (revocables). En la base solo se guarda el hash del token de sesión.
- Autorización por permisos (Permission), nunca comparando nombres de rol en rutas o servicios.
- Protección contra fuerza bruta, bloqueo por inactividad y principio de mínimo privilegio.

## 7. Robustez
- SQLite: journal_mode=WAL, synchronous=FULL, foreign_keys=ON, busy_timeout.
- Debe recuperarse de un apagón sin intervención manual y sin corrupción.
- Migraciones numeradas con checksum; si una migración aplicada cambia, el arranque falla.

## 8. Cómo trabaja el agente
- Lee docs/WORKFLOW.md al iniciar cada sesión.
- Antes de codificar, presenta un plan breve y espera confirmación cuando haya decisiones de diseño abiertas.
- Implementa SOLO lo que pide el prompt actual. No adelantes etapas futuras.
- No modifiques pruebas para hacerlas pasar sin explicar por qué.
- Al terminar: pytest, ruff y mypy en verde, y un reporte con decisiones tomadas y pendientes.

## 9. Hoja de ruta (informativa, no implementar por adelantado)
1. Cimientos, usuarios, login, roles y auditoría. 2. Dispositivos y turnos. 3. Catálogo de productos. 4. Clientes y cuentas. 5. Libro de movimientos (recargas y despachos). 6. Anulaciones, autorización puntual de supervisor, cierre de turno y reportes. 7. Respaldo, verificación y arranque automático. Fase 2: identificación por QR con lector, ticket térmico con QR y respaldo por código + cédula.

