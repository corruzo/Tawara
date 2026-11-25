# Progreso

## Estado actual
Fase 1.1 (ciclo de vida y concurrencia SQLite): completada el 2026-11-24.
Fase 1.2 (autenticación/sesiones/rate limiting): validación técnica aprobada localmente; H-01 está corregido. El push está bloqueado hasta cerrar el riesgo CSRF descrito en la hoja de ruta.
CSRF, despliegue TLS y backup/restore siguen pendientes antes de uso comercial (ver `TECHNICAL_ROADMAP.md` y `AUTHENTICATION_SECURITY.md`).

## Etapas
| ID | Nombre | Estado | Fecha | Pruebas |
|----|--------|--------|-------|---------|
| 1A | Cimientos: proyecto, base de datos, migraciones, web base | completada | 2026-11-23 | 17 pasadas |
| 1B | Acceso: primer uso, usuarios, login, roles | completada | 2026-11-23 | 27 pasadas |
| 1C | Auditoría encadenada | completada | 2026-11-23 | 35 pasadas |
| 1R | Revisión de seguridad de la Etapa 1 | completada | 2026-11-23 | informe generado |
| F0 | Auditoría y arquitectura local-first | completada | 2026-11-24 | 36 pasadas; Ruff OK; mypy con 4 errores existentes |
| 1.1 | Concurrencia, ciclo de vida DB e integridad | completada | 2026-11-24 | 45 pasadas; Ruff y mypy OK |
| 1.2 | Autenticación, sesiones, rate limiting y autorización | validada localmente; publicación pendiente | 2026-11-24 | 62 pruebas pasadas; Ruff y mypy OK; CSRF pendiente |

## Pendientes abiertos
- Sustituir el placeholder de `htmx.min.js` por una distribución real fijada y registrar SHA-256/licencia (D-005); hoy no hay HTMX funcional.
- Corregir el hallazgo crítico H-01 de `reviews/1R.md` antes de desplegar.
- Definir CSRF/transporte seguro y diseñar/probar backup/restore.
- Ejecutar prueba de carga LAN sobre hardware representativo; aún no se afirma un límite de usuarios.

## Cómo arrancar el sistema
```bash
# 1. Ejecutar tests
.venv/Scripts/python -m pytest

# 2. Levantar el servidor
.venv/Scripts/python -m tawar
# (o con uv si está sincronizado: uv run python -m tawar)
```
