# Decisiones del proyecto

Formato: ID | fecha | decisión | motivo | alternativa descartada
El agente NO vuelve a preguntar lo que está aquí. Las nuevas decisiones se agregan al final.

D-001 | 2026-11-23 | Gestor de entorno y paquetes: uv (uv.lock versionado; comandos `uv sync` y `uv run ...`). | Reproducible y rápido. | venv + pip.

D-002 | 2026-11-23 | Nombre del paquete: `tawar` (src/tawar). Variables de entorno TAWAR_*. Reemplaza a `barra` en ARCHITECTURE.md y en todo el código. | Coincide con el nombre del proyecto. | `barra`.

D-003 | 2026-11-23 | Python: usar la versión estable más reciente para la que existan ruedas (wheels) de TODAS las dependencias, instalada con `uv python install` y fijada en `.python-version` y en requires-python. Si alguna dependencia aún no la soporta, usar la versión inmediatamente anterior y registrar aquí el motivo. Que el sistema tenga instalada la 3.12.10 NO es razón para elegirla. | El dueño pidió la última versión; la estabilidad de dependencias manda sobre la novedad. | Quedarse en 3.12.

D-004 | 2026-11-23 | Git: inicializar el repositorio si no existe, rama main, un commit por etapa cerrada. | Trazabilidad y reversión. | Sin control de versiones.

D-005 | 2026-11-23 | HTMX: descargar una versión estable fija en static/vendor y registrar versión y SHA-256 en static/vendor/VERSIONS.md. Si no hay red, continuar con lo demás y anotar el pendiente en PROGRESS.md. | Cero CDN en producción. | CDN.

D-006 | 2026-11-23 | mypy en modo strict y ruff desde la primera etapa. | La deuda de tipos es más cara después. | Activarlos luego.

D-007 | 2026-11-23 | Desarrollo en Windows 10/11: las pruebas y el código no deben depender de rutas con barra invertida ni de funciones solo-Linux. Usar pathlib. | El servidor real será una laptop con Windows. | Código solo para Linux.

D-008 | 2026-11-23 | Cada etapa se cierra con commit y actualización de PROGRESS.md. La numeración de etapas es 1A, 1B, 1C, 1R, 2A... | Continuidad sin depender del historial del chat. | Historial de chat como memoria.
