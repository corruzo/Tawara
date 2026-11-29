# Autenticación, sesiones y autorización

Este documento describe autenticación/sesiones de la Fase 1.2 y las decisiones web
de CSRF/transporte que las complementan desde la Fase 1.3. Lo propuesto o pendiente
se identifica expresamente; no implica que exista ya.

## Estado

| Área | Estado | Evidencia |
|---|---|---|
| Login de owner y personal | Implementado | Servicio común de autenticación y rutas HTTP locales |
| Rate limiting | Implementado | Contadores persistentes en SQLite, comprobados dentro de `BEGIN IMMEDIATE` |
| Sesiones por dispositivo | Implementado | Token aleatorio, hash persistido, revocación y expiración |
| Cookies HTTP/HTTPS | Implementado | `TAWAR_TRANSPORT_MODE` selecciona HTTP LAN o proxy HTTPS; la opción heredada se valida |
| Autorización | Implementado para permisos existentes | Matriz central en `ROLE_PERMISSIONS`; los servicios y rutas aplican permisos |
| Auditoría de autenticación y administración | Implementado | Eventos persistidos en el log append-only existente |
| Protección CSRF | Implementado | Token HMAC vinculado a sesión o semilla preautenticación; cubre métodos inseguros y comprueba origen/host |
| Terminación TLS y configuración del firewall | Pendiente del operador | Tawara no instala ni configura TLS ni reglas de red |
| Limpieza/retención de intentos de login | Pendiente | La tabla de intentos aún no tiene política de retención |

## Autenticación y rate limiting

- Owner inicia sesión con nombre y contraseña; cashier y supervisor, con ID y PIN.
- Credenciales incorrectas, usuarios inexistentes, inactivos o de un rol no esperado
  reciben el mismo texto de error. Se verifica un hash ficticio cuando el usuario no
  existe para evitar una ruta de fallo trivialmente más rápida.
- Los identificadores usados para limitar intentos se normalizan y guardan como
  SHA-256 en `login_attempt.identifier_key`; no se persiste el identificador de login
  enviado en claro en ese campo.
- Política vigente:
  - 5 fallos por cuenta/identificador en 5 minutos.
  - 10 fallos por dispositivo en 10 minutos.
  - 60 fallos por IP de origen en 10 minutos, considerando que varios puestos de una
    LAN pueden compartir IP pública/local de salida.
  - Al quinto fallo válido de una cuenta existente se aplica un bloqueo temporal de
    5 minutos. No hay bloqueo permanente.
- Los controles por dispositivo e IP también cubren identificadores inexistentes o
  de otro flujo de login. Cambiar repetidamente el identificador no reinicia dichos
  contadores. El conteo y el registro del fallo ocurren en la transacción inmediata
  de SQLite, por lo que solicitudes concurrentes no comparten una lectura obsoleta
  del umbral.
- Los intentos fallidos al desbloquear una sesión o cambiar el secreto actual se
  someten a los mismos límites y se auditan. Una petición ya limitada se rechaza con
  respuesta genérica; no se añade una fila por cada petición bloqueada.
- La cuota IP puede bloquear temporalmente a varios empleados legítimos si se
  alcanza desde una LAN compartida. Los límites son deliberadamente temporales y
  deberán calibrarse con datos de operación, no con una cifra de usuarios supuesta.

## Política de sesiones

- El servidor genera tokens opacos aleatorios de 256 bits y solo guarda su SHA-256.
- El token se entrega en cookie `tawar_session`; la sesión y su revocación viven en
  SQLite y sobreviven al reinicio del proceso.
- No se limita el número de sesiones simultáneas de una cuenta. Inicios de sesión
  simultáneos de empleados distintos no revocan ni reemplazan las sesiones entre sí.
- Si el navegador presenta una sesión anterior durante un nuevo login, esa sesión
  se revoca y el nuevo login recibe un token diferente. Las sesiones de otros
  dispositivos no se invalidan por ese cambio.
- Expiración absoluta: 12 horas. Inactividad: 180 segundos para personal y 600
  segundos para owner; al excederla, la sesión queda bloqueada y requiere verificar
  nuevamente el secreto.
- Logout revoca la sesión actual. Un cambio de secreto propio, un restablecimiento
  administrativo o la desactivación de una cuenta revoca todas las sesiones de esa
  cuenta.
- La cookie de dispositivo no es una credencial de autenticación. Su identificador
  complementa el límite por IP y puede regenerarse si el usuario borra las cookies.

## Cookies y transporte

Configurar `transport_mode` en `config.toml` o `TAWAR_TRANSPORT_MODE`.
Los nombres locales no estándar se agregan en `trusted_hosts` o
`TAWAR_TRUSTED_HOSTS`:

```toml
# HTTP local en una LAN confiable
transport_mode = "lan_http"
trusted_hosts = ["tawara.local"]

# La instalación sirve la aplicación mediante HTTPS
# transport_mode = "https_proxy"
```

La aplicación permite `localhost` y hosts IP privados, loopback o link-local; otros
nombres deben enumerarse exactamente, sin comodines. Para HTTPS se debe declarar
`https_proxy`; la aplicación no puede inferir de forma segura una terminación TLS
externa ni configura TLS por sí sola. La opción heredada `secure_cookies` se acepta
por compatibilidad, pero una contradicción con `transport_mode` impide el arranque.

| Cookie | HttpOnly | SameSite | Secure | Path | Duración |
|---|---:|---|---|---|---:|
| `tawar_session` | Sí | Strict | En `https_proxy` | `/` | 12 horas |
| `tawar_device` | Sí | Lax | En `https_proxy` | `/` | 365 días |
| `tawar_csrf_seed` | Sí | Strict | Según `transport_mode` | `/` | 1 hora |

La cookie de sesión se limpia ante logout y cuando una sesión deja de ser válida.
Las respuestas de emisión/eliminación de sesión llevan `Cache-Control: no-store`.
En HTTP, `Secure` se omite para permitir login desde clientes LAN; por ello HTTP solo
debe usarse en una red confiable. En HTTPS, no omitir `secure_cookies=true`.

La cookie `tawar_csrf_seed` contiene una semilla aleatoria previa a la autenticación;
el valor del token CSRF se deriva con HMAC y no se guarda en la base ni en logs. Tras
login el token se deriva de la nueva sesión, por lo que rota automáticamente. Los
formularios tradicionales envían un campo oculto; HTMX/AJAX puede enviar
`X-CSRF-Token`. La ausencia de Origin/Referer no omite la comprobación del token ni
la política de Host. `SameSite` se mantiene como defensa en profundidad, no como
único control CSRF.

## Matriz de permisos vigente

Los roles no se usan como barrera visual ni se comparan directamente en distintas
rutas: se consultan permisos centralizados. No existen todavía operaciones
comerciales que justifiquen conceder permisos de caja o inventario.

| Operación protegida actualmente | OWNER | SUPERVISOR | CASHIER |
|---|---:|---:|---:|
| Gestionar usuarios (`MANAGE_USERS`) | Sí | No | No |
| Ver auditoría (`VIEW_AUDIT`) | Sí | No | No |
| Desbloquear usuario (`UNLOCK_USER`) | Sí | No | No |

La matriz es la política implementada hoy, no una recomendación final para el
producto. Al agregar operaciones comerciales se deben definir permisos por caso de
uso, aplicar la verificación en el servicio y la ruta, y añadir pruebas negativas y
positivas por rol. La separación permite ampliar posteriormente el alcance a
establecimientos/organizaciones sin afirmar que ya exista multi-tenancy.

## Auditoría

Se registran login exitoso/fallido, umbral de rate limit, bloqueo temporal, logout,
reemplazo/expiración/bloqueo/desbloqueo de sesión, cambio de secreto propio,
restablecimiento de secreto, cambios de rol/estado y desbloqueo administrativo.
Los cambios administrativos se auditan en la misma transacción que la modificación.

No se registran PIN, contraseñas, secreto nuevo ni tokens crudos de sesión. El hash
del token permanece en la tabla de sesiones, no en el log de auditoría.

## Riesgos y trabajo propuesto

1. Desplegar TLS y firewall en cada instalación que transporte credenciales reales;
   `Secure` en una cookie no cifra el tráfico y el modo proxy no configura TLS.
2. Definir retención/pruning para `login_attempt` sin degradar auditoría ni límites.
3. Probar restauración de backup y recuperación de sesión/DB en instalaciones reales.
4. Medir carga LAN y ajustar las cuotas con pruebas; no se afirma un máximo de
   usuarios concurrentes soportados.
5. Verificar el SHA-256 de HTMX 2.0.8 local y mantener la validacion de interacciones HX en navegador.
   `hx-*` ya se procesan con la version local; la capa CSRF agrega el token a las solicitudes HX.

## Validación de Fase 1.2

Validación local en Windows con Python 3.12.10:

- Suite completa: **62 passed** (incluye pruebas dirigidas de autenticación y
  concurrencia); Starlette muestra una advertencia de deprecación de `httpx` en su
  `TestClient`.
- Ruff lint: **OK**.
- Ruff format check: **OK**.
- mypy estricto: **OK**.

Estos resultados validan el código probado, pero no cierran los riesgos pendientes
de TLS/firewall, backup/restore o carga LAN, y no equivalen a certificación de
despliegue comercial.

## Controles web de Fase 1.3

La estrategia y sus límites están documentados en [WEB_SECURITY.md](./WEB_SECURITY.md).
La validación de Fase 1.3 ejecutó la suite completa (**72 passed**), Ruff check,
Ruff format check y mypy estricto en Python 3.12.10. La capa CSRF protege también
las rutas de autenticación; TLS/firewall siguen siendo decisiones operativas del
comercio.
