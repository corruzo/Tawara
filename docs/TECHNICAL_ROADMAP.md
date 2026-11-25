# Hoja de ruta técnica posterior a la Fase 0

Este orden atiende primero la confiabilidad y seguridad de la base existente; no implementa funcionalidades comerciales en esta auditoría. Las etapas son propuestas y deben confirmarse contra el estado del producto antes de comenzar.

## Prioridades

| Prioridad | Trabajo | Resultado / puerta de aceptación |
|---|---|---|
| P0 — Bloqueante | Corregir H-01: intentos fallidos del login de personal para cualquier identificador; añadir prueba de límite global que cubra la rama de usuario inexistente. Revisar errores de mypy, manejo de excepciones HTML y formularios. | La limitación no depende de que el ID exista; no se filtran respuestas/secretos; mypy y pruebas pasan. No desplegar antes de resolver el hallazgo crítico. |
| P0 — Bloqueante | Definir modelo de confianza HTTP(S), firewall, CSRF, cabeceras, cookies y política de sesión para clientes LAN. | Pruebas de rutas de escritura rechazan origen/tokens inválidos; sesión protegida en el transporte elegido; instalación no expuesta a redes públicas por defecto. |
| P1 — Fase 1.1 completada | Eliminar conexión SQLite global; conexión contextual por request, migraciones en lifespan, UoW sin transacciones anidadas, registros de auditoría atómicos y respuesta controlada a locks. | Pruebas deterministas de aislamiento HTTP, escrituras, lecturas durante escritura, rollback, cierre, retry tras lock y consistencia de auditoría. |
| P1 pendiente | Prueba de carga en hardware LAN representativo, backup/restore y preparación operativa. | Medir p95/contención antes de afirmar capacidad; backup coherente y restauración en ubicación limpia. |
| P1 | Completar preparación operativa: configuración/ruta de datos estable en Windows y Linux, diagnóstico de IP/puerto, arranque/parada y health check con resultado HTTP apropiado. | Reinicio del servidor con datos intactos; health check distingue fallo de DB; acceso desde un cliente LAN documentado. |
| P1 | Diseñar backup/restore consistente con SQLite, retención y restauración de ensayo. | Backup desde DB activa, integridad verificada, restore en ubicación limpia y procedimiento sin sobrescribir última copia. |
| P2 | Sustituir placeholder por HTMX fijado localmente o retirar los atributos `hx-*` hasta tener archivo real; actualizar versión/hash/licencia. | Interacción verificada sin Internet y sin CDN; recursos servidos localmente. |
| P2 | Acordar contrato de eventos y añadir outbox más SSE solo con pantallas que lo requieran. | Pruebas de autorización, orden, reconexión, `Last-Event-ID`, cliente lento y reinicio; estado final se recupera consultando HTTP. |
| P3 | Implementar casos de uso comerciales uno por uno, con entidades/reglas, permisos, idempotencia y auditoría transaccional. | Cada operación tiene invariante, autorización y pruebas de concurrencia/recuperación antes de UI. |
| Futuro | Añadir plataforma de administración y licencias solo con protocolo firmado/offline aprobado. | Ver [LICENSING_ARCHITECTURE.md](./LICENSING_ARCHITECTURE.md); ninguna dependencia cloud de las operaciones locales. |

P0/P1 no se deben saltar para habilitar uso comercial con dinero real. P2 de HTMX es independiente de las operaciones financieras; SSE no es requisito para iniciar la primera pantalla comercial, pero sí para cumplir la visión de actualización en tiempo real antes de declarar dicha capacidad.

## Estado de validación observado en la auditoría

Entorno del repositorio: Windows, Python 3.12.10. Ejecuciones realizadas antes de cambios de documentación:

- `.venv\Scripts\python.exe -m pytest`: **36 passed**, una advertencia de deprecación de `starlette.testclient` con `httpx`.
- `.venv\Scripts\ruff.exe check .`: **OK**.
- `.venv\Scripts\ruff.exe format --check .`: **OK**, 54 archivos ya formateados.
- `.venv\Scripts\mypy.exe`: **Falla con cuatro errores existentes**:
  - `src/tawar/infrastructure/repositories/audit_log.py`: comentario `type: ignore` no usado.
  - `src/tawar/interfaces/web/deps.py`: falta anotación de retorno en `require_permission`.
  - `src/tawar/interfaces/web/routes/auth.py`: falta anotación para `user_repo`.
  - `src/tawar/interfaces/web/routes/admin_audit.py`: falta anotación para `user_repo`.

Esta auditoría no modificó código Python ni cambió pruebas. Los resultados son baseline, no una afirmación de que la suite tipada esté verde.

## Riesgos que mantienen bloqueada una publicación de software

1. H-01 crítico de intentos fallidos del login sigue en el código.
2. Falta estrategia explícita de CSRF y cifrado para tráfico con cookies de sesión en LAN.
3. Falta backup/restore verificado.
4. No hay prueba de carga en red/hardware comercial y no se declara un número de clientes soportado.
5. HTMX está simulado; la acción con `hx-*` no está operativa.

Los hallazgos de esta lista no son cambios realizados por esta fase. Resolverlos y repetir validación antes de promover o publicar binarios/servicio en una instalación comercial.
