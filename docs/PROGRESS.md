# Progreso

## Estado actual
Fase 0 (auditoría local-first): documentación completada el 2026-11-24. No se modificó lógica de aplicación.
Siguiente: resolver hallazgos críticos de seguridad y ciclo de vida de SQLite antes de iniciar operaciones comerciales (ver `TECHNICAL_ROADMAP.md`).

## Etapas
| ID | Nombre | Estado | Fecha | Pruebas |
|----|--------|--------|-------|---------|
| 1A | Cimientos: proyecto, base de datos, migraciones, web base | completada | 2026-11-23 | 17 pasadas |
| 1B | Acceso: primer uso, usuarios, login, roles | completada | 2026-11-23 | 27 pasadas |
| 1C | Auditoría encadenada | completada | 2026-11-23 | 35 pasadas |
| 1R | Revisión de seguridad de la Etapa 1 | completada | 2026-11-23 | informe generado |
| F0 | Auditoría y arquitectura local-first | completada | 2026-11-24 | 36 pasadas; Ruff OK; mypy con 4 errores existentes |

## Pendientes abiertos
- Sustituir el placeholder de `htmx.min.js` por una distribución real fijada y registrar SHA-256/licencia (D-005); hoy no hay HTMX funcional.
- Corregir el hallazgo crítico H-01 de `reviews/1R.md` antes de desplegar.
- Resolver ciclo de vida/concurrencia de la conexión SQLite, CSRF/transporte seguro y diseñar backup/restore (roadmap F0).

## Cómo arrancar el sistema
```bash
# 1. Ejecutar tests
.venv/Scripts/python -m pytest

# 2. Levantar el servidor
.venv/Scripts/python -m tawar
# (o con uv si está sincronizado: uv run python -m tawar)
```
