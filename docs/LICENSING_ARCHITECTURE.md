# Arquitectura futura de licenciamiento

## Estado actual

- **Implementado:** `install_id` UUID creado en `app_meta` por el migrador y `venue_name` almacenado localmente.
- **No implementado:** identidad vinculada a un cliente en una plataforma, plan, estado/vencimiento de licencia, comunicación, comprobantes firmados, comandos remotos y aplicación de bloqueo/desbloqueo.
- **No asumir:** `install_id` no demuestra propiedad ni licencia, y la presencia de documentación no crea un servicio remoto.
- **Restricción:** la aplicación debe poder iniciar y operar localmente sin Internet. Ninguna consulta remota puede ser requisito de arranque ni de una transacción comercial normal.

## Componentes propuestos

Mantener una capacidad local de licenciamiento aislada de las rutas y reglas comerciales; añadir el servicio central solo cuando exista producto que administrar.

```mermaid
flowchart LR
    subgraph Site["Instalación Tawara"]
        Identity["Identidad local"]
        Verifier["Verificador de firmas + política offline"]
        State[("SQLite: lease, cursor y órdenes aplicadas")]
        Ops["Aplicación comercial local"]
        Identity --> Verifier
        State --> Verifier
        Verifier -->|"estado local"| Ops
    end
    subgraph Owner["Control central opcional"]
        Registry["Cliente, plan y vencimiento"]
        Sign["Servicio de firma / claves privadas"]
        Registry --> Sign
    end
    Site -.->|"HTTPS saliente cuando haya Internet"| Owner
    Owner -.->|"lease u órdenes firmadas"| Site
```

El servidor central nunca obtiene acceso directo a SQLite ni ejecuta SQL remoto. Tawara inicia comunicación saliente autenticada en intervalos configurables. No abrir un puerto de administración entrante en la LAN o Internet.

## Identidad y datos

### Identificador de instalación

Reutilizar el UUID `install_id` existente como identificador estable de la instancia; no derivarlo de MAC, IP, nombre de equipo o información mutable. La reinstalación/restauración debe documentar si conserva identidad: restaurar un backup completo la conserva; clonar una instalación debe requerir una acción explícita de re-registro para no duplicar identidad.

El identificador no es secreto y no sustituye autenticación. La plataforma asigna un `merchant_id` cuando el propietario registra la instalación. Guardar identificadores y estado remoto en tablas/versiones migradas, manteniendo el nombre comercial local disponible durante desconexiones.

### Esquema lógico futuro

Un estado local validable debe representar, como mínimo:

- `install_id`, `merchant_id` y clave/version de identidad.
- Identificador de licencia, `plan_id`, características concedidas y estado.
- Fecha de emisión, inicio, vencimiento y `offline_valid_until`, con zona UTC.
- `last_successful_check_at`, número de secuencia de lease y clave firmante (`key_id`).
- Firma y representación canónica exacta del documento firmado.
- Para órdenes: id único, instalación destino, acción, secuencia monotónica, emisión, vencimiento, motivo no sensible, `key_id`, firma, resultado y fecha de aplicación.

Usar migraciones SQLite append-only para registrar cambios aplicados y conservar traza auditable; no almacenar claves privadas de firma central en el equipo del comercio. La clave pública de verificación puede distribuirse con la aplicación, con una ruta explícita y firmada para rotarla.

## Formato y verificación

El servicio central emite un documento canónico firmado (lease) y órdenes firmadas. Una firma asimétrica como Ed25519 es una opción apropiada para que el cliente solo verifique. La biblioteca criptográfica y su soporte de plataformas deben elegirse y añadirse en una fase de implementación separada; no existe actualmente una dependencia criptográfica de firma en `pyproject.toml`.

El verificador local debe comprobar, en este orden:

1. formato, versión de protocolo y firma con clave pública confiable/`key_id`;
2. coincidencia exacta del `install_id` y, si ya está asociado, `merchant_id`;
3. vigencia y secuencia mayor a la última aplicada, con idempotencia por ID de mensaje;
4. validez de plan/características y política offline;
5. aplicar lease u orden en una transacción local y registrar el resultado en auditoría.

Rechazar firma inválida, destinatario ajeno, repetición o mensaje corrupto de forma explícita; no traducirlos a un estado exitoso ni permitir que el mensaje modifique datos comerciales. Las respuestas duplicadas deben ser idempotentes. Una orden de desbloqueo no revierte historial ni datos y debe tener mayor secuencia que el bloqueo que sustituye.

## Política recomendada de desconexión

1. **Internet no es condición de inicio:** no hay llamada de red durante import, inicio ni disponibilidad de pantallas comerciales.
2. **Caída de red:** conservar el último lease firmado y permitir operaciones locales. Mostrar “sin conexión / última verificación” sin borrar estado o datos.
3. **Lease offline:** recomendar un `offline_valid_until` firmado de hasta 30 días desde una verificación satisfactoria, configurable por plan. Es una propuesta de producto, no un valor implementado ni acordado contractualmente.
4. **Fin de lease sin conexión:** mostrar licencia “verificación vencida” y seguir preservando datos. Recomendación inicial: no bloquear operaciones locales automáticamente solo por no poder contactar al servicio. Cualquier modo limitado por vencimiento contractual debe ser una decisión explícita de producto, con lectura/exportación y recuperación local garantizadas.
5. **Bloqueo remoto:** solo una orden válida, firmada, dirigida a esta instalación y recibida con conexión puede cambiar el estado local. No es posible hacer llegar un bloqueo o desbloqueo mientras el equipo está desconectado. Aplicarlo de forma atómica, auditable y reversible mediante una orden posterior válida.
6. **Recuperación:** al volver Internet, enviar solo datos mínimos de licencia/versión y recibir lease/órdenes firmadas. No sincronizar ventas, clientes o credenciales por defecto. Un fallo del servicio remoto no revierte ni deshace operaciones locales.

El valor de 30 días y el efecto comercial de vencimiento requieren aprobación del propietario antes de implementar. Nunca codificar como requisito local una validación de licencia en línea.

## Reloj, manipulación local y límites de confianza

Firmas evitan que un tercero fabrique un lease válido sin la clave privada central, pero no convierten un equipo administrado por el cliente en un entorno incorruptible. Un administrador local puede modificar el reloj, restaurar una copia vieja de la base o alterar el ejecutable. Sin TPM/secure clock o un contador externo confiable, no se puede garantizar resistencia total al retroceso temporal mientras el equipo permanece offline.

Mitigaciones razonables a evaluar: mantener la última hora UTC vista y secuencia dentro del estado local; detectar saltos hacia atrás y cambios anómalos; solicitar revalidación al reconectar; usar protección de clave disponible en el SO si se justifica. Registrar alertas y pedir revisión, no causar un bloqueo irreversible por una anomalía de reloj. Documentar explícitamente el nivel de amenaza aceptado.

## Límites y seguridad del servicio central

- Claves privadas fuera de instalaciones de clientes, en servicio restringido/administrado; rotación y revocación planificadas.
- Separar funciones de pagos, administración de cliente y firma; una incidencia del panel central no debe alterar DB local fuera de órdenes firmadas.
- API saliente TLS con autenticación de instalación; no compartir credenciales entre comercios.
- No confiar en identificadores enviados sin firma; no ejecutar contenido arbitrario ni SQL recibido.
- Órdenes acotadas a acciones enumeradas y versionadas, con caducidad, secuencia y registro de aplicación local.
- Respetar privacidad y minimización: no enviar datos comerciales para “verificar licencia”.
