# Progreso

## Estado actual
Mejora de UX del inventario implementada en main el 2026-12-02: navegación segmentada Productos/Categorías, consulta de productos por categoría en modal, menú contextual propio y formato legible de cantidades. La primera ejecución CI detectó una aserción de filtrado que no distinguía la tabla de productos del modal deliberadamente completo de categorías; se corrigió el alcance de esa prueba. Pendiente confirmar CI verde en el commit final.
Fase 1.1 (ciclo de vida y concurrencia SQLite): completada el 2026-11-24.
Fase 1.2 (autenticación/sesiones/rate limiting): implementada y validada; H-01 está corregido.
Fase 1.3 (CSRF, XSS, cabeceras y errores web): implementada y validada localmente en Python 3.12.10 con 72 pruebas, Ruff y mypy correctos.
Fase 1.4 (backup y recuperación SQLite): completada y validada localmente el 2026-11-25; 97 pruebas pasaron y 1 prueba POSIX quedó omitida en Windows, Ruff, formato y mypy correctos.
Auditoría independiente posterior: completada el 2026-11-25; se corrigieron snapshots con sidecars, limpieza de staging rollback y estructura estricta del directorio; 99 pruebas pasan y 2 quedan omitidas por plataforma, Ruff, formato, mypy y diff-check correctos.
Fase 1.5 (preparación operativa): launcher Windows añadido, HTMX 2.0.8 local y health degradado con HTTP 503; validación CI y LAN pendientes.
Etapa 3 (arquitectura de la primera función comercial): diseño del módulo Consumos y Cuentas de Clientes completado en `FEATURE_CUSTOMER_ACCOUNTS.md`; implementación aún no iniciada.
Siguen pendientes el despliegue TLS/firewall por instalación, carga LAN y backup externo programado (ver `TECHNICAL_ROADMAP.md` y `WEB_SECURITY.md`).

## Etapas
| ID | Nombre | Estado | Fecha | Pruebas |
|----|--------|--------|-------|---------|
| 1A | Cimientos: proyecto, base de datos, migraciones, web base | completada | 2026-11-23 | 17 pasadas |
| 1B | Acceso: primer uso, usuarios, login, roles | completada | 2026-11-23 | 27 pasadas |
| 1C | Auditoría encadenada | completada | 2026-11-23 | 35 pasadas |
| 1R | Revisión de seguridad de la Etapa 1 | completada | 2026-11-23 | informe generado |
| F0 | Auditoría y arquitectura local-first | completada | 2026-11-24 | 36 pasadas; Ruff OK; mypy con 4 errores existentes |
| 1.1 | Concurrencia, ciclo de vida DB e integridad | completada | 2026-11-24 | 45 pasadas; Ruff y mypy OK |
| 1.2 | Autenticación, sesiones, rate limiting y autorización | completada | 2026-11-24 | 62 pruebas pasadas; Ruff y mypy OK; H-01 corregido |
| 1.3 | CSRF, XSS, seguridad HTTP y errores | validada localmente | 2026-11-24 | 72 pruebas pasadas en Python 3.12.10; Ruff, formato y mypy OK |
| 1.4 | Backup, restauración e integridad SQLite | completada; validada localmente | 2026-11-25 | 97 pasadas, 1 omitida (permisos POSIX no aplicables en Windows), Ruff, formato, mypy y diff-check OK |
| 3 | Arquitectura primera función: consumos y cuentas de clientes | diseño completado; implementación pendiente | 2026-11-28 | Especificación de dominio, dinero, ledger, schema, permisos, UoW, idempotencia, UI y pruebas documentada; sin código de negocio |
| UI-INV | Experiencia de inventario: segmentos, categorías y cantidades | implementada; validación local pendiente | 2026-12-02 | Cambios en plantilla, servicio, ruta, CSS/JS y pruebas de integración; CI no disponible para los commits |

## Pendientes abiertos
- Verificar SHA-256 de HTMX 2.0.8 vendorizado; versión y licencia registradas. (D-005).
- Configurar TLS/firewall y `trusted_hosts` para cada instalación antes de transportar credenciales por redes no confiables.
- Ensayar periódicamente recuperación desde una copia ubicada fuera del equipo; el backup actual no cifra ni se programa automáticamente.
- Ejecutar prueba de carga LAN sobre hardware representativo; aún no se afirma un límite de usuarios.

## Cómo arrancar el sistema

Windows: `uv sync`, luego doble clic en `TAWAR_Iniciar.bat` (raíz del repo).
```bash
# 1. Ejecutar tests
.venv/Scripts/python -m pytest

# 2. Levantar el servidor
.venv/Scripts/python -m tawar
# (o con uv si está sincronizado: uv run python -m tawar)
```


### Corrección Windows timezone (2026-11-27)
- Se añade `tzdata` como dependencia explícita para que `zoneinfo.ZoneInfo` pueda resolver zonas IANA en Windows sin depender de la base de zonas del sistema.
- Se conserva `America/Caracas` como zona predeterminada válida; no cambiar a zona de EE.UU. ni a UTC.
- `uv sync` actualizará `uv.lock` al resolver la nueva dependencia. El lock se debe validar/actualizar en la instalación local y CI.
- Añadida prueba explícita de configuración de Caracas y mensaje de error más orientativo.
