# Hoja de ruta técnica posterior a la Fase 0

Este orden atiende primero la confiabilidad y seguridad de la base existente; no implementa funcionalidades comerciales en esta auditoría. Las etapas son propuestas y deben confirmarse contra el estado del producto antes de comenzar.

## Prioridades

| Prioridad | Trabajo | Resultado / puerta de aceptación |
|---|---|---|
| P0 — Resuelto en Fase 1.2 | H-01: el rate limiting de login fue corregido. Se limita por identidad, dispositivo e IP; solicitudes concurrentes revalidan el umbral dentro de `BEGIN IMMEDIATE`; respuestas de fallo son genéricas. | Verificado: 62 pruebas de suite; pruebas dirigidas de autenticación/concurrencia; Ruff y mypy pasan. |
| P0 — Bloqueante | Completar el modelo de confianza HTTP(S), CSRF, hosts/proxies confiables, firewall y cabeceras para clientes LAN. | La política actual de cookies está documentada, pero no hay token CSRF ni allowlist de origen/host, ni instalación/configuración TLS. No desplegar credenciales reales hasta cerrar estos riesgos. |
| P1 — Fase 1.1 completada | Eliminar conexión SQLite global; conexión contextual por request, migraciones en lifespan, UoW sin transacciones anidadas, registros de auditoría atómicos y respuesta controlada a locks. | Pruebas deterministas de aislamiento HTTP, escrituras, lecturas durante escritura, rollback, cierre, retry tras lock y consistencia de auditoría. |
| P1 pendiente | Prueba de carga en hardware LAN representativo, backup/restore y preparación operativa. | Medir p95/contención antes de afirmar capacidad; backup coherente y restauración en ubicación limpia. |
| P1 | Completar preparación operativa: configuración/ruta de datos estable en Windows y Linux, diagnóstico de IP/puerto, arranque/parada y health check con resultado HTTP apropiado. | Reinicio del servidor con datos intactos; health check distingue fallo de DB; acceso desde un cliente LAN documentado. |
| P1 | Diseñar backup/restore consistente con SQLite, retención y restauración de ensayo. | Backup desde DB activa, integridad verificada, restore en ubicación limpia y procedimiento sin sobrescribir última copia. |
| P2 | Sustituir placeholder por HTMX fijado localmente o retirar los atributos `hx-*` hasta tener archivo real; actualizar versión/hash/licencia. | Interacción verificada sin Internet y sin CDN; recursos servidos localmente. |
| P2 | Acordar contrato de eventos y añadir outbox más SSE solo con pantallas que lo requieran. | Pruebas de autorización, orden, reconexión, `Last-Event-ID`, cliente lento y reinicio; estado final se recupera consultando HTTP. |
| P3 | Implementar casos de uso comerciales uno por uno, con entidades/reglas, permisos, idempotencia y auditoría transaccional. | Cada operación tiene invariante, autorización y pruebas de concurrencia/recuperación antes de UI. |
| Futuro | Añadir plataforma de administración y licencias solo con protocolo firmado/offline aprobado. | Ver [LICENSING_ARCHITECTURE.md](./LICENSING_ARCHITECTURE.md); ninguna dependencia cloud de las operaciones locales. |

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

## Validación de Fase 1.2

En Windows con Python 3.12.10, la validación final local ejecutó:

- `.venv\Scripts\python.exe -m pytest`: **62 passed**; una advertencia de
  deprecación de Starlette `TestClient` con `httpx`.
- `.venv\Scripts\ruff.exe check .`: **OK**.
- `.venv\Scripts\ruff.exe format --check .`: **OK**.
- `.venv\Scripts\mypy.exe`: **OK**.

La validación de código no cierra CSRF ni otros riesgos de despliegue listados
abajo; Fase 1.2 no se ha publicado a GitHub.

## Riesgos que mantienen bloqueada una publicación para uso comercial

1. Falta estrategia explícita de CSRF y despliegue TLS/firewall para tráfico con cookies de sesión en LAN.
2. Falta backup/restore verificado.
3. No hay prueba de carga en red/hardware comercial y no se declara un número de clientes soportado.
4. HTMX está simulado; la acción con `hx-*` no está operativa.

Fase 1.2 documenta la política de autenticación en [AUTHENTICATION_SECURITY.md](./AUTHENTICATION_SECURITY.md). Resolver los bloqueantes y repetir validación antes de promover binarios/servicio para una instalación comercial.
