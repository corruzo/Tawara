# Arquitectura objetivo de Tawara

**Fase:** 0 — auditoría y definición local-first
**Evaluación del código:** 2026-11-24; rama de auditoría basada en `3adb468`
**Alcance:** documentación de arquitectura; no añade funcionalidades de negocio.

## Convenciones de estado

- **Implementado:** verificado en el código de esta revisión.
- **Parcial:** existe una parte funcional, pero no satisface el objetivo completo.
- **Propuesto:** dirección de arquitectura; aún no implementada ni validada en producción.
- **Riesgo pendiente:** condición que impide considerar el sistema listo para producción comercial.

## Estado real observado

Tawara es hoy un monolito modular Python/FastAPI. El proceso de aplicación y la base SQLite residen en la computadora que sirve las páginas. Los dispositivos usan un navegador y no se conectan directamente al archivo de base de datos.

| Componente | Estado | Evidencia y límite |
|---|---|---|
| FastAPI y páginas Jinja2 | Implementado | `src/tawar/interfaces/web/`; rutas para configuración inicial, autenticación, cuenta, usuarios, auditoría y salud. |
| Separación por capas | Parcial | Hay `domain`, `application`, `infrastructure` e `interfaces`, puertos y servicios. Algunas rutas manejan detalles de presentación y el CLI contiene SQL directo; el ensamblado y persistencia siguen acoplados a SQLite. |
| Base de datos local | Implementado | `sqlite3`, archivo predeterminado `data/tawar.db`, WAL, `synchronous=FULL`, claves foráneas y timeout de espera; una conexión cerrada por request. |
| Migraciones | Implementado | Tres migraciones SQL numeradas, transaccionales y con checksum de migraciones aplicadas. |
| Acceso de usuarios | Parcial | Hay creación inicial del dueño, login con contraseña/PIN, sesiones almacenadas como hash, permisos, bitácora y defensa CSRF explícita. El modo HTTPS-proxy y las cookies se configuran; Tawara no instala TLS. |
| Auditoría | Parcial | Cadena SHA-256, triggers que rechazan UPDATE/DELETE y CLI para verificar/exportar ancla. Sin un ancla guardada fuera del equipo, una reescritura completa o truncamiento final no se detecta. |
| HTMX | No implementado funcionalmente | El archivo `static/vendor/htmx.min.js` es un placeholder de 152 bytes que solo registra un mensaje en consola. `admin_audit.html` incluye atributos `hx-*`, pero no hay una biblioteca HTMX que los procese. |
| Actualizaciones en vivo | No implementado | No hay endpoint SSE, `EventSource`, WebSocket ni mecanismo de reconexión/sincronización. |
| Operaciones comerciales | No implementadas | El panel muestra tarjetas «Próximamente». No existen catálogo, cuentas comerciales, turnos, caja, recargas ni despachos. |
| Licencia | Parcial / no funcional | El migrador crea un UUID `install_id` en `app_meta`; no hay entidad de comercio/licencia, verificación firmada, protocolo remoto ni políticas de bloqueo. |
| Copia y restauración | No implementadas | No se encontró una tarea de backup/restore. La carpeta `data/` está excluida de Git. |

### Diagrama del sistema actual

```mermaid
flowchart LR
    Browser["Navegador de tablet / PC"] -->|"HTTP en LAN"| Uvicorn["Un proceso Uvicorn"]
    Uvicorn --> FastAPI["FastAPI + rutas"]
    FastAPI --> Services["Servicios de aplicación"]
    Services --> Repos["Repositorios SQLite"]
    Repos --> DB[("Archivo SQLite local + WAL")]
    FastAPI --> Templates["Jinja2 + estáticos locales"]
    Templates --> Browser
```

La configuración predeterminada enlaza Uvicorn a `0.0.0.0:8000`; esto permite conexiones LAN, pero el código no descubre ni anuncia la IP. El README recomienda permitir Python en el firewall, pero el operador debe identificar la IP y abrir esa dirección desde cada dispositivo.

## Arquitectura objetivo

Conservar un solo producto y un proceso local por comercio. La plataforma futura de Tawara es un servicio opcional de administración, no un intermediario de operaciones comerciales ni un requisito de arranque.

```mermaid
flowchart LR
    subgraph Local["Comercio — puede operar sin Internet"]
        Clients["Navegadores en LAN"]
        Server["Aplicación modular FastAPI"]
        Domain["Dominio y casos de uso"]
        Store[("SQLite local: datos + auditoría + outbox")]
        Backup["Backups locales verificados"]
        Clients <-->|"HTTP(S) + SSE; comandos HTTP"| Server
        Server --> Domain
        Domain -->|"una transacción"| Store
        Store --> Backup
        Store -->|"eventos confirmados"| Server
    end
    Server -.->|"HTTPS saliente; consultas de licencia"| Control["Plataforma opcional Tawara"]
```

### Decisiones arquitectónicas propuestas

1. **Monolito modular local.** No introducir microservicios, colas externas ni una base remota para operaciones de venta. Mantener el dominio independiente de FastAPI y SQLite; las interfaces dependen de casos de uso, no al revés.
2. **SQLite como almacenamiento inicial.** Es coherente con una instalación independiente, un servidor y una base en disco local sin dependencia de Internet. Conservar SQLite mientras las pruebas de carga en hardware objetivo cumplan la concurrencia y latencia acordadas.
3. **La base vive solo en el servidor.** Los navegadores envían comandos y leen datos por HTTP(S); no se comparte el archivo SQLite por SMB, NAS, carpeta sincronizada o acceso de red. WAL requiere acceso local fiable y no es una base multi-host.
4. **PostgreSQL es una opción de evolución, no una migración inmediata.** Considerarlo si mediciones muestran escrituras en cola incompatibles con el SLA, se requieren varios procesos/hosts coordinados o se necesita operación de base de datos más allá de un equipo local. Antes de cambiar, medir en el equipo más débil y probar restauración, concurrencia, migraciones y semántica transaccional. No asumir que cambiar el driver es suficiente: actualmente los repositorios y el UoW son SQLite específicos.
5. **Transacciones como frontera de consistencia.** Cada operación comercial futura debe validar reglas y persistir movimiento, idempotency key, auditoría y evento/outbox dentro de la misma transacción. Reintentar una solicitud no debe duplicar un cargo o despacho.
6. **Actualización en vivo mediante SSE propuesto.** Es un canal servidor-a-cliente suficiente para invalidaciones y cambios de vista; los comandos continúan por HTTP. Un outbox persistente permite ordenar eventos y reconectar desde `Last-Event-ID`; el cliente vuelve a consultar el estado autoritativo si perdió eventos. No publicar secretos ni datos comerciales completos en mensajes de broadcast.
7. **La licencia permanece en un módulo separado.** El adaptador de licencias consume o produce un estado local firmado; no debe estar en el camino de inicio de sesión ni de cada operación comercial. Ver [LICENSING_ARCHITECTURE.md](./LICENSING_ARCHITECTURE.md).

## SQLite y PostgreSQL frente a los requisitos

| Requisito | SQLite local | PostgreSQL |
|---|---|---|
| Operar sin Internet en una computadora | Adecuado; sin servicio DB aparte | Adecuado si se instala y administra localmente, pero añade servicio y mantenimiento |
| Varios navegadores por LAN | Adecuado con conexiones del lado servidor y escrituras transaccionales serializadas | Mejor margen para muchas escrituras concurrentes |
| Persistencia/recuperación | WAL, FULL y transacciones ya configurados; hace falta respaldo/restore probado | WAL de servidor y herramientas maduras; también requiere política de backups |
| Multi-host/DB compartida | No usar el archivo por red | Diseñado para clientes concurrentes |
| Complejidad por instalación | Baja | Mayor: instalación, servicio, actualizaciones, credenciales y recuperación |

**Conclusión:** mantener SQLite en el servidor local para la primera evolución; no hay mediciones de carga reales que justifiquen PostgreSQL hoy. Esto no equivale a certificar SQLite bajo concurrencia comercial: la conexión compartida actual debe corregirse y probarse antes de carga LAN. Definir un SLA medible antes de decidir el cambio de motor.

## Riesgos y puertas antes de producción

- **Resuelto en Fase 1.1 — conexión compartida:** cada request no estático obtiene una conexión exclusiva mediante `connection_scope`, y el contexto la cierra incluso ante excepción. `check_same_thread=False` se conserva únicamente para permitir el cambio secuencial entre el middleware ASGI y el worker de una ruta síncrona; no se usa como aislamiento. Pruebas paralelas confirman conexiones distintas y cerradas al responder.
- **Resuelto en Fase 1.2 — control de intentos:** los límites se aplican por identidad, dispositivo e IP dentro de transacciones; pruebas de concurrencia cubren IDs inexistentes y variaciones de identificador. Los umbrales aún requieren calibración operativa.
- **Alta — transporte HTTP sin cifrar:** `lan_http` deja credenciales y cookies expuestas a observación en la LAN. `https_proxy` configura cookies Secure/HSTS y espera TLS externo, pero no instala TLS ni firewall.
- **Resuelto en Fase 1.3 — CSRF explícito:** métodos inseguros requieren token ligado a sesión o a semilla preautenticación; Origin/Referer se comprueban cuando existen y Host tiene política explícita. Requiere mantener `trusted_hosts` configurado para nombres locales.
- **Resuelto en Fase 1.1 — ciclo de vida DB:** migraciones usan una conexión de startup cerrada antes de servir requests; cada request tiene su propia conexión. La ruta de desbloqueo agrupa actualización de sesión y auditoría en una transacción.
- **Alta — capacidad no medida:** las pruebas de integración concurrente verifican aislamiento y consistencia, no son pruebas de carga ni determinan una cantidad soportada de dispositivos o un SLA.
- **Media — transacciones de sesión:** `last_seen` y revocación individual son sentencias atómicas, pero aún no hay pruebas de carga de sesiones ni un proceso de streaming. Cualquier futuro stream debe tener ciclo de conexión explícito y no retener una transacción abierta.
- **Resuelto en Fase 1.3 — XSS y cabeceras:** se mantiene el escape automático de Jinja2, se escapa el HTML HTMX de auditoría, se retiró JavaScript/estilo inline y se aplica CSP central. Falta prueba de navegador con HTMX real, pues su archivo local sigue siendo placeholder.
- **Media — IP variable y firewall:** no existe descubrimiento LAN, servicio de inicio, reserva DHCP guiada ni procedimiento UI para reconectar tras cambio de IP/reinicio.
- **Media — falta de backup/restore:** WAL permite recuperación de journal tras caída del proceso, pero no protege de borrado de disco, corrupción física o ransomware. Debe existir backup consistente y restauración verificada.
- **Media — señal de salud:** `/health` devuelve el estado degradado en el cuerpo JSON, pero responde con HTTP 200 incluso cuando no puede consultar la base. Los supervisores no deben basarse solo en el código HTTP hasta corregirlo.
- **Media — ancla de auditoría manual:** la cadena y triggers no protegen contra quien pueda editar/reemplazar la base local. El ancla externa solo sirve si se conserva fuera del equipo y se verifica.
- **Baja — puerta estática:** HTMX aún no está instalado; el único atributo `hx-*` observado no puede funcionar. El código de compatibilidad CSRF no equivale a instalar la biblioteca.
- **Calidad — tipos:** la ejecución actual de mypy falla en cuatro errores preexistentes; véase [TECHNICAL_ROADMAP.md](./TECHNICAL_ROADMAP.md).

## Seguridad de red objetivo

- Escuchar solo en interfaces privadas elegidas por el instalador; no exponer el panel a Internet ni configurar port-forwarding.
- Documentar reserva DHCP o IP fija y reglas de firewall restringidas a red privada.
- Para confidencialidad e integridad en tránsito, proporcionar HTTPS local con certificado confiable por los dispositivos o un modelo de confianza administrado. No tratar una LAN como red segura por defecto.
- Cookies `HttpOnly`, `SameSite` y `Secure` en `https_proxy`; defensa CSRF y cabeceras centrales están implementadas. Configurar TLS externo, firewall y hosts exactos para cada instalación.
- Mantener logs sin secretos y auditar cambios importantes, con protección local y exportación de anclas fuera del servidor.
