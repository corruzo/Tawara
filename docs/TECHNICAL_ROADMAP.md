# Hoja de ruta técnica posterior a la Fase 0

Este orden atiende primero la confiabilidad y seguridad de la base existente; no implementa funcionalidades comerciales en esta auditoría. Las etapas son propuestas y deben confirmarse contra el estado del producto antes de comenzar.

## Prioridades

| Prioridad | Trabajo | Resultado / puerta de aceptación |
|---|---|---|
| P0 — Resuelto en Fase 1.2 | H-01: el rate limiting de login fue corregido. Se limita por identidad, dispositivo e IP; solicitudes concurrentes revalidan el umbral dentro de `BEGIN IMMEDIATE`; respuestas de fallo son genéricas. | Verificado en Fase 1.2 con suite y pruebas de autenticación/concurrencia. |
| P0 — Validado en Fase 1.3 | CSRF, escape XSS, cabeceras de seguridad, manejo de errores, modos HTTP/HTTPS y hosts exactos de confianza. | Suite completa y validaciones estáticas pasan en Python 3.12.10. HTMX sigue siendo un placeholder. |
| P0 — Operación pendiente | TLS/firewall por instalación, restricción del backend detrás del proxy HTTPS y configuración de `trusted_hosts`. | Tawara no crea certificados ni instala reglas; HTTP LAN es sin cifrado. |
| P1 — Fase 1.1 completada | Eliminar conexión SQLite global; conexión contextual por request, migraciones en lifespan, UoW sin transacciones anidadas, registros de auditoría atómicos y respuesta controlada a locks. | Pruebas deterministas de aislamiento HTTP, escrituras, lecturas durante escritura, rollback, cierre, retry tras lock y consistencia de auditoría. |
| P1 — Fase 1.4 validada por auditoría independiente | Snapshot SQLite online con cierre WAL/SHM, validación estricta de estructura/manifiesto/checksum/integridad/esquema, restore con lock, copia preventiva, migración en staging, reemplazo atómico y limpieza rollback. | 99 pruebas pasaron y 2 quedaron omitidas por plataforma; Ruff, formato, mypy y `git diff --check` pasaron. Ensayar recuperación en una instalación limpia. |
| P1 pendiente | Prueba de carga en hardware LAN representativo y preparación operativa. | Medir p95/contención antes de afirmar capacidad; definir arranque/parada, restauración de ensayo y copia fuera del equipo. |
| P1 | Completar preparación operativa: configuración/ruta de datos estable en Windows y Linux, diagnóstico de IP/puerto, arranque/parada y health check con resultado HTTP apropiado. | Reinicio del servidor con datos intactos; health check distingue fallo de DB; acceso desde un cliente LAN documentado. |
| P2 | Sustituir placeholder por HTMX fijado localmente o retirar los atributos `hx-*` hasta tener archivo real; actualizar versión/hash/licencia. | Interacción verificada sin Internet y sin CDN; recursos servidos localmente. |
| P2 | Acordar contrato de eventos y añadir outbox más SSE solo con pantallas que lo requieran. | Pruebas de autorización, orden, reconexión, `Last-Event-ID`, cliente lento y reinicio; estado final se recupera consultando HTTP. |
| P3 | Implementar casos de uso comerciales uno por uno, con entidades/reglas, permisos, idempotencia y auditoría transaccional. | Cada operación tiene invariante, autorización y pruebas de concurrencia/recuperación antes de UI. |
| Futuro | Añadir plataforma de administración y licencias solo con protocolo firmado/offline aprobado. | Ver [LICENSING_ARCHITECTURE.md](./LICENSING_ARCHITECTURE.md); ninguna dependencia cloud de las operaciones locales. |

La operación de backups y recuperación está descrita en [BACKUP_AND_RECOVERY.md](./BACKUP_AND_RECOVERY.md). Quedan pendientes el cifrado con gestión recuperable de claves, un scheduler de copias y una copia externa, no dependencias de red para la operación comercial.

P0/P1 no se deben saltar para habilitar uso comercial con dinero real. P2 de HTMX es independiente de las operaciones financieras; SSE no es requisito para iniciar la primera pantalla comercial, pero sí para cumplir la visión de actualización en tiempo real antes de declarar dicha capacidad.

## Estado de validación observado en la auditoría inicial (Fase 0)

Entorno del repositorio: Windows, Python 3.12.10. Estas cifras corresponden al baseline de Fase 0, antes de Fase 1.1 y 1.2:

- `.venv\Scripts\python.exe -m pytest`: **36 passed**, una advertencia de deprecación de `starlette.testclient` con `httpx`.
- `.venv\Scripts\ruff.exe check .`: **OK**.
- `.venv\Scripts\ruff.exe format --check .`: **OK**, 54 archivos ya formateados.
- `.venv\Scripts\mypy.exe`: **Falla con cuatro errores existentes**:
  - `src/tawar/infrastructure/repositories/audit_log.py`: comentario `type: ignore` no usado.
  - `src/tawar/interfaces/web/deps.py`: falta anotación de retorno en `require_permission`.
  - `src/tawar/interfaces/web/routes/auth.py`: falta anotación para `user_repo`.
  - `src/tawar/interfaces/web/routes/admin_audit.py`: falta anotación para `user_repo`.

Esta auditoría no modificó código Python ni cambió pruebas. Los resultados son baseline, no una afirmación de que la suite tipada esté verde.

## Validación de Fase 1.2 (histórica)

En Windows con Python 3.12.10, la validación final local ejecutó:

- `.venv\Scripts\python.exe -m pytest`: **62 passed**; una advertencia de
  deprecación de Starlette `TestClient` con `httpx`.
- `.venv\Scripts\ruff.exe check .`: **OK**.
- `.venv\Scripts\ruff.exe format --check .`: **OK**.
- `.venv\Scripts\mypy.exe`: **OK**.

La Fase 1.2 corrigió H-01. Su publicación en la rama de trabajo se realizará junto
con la Fase 1.3 una vez concluida la revisión del diff; las validaciones locales de
Fase 1.3 ya pasan, pero esto no equivale a despliegue comercial.

## Riesgos que mantienen bloqueada una publicación para uso comercial

1. Falta desplegar TLS/firewall y limitar el acceso al backend por instalación; HTTP LAN sigue siendo texto claro.
2. Los backups todavía no tienen cifrado, programación automática ni copia fuera del equipo; la carpeta predeterminada comparte el disco de la base.
3. No hay prueba de carga en red/hardware comercial y no se declara un número de clientes soportado.
4. HTMX está simulado; las acciones `hx-*` no están operativas, aunque la capa local añade CSRF para cuando se instale.

Fase 1.2 documenta la política de autenticación en [AUTHENTICATION_SECURITY.md](./AUTHENTICATION_SECURITY.md). Fase 1.3 describe CSRF, XSS, cabeceras y transporte en [WEB_SECURITY.md](./WEB_SECURITY.md). Resolver los bloqueantes operativos y repetir validación antes de promover binarios/servicio para una instalación comercial.

## Validación de Fase 1.3

Validación local en Windows con Python 3.12.10:

- `.venv\Scripts\python.exe -m pytest`: **72 passed**; una advertencia conocida de
  deprecación de Starlette `TestClient` con `httpx`.
- `.venv\Scripts\ruff.exe check .`: **OK**.
- `.venv\Scripts\ruff.exe format --check .`: **OK**, 64 archivos ya formateados.
- `.venv\Scripts\mypy.exe`: **OK**, 52 archivos fuente.

Las pruebas incluyen CSRF válido/inválido/rotado y vinculado a sesión, origen y
Host no confiables, login/logout, HTMX simulado, efectos laterales, escape XSS,
errores de setup, cookies/cabeceras y HTTP/HTTPS declarado. Esto no valida una
instalación TLS real, HTMX de navegador ni capacidad de carga LAN. El backup/restore
se validó posteriormente en Fase 1.4 con SQLite y filesystem reales, no en hardware
comercial.
