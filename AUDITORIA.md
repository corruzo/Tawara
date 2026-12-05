# Auditoría técnica de Tawara

**Fecha:** 2026-12-04  
**Repositorio:** `corruzo/Tawara`  
**Rama:** `auditoria/tawara-2026-12-04`  
**Base auditada:** `main` en `97fbb2ae6f1a9b2ffa862144b062dd17ccebfb5e`  
**Alcance:** inspección estática, lectura de CI, correcciones acotadas y pruebas añadidas. No se modificó `main`.

## 1. Resumen ejecutivo

1. Tawara mantiene una arquitectura local-first con Python 3.12, FastAPI, SQLite, Jinja2/HTMX y `uv`; no se cambió el stack ni se añadieron dependencias de runtime.
2. La autenticación ya implementa hash scrypt, sesiones opacas con expiración absoluta e inactividad, limitación de intentos y autorización por permisos en el servidor.
3. El inventario ya incluía categorías, archivo lógico, movimientos, mínimos, filtros y CSV; se reforzaron límites, feedback de errores y protección contra reintentos duplicados.
4. La línea base tenía 138 pruebas aprobadas, pero CI fallaba por formato Ruff y la prueba de navegador fallaba por un selector incorrecto al cerrar el modal de cuenta.
5. Los cambios están aislados en esta rama; la ejecución final de CI y las verificaciones en un PC/red real deben confirmarse antes de integrar.

## 2. Stack detectado

| Área | Tecnología |
|---|---|
| Lenguaje | Python 3.12+ |
| Backend | FastAPI + Uvicorn |
| Persistencia | SQLite, WAL, claves foráneas y migraciones SQL |
| Interfaz | Jinja2 server-rendered, HTMX local y JavaScript/CSS nativos |
| Gestor | `uv`, `pyproject.toml`, `uv.lock` |
| Pruebas | pytest, httpx y Playwright/Chromium |
| Calidad | Ruff (lint/formato) y mypy estricto |
| Build | Hatchling; `uv sync` instala/construye el proyecto y `uv build` genera el artefacto |

No se encontró un frontend SPA ni una base de datos remota. HTMX se sirve desde `static/vendor`, sin CDN. El repositorio ya contiene `DESIGN.md` y `docs/FRONTEND_DESIGN_SYSTEM.md`; se conservaron como fuente de diseño para no duplicar tokens en otro archivo.

## 3. Línea base previa a cambios

**Commit de `main`:** `97fbb2ae6f1a9b2ffa862144b062dd17ccebfb5e` (2026-12-03).

| Comprobación | Resultado base | Detalle |
|---|---|---|
| Instalación | Aprobada | `uv sync` terminó correctamente en Ubuntu y Windows |
| pytest | Aprobada | 138 passed, 1 warning |
| Ruff lint | Aprobada | `ruff check .` sin hallazgos |
| Ruff format | Fallida | `tests/integration/test_auth.py:125` necesitaba comillas dobles |
| mypy | No ejecutada | CI la omitió al fallar el paso de formato |
| Browser UI | Fallida | `test_setup_catalog_personnel_audit_and_mobile` esperaba un botón «Listo» inexistente en el modal de cuenta |

Runs de referencia: [CI](https://github.com/corruzo/Tawara/actions/runs/47057732468) · [Browser UI](https://github.com/corruzo/Tawara/actions/runs/47057732842).

La suite funcional de backend ya pasaba en la línea base; esos 138 resultados no se atribuyen a cambios de esta auditoría.

## 4. Hallazgos

| ID | Severidad | Archivo / línea | Descripción y causa | Estado |
|---|---|---|---|---|
| AUTH-002 | Media | `src/tawar/interfaces/web/routes/admin_users.py:62-110` | Las rutas de actualización recibían el rol como `str`, una conversión manual podía lanzar `ValueError` para roles desconocidos y la ruta de cambio de rol pasaba el `str` al servicio, que esperaba `Role` (fallo observado en Chromium: `AttributeError: 'str' object has no attribute 'value'`). Ahora FastAPI valida `Role` en las tres rutas y rechaza valores desconocidos con 422. | Corregido |
| AUTH-001 | Alta | `src/tawar/interfaces/web/routes/inventory.py:56-58` | La exportación CSV estaba protegida solo por `VIEW_INVENTORY`, aunque la interfaz reserva la exportación a gestores; un cajero podía invocar el endpoint directamente. | Corregido |
| QUA-001 | Media | `tests/integration/test_auth.py:125` | Aserción fuera del formato Ruff configurado; bloqueaba mypy y la finalización de CI. | Corregido |
| QUA-002 | Media | `browser-tests/test_ui_playwright.py:177` | El test intentaba cerrar «Mi cuenta» con el botón «Listo», que pertenece al modal de categorías y no existe en el modal de cuenta. | Corregido |
| INV-001 | Alta | `src/tawar/application/services/inventory.py:587-661` | Cada ejecución generaba una clave UUID nueva; un reenvío HTTP por conexión inestable podía aplicar dos veces el mismo movimiento pese a existir una columna única `idempotency_key`. | Corregido |
| INV-002 | Media | `src/tawar/application/services/inventory.py:19-39, 587-606` | El ajuste de existencia no aplicaba el límite máximo usado por entradas/salidas; cantidades extremas podían provocar errores aritméticos o de SQLite. | Corregido |
| INV-003 | Media | `src/tawar/interfaces/web/routes/inventory.py:299-338` | Archivar/reactivar y registrar movimientos no convertían errores de dominio en feedback del catálogo. | Corregido |
| INV-004 | Baja | `src/tawar/interfaces/web/routes/inventory.py:82-83` | La exportación CSV convertía cantidades enteras a `float`; ahora usa `Decimal`. | Corregido |
| OPS-001 | Media | `src/tawar/config.py:17-22`, `src/tawar/main.py:27-36` | El modo predeterminado es HTTP en LAN y no cifra tráfico. Es aceptable solo en una red privada y controlada. | Requiere decisión |
| OPS-002 | Media | `README.md:95-99`, `docs/BACKUP_AND_RECOVERY.md:11-12,47 | Los respaldos locales no están cifrados ni sustituyen una copia externa. Falta definir política y custodia. | Requiere decisión |
| DATA-001 | Media | Alcance funcional actual | No se encontró flujo de ventas/caja ni cálculos de importes USD/Bs. No es seguro inventar reglas de tasa, redondeo o persistencia monetaria sin el módulo y sus reglas. | Pendiente |
| SEC-001 | Media | `uv.lock`, `.github/workflows/ci.yml` | Las dependencias están bloqueadas y CI instala desde lockfile, pero no se pudo ejecutar una auditoría de advisories ni consultar alertas de seguridad de GitHub desde esta sesión. | Pendiente |
| OPS-003 | Media | Entorno de despliegue | No fue posible probar launcher, Windows, recuperación real SQLite, múltiples dispositivos ni cortes de red en el equipo/establecimiento. | Pendiente |

### Observaciones positivas verificadas

- Contraseñas/PIN se almacenan con scrypt y sal aleatoria; tokens de sesión aleatorios y persistencia de su SHA-256, no del token crudo.
- Sesiones con límite absoluto de 12 horas y timeout por rol; límites de intentos por cuenta, dispositivo e IP.
- Permisos verificados en dependencias del servidor y nuevamente en servicios. Las rutas administrativas e inventario no dependen solo de ocultar controles HTML.
- Métodos mutables protegidos por CSRF global y tokens ligados a sesión/semilla preautenticación.
- CSP, `X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy` y `Permissions-Policy` aplicados centralmente.
- Consultas SQL observadas parametrizadas; los filtros dinámicos de inventario se construyen con fragmentos internos constantes.
- El inventario usa cantidades enteras en milésimas y `Decimal`; movimientos e importación dentro de transacciones SQLite.
- Categorías/productos se archivan lógicamente, preservando asociaciones, stock e historial.
- CSV de exportación neutraliza fórmulas; importación con vista previa, límite de tamaño/filas y rechazo de códigos duplicados.
- `.gitignore` excluye `.env`, `.env.*`, `config.toml`, bases de datos y artefactos locales. No aparece un `.env` en el árbol actual. Esto no equivale a un escaneo completo del historial Git.

## 5. Cambios realizados por fase

### Preparación
- Creada rama `auditoria/tawara-2026-12-04` desde `main`.
- Identificados scripts/workflows; no se instalaron paquetes ni se alteró `uv.lock`.

### Fase 1 — Inicio de sesión, sesiones y roles
- Revisados login unificado y endpoints de compatibilidad, logout, desbloqueo, repositorio de sesiones y permisos.
- Verificado que rutas de personal, auditoría e inventario declaran permisos de servidor y que los servicios vuelven a validarlos.
- Corregido el permiso de exportación CSV: ahora exige `MANAGE_INVENTORY`, igual que la interfaz, y se añadió prueba de denegación para Cajero.
- La entrada de roles en creación/edición ahora se valida como enum en FastAPI; los valores desconocidos devuelven 422 en lugar de provocar un error interno.
- No se cambió autenticación porque las defensas existentes y su cobertura eran coherentes con la arquitectura actual.

### Fase 2 — Seguridad transversal
- Revisados CSRF, cabeceras/CSP, cookies, saneamiento, consultas parametrizadas, manejo central de errores y archivos ignorados.
- No se añadieron dependencias ni servicios externos.
- Auditoría de advisories queda pendiente de herramienta/permiso disponible.

### Fase 3 — Backend y datos
- Revisados conexión SQLite por solicitud, WAL, foreign keys, busy timeout, UoW, migraciones con checksum y manejo de errores SQLite.
- Sin cambios de esquema ni migración: la columna única `inventory_movement.idempotency_key` existente permitió corregir reintentos sin tocar datos.
- Exportación de cantidades ahora usa `Decimal`, no `float`.

### Fase 4 — Inventario
- Ajustes de existencia reutilizan el mismo conversor y límite que las demás cantidades.
- Movimientos aceptan clave idempotente estable del formulario. Repetir el mismo POST para producto/usuario no vuelve a aplicar el movimiento.
- Errores de validación/conflicto/no encontrado en archivado y movimientos vuelven al catálogo con mensaje.
- Añadidas pruebas para límites, producto inexistente, conservación de stock ante rechazo y reintentos duplicados.
- Se conservaron CSV, filtros, categorías, historial, alertas de mínimos y archivo lógico existentes.

### Fase 5 — Interfaz, rendimiento y offline
- Corregido selector de test de navegador para cerrar el modal de cuenta con su control real.
- Se conserva HTML server-rendered, CSS/JS local y HTMX local, adecuados para conectividad limitada.
- Se conserva el design system existente; no se duplican tokens.
- No se realizó rediseño visual general sin poder ejecutar/inspeccionar Chromium en esta sesión; la prueba de navegador sigue siendo obligatoria.

### Fase 6 — Calidad y mantenibilidad
- Corregido formato Ruff que bloqueaba CI.
- Actualizado README con ejemplo de configuración, variables de entorno, advertencia HTTP LAN y comandos de validación.
- Añadido `uv build` al workflow CI para comprobar explícitamente el artefacto distribuible.
- Añadidas pruebas de regresión de inventario.

## 6. Pendientes y decisiones necesarias

1. **Transporte:** confirmar que producción permanecerá exclusivamente en LAN privada. Si habrá acceso remoto o redes no confiables, desplegar proxy TLS y configurar `transport_mode = "https_proxy"` y `trusted_hosts`.
2. **Backups:** definir cifrado, retención y copia externa. La clave de cifrado, si se decide, debe tener custodia independiente del PC del comercio.
3. **USD/Bs:** cuando exista ventas/caja, definir fuente/fecha de tasa, política de redondeo, moneda base, almacenamiento decimal y comportamiento offline antes de tocar importes.
4. **Dependencias:** ejecutar auditoría gratuita de advisories (Dependabot alerts habilitado en GitHub o `pip-audit`/equivalente en desarrollo) y registrar resultado.
5. **Aceptación física:** ejecutar runbook en Windows y LAN real, incluyendo caída temporal de conexión y restauración de backup.

No se detectó operación que exigiera borrar o transformar datos existentes. Esta rama no contiene migraciones.

## 7. Resultado de calidad posterior a los cambios

Validación completada en GitHub Actions sobre el commit de código `4d693facf49cf62db17fd33fa494b7867562b4dd`: Ubuntu **141 passed, 1 warning**; Windows **139 passed, 2 skipped, 1 warning** (los dos skips corresponden a pruebas condicionadas por plataforma). `ruff check .`, `ruff format --check .`, `mypy` y `uv build` aprobaron en ambos sistemas. Chromium Browser UI también aprobó. `uv build` generó correctamente `tawar-0.1.0.tar.gz` y `tawar-0.1.0-py3-none-any.whl`. La única advertencia de pytest es la deprecación ya presente en la línea base por usar `httpx` con `starlette.testclient`; no se añadió una dependencia para ocultarla.

```powershell
uv sync
uv run pytest
uv run ruff check .
uv run ruff format --check .
uv run mypy
uv build
uv run pytest -q browser-tests/test_ui_playwright.py
```

## 8. Prueba manual de aceptación

### Login y roles
1. Arrancar con `uv run python -m tawar` o `TAWAR_Iniciar.bat`.
2. En primera instalación, crear la cuenta propietaria desde `/setup`.
3. Desde Personal, crear Cajero y Supervisor con claves/PIN de prueba.
4. Confirmar que propietario entra a Personal y Auditoría.
5. Confirmar que Supervisor administra inventario, pero no Personal/Auditoría.
6. Confirmar que Cajero consulta inventario, pero un POST directo a crear/editar/archivar devuelve acceso denegado y no modifica la base.
7. Verificar logout, expiración por inactividad y desbloqueo.

### Flujo completo de inventario
1. Entrar como propietario/supervisor y abrir Catálogo.
2. Crear categoría y producto con SKU, unidad, stock inicial y mínimo.
3. Registrar entrada, salida y ajuste; comprobar que no se permite stock negativo ni cantidades fuera de rango.
4. Repetir el mismo envío con la misma clave de idempotencia y comprobar que el stock solo cambia una vez.
5. Buscar por nombre/código y filtrar por categoría/stock bajo.
6. Revisar detalle e historial con usuario/fecha.
7. Exportar CSV; importar plantilla con vista previa; comprobar que códigos duplicados bloquean la importación.
8. Archivar/reactivar categoría y producto; comprobar que historial y existencias se conservan.
