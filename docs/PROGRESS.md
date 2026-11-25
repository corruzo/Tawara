# Progreso

## Estado actual
Fase 1.1 (ciclo de vida y concurrencia SQLite): completada el 2026-11-24.
Fase 1.2 (autenticación/sesiones/rate limiting): implementada y validada; H-01 está corregido.
Fase 1.3 (CSRF, XSS, cabeceras y errores web): implementada y validada localmente en Python 3.12.10 con 72 pruebas, Ruff y mypy correctos.
Fase 1.4 (backup y recuperación SQLite): completada y validada localmente el 2026-11-25; 97 pruebas pasaron y 1 prueba POSIX quedó omitida en Windows, Ruff, formato y mypy correctos.
Auditoría independiente posterior: completada el 2026-11-25; se corrigieron snapshots con sidecars, limpieza de staging rollback y estructura estricta del directorio; 99 pruebas pasan y 2 quedan omitidas por plataforma, Ruff, formato, mypy y diff-check correctos.
Siguen pendientes el despliegue TLS/firewall por instalación, carga LAN y HTMX funcional (ver `TECHNICAL_ROADMAP.md` y `WEB_SECURITY.md`).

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

## Pendientes abiertos
- Sustituir el placeholder de `htmx.min.js` por una distribución real fijada y registrar SHA-256/licencia (D-005); hoy no hay HTMX funcional.
- Configurar TLS/firewall y `trusted_hosts` para cada instalación antes de transportar credenciales por redes no confiables.
- Ensayar periódicamente recuperación desde una copia ubicada fuera del equipo; el backup actual no cifra ni se programa automáticamente.
- Ejecutar prueba de carga LAN sobre hardware representativo; aún no se afirma un límite de usuarios.

## Cómo arrancar el sistema
```bash
# 1. Ejecutar tests
.venv/Scripts/python -m pytest

# 2. Levantar el servidor
.venv/Scripts/python -m tawar
# (o con uv si está sincronizado: uv run python -m tawar)
```
