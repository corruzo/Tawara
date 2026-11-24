# Progreso

## Estado actual
Etapa en curso: ninguna. Siguiente: 1R.

## Etapas
| ID | Nombre | Estado | Fecha | Pruebas |
|----|--------|--------|-------|---------|
| 1A | Cimientos: proyecto, base de datos, migraciones, web base | completada | 2026-11-23 | 17 pasadas |
| 1B | Acceso: primer uso, usuarios, login, roles | completada | 2026-11-23 | 27 pasadas |
| 1C | Auditoría encadenada | completada | 2026-11-23 | 35 pasadas |
| 1R | Revisión de seguridad de la Etapa 1 | pendiente | - | - |

## Pendientes abiertos
- Descargar archivo `htmx.min.js` y registrar SHA-256 en `VERSIONS.md` cuando haya conexión disponible (D-005).

## Cómo arrancar el sistema
```bash
# 1. Ejecutar tests
.venv/Scripts/python -m pytest

# 2. Levantar el servidor
.venv/Scripts/python -m tawar
# (o con uv si está sincronizado: uv run python -m tawar)
```
