# Autenticación, sesiones y autorización

Este documento describe el comportamiento comprobado en el código de la Fase 1.2.
Lo propuesto o pendiente se identifica expresamente; no implica que exista ya.

## Estado

| Área | Estado | Evidencia |
|---|---|---|
| Login de owner y personal | Implementado | Servicio común de autenticación y rutas HTTP locales |
| Rate limiting | Implementado | Contadores persistentes en SQLite, comprobados dentro de `BEGIN IMMEDIATE` |
| Sesiones por dispositivo | Implementado | Token aleatorio, hash persistido, revocación y expiración |
| Cookies HTTP/HTTPS | Implementado | `TAWAR_SECURE_COOKIES`, validado al cargar configuración |
| Autorización | Implementado para permisos existentes | Matriz central en `ROLE_PERMISSIONS`; los servicios y rutas aplican permisos |
| Auditoría de autenticación y administración | Implementado | Eventos persistidos en el log append-only existente |
| Protección CSRF mediante token u origen confiable | Pendiente | `SameSite=Strict` en la cookie de sesión no sustituye una defensa CSRF completa |
| Terminación TLS y configuración del firewall | Pendiente | `Secure` marca cookies; no instala ni configura TLS |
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

Configurar `secure_cookies` en `config.toml` o `TAWAR_SECURE_COOKIES`:

```toml
# HTTP local en una LAN confiable
secure_cookies = false

# La instalación sirve la aplicación mediante HTTPS
# secure_cookies = true
```

La opción se valida al iniciar/cargar configuración como booleano explícito
`true`/`false`. Para una instalación HTTPS se debe establecer `true`; la aplicación
no puede inferir de forma segura una terminación TLS externa ni configura TLS por sí
sola.

| Cookie | HttpOnly | SameSite | Secure | Path | Duración |
|---|---:|---|---|---|---:|
| `tawar_session` | Sí | Strict | Según `secure_cookies` | `/` | 12 horas |
| `tawar_device` | Sí | Lax | Según `secure_cookies` | `/` | 365 días |

La cookie de sesión se limpia ante logout y cuando una sesión deja de ser válida.
Las respuestas de emisión/eliminación de sesión llevan `Cache-Control: no-store`.
En HTTP, `Secure` se omite para permitir login desde clientes LAN; por ello HTTP solo
debe usarse en una red confiable. En HTTPS, no omitir `secure_cookies=true`.

**Riesgo pendiente:** no se implementa todavía un token CSRF ni una validación de
`Origin` contra una lista confiable. `SameSite=Strict` reduce solicitudes cross-site
habituales, pero no es una defensa completa, especialmente frente a escenarios
same-site o configuraciones de red/origen no confiables.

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

1. Implementar una defensa CSRF adecuada al modo de acceso LAN y a HTTPS, con
   validación para formularios y pruebas de solicitudes cross-origin.
2. Desplegar TLS y definir hosts/proxies confiables, firewall y exposición LAN antes
   de uso con credenciales reales; `Secure` en una cookie no cifra el tráfico.
3. Definir retención/pruning para `login_attempt` sin degradar auditoría ni límites.
4. Probar restauración de backup y recuperación de sesión/DB en instalaciones reales.
5. Medir carga LAN y ajustar las cuotas con pruebas; no se afirma un máximo de
   usuarios concurrentes soportados.

## Validación de Fase 1.2

Validación local en Windows con Python 3.12.10:

- Suite completa: **62 passed** (incluye pruebas dirigidas de autenticación y
  concurrencia); Starlette muestra una advertencia de deprecación de `httpx` en su
  `TestClient`.
- Ruff lint: **OK**.
- Ruff format check: **OK**.
- mypy estricto: **OK**.

Estos resultados validan el código probado, pero no cierran los riesgos pendientes
de CSRF, TLS/firewall, backup/restore o carga LAN, y no equivalen a certificación de
despliegue comercial.
