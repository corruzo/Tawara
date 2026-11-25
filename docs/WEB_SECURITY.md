# Seguridad web

## Alcance y estado

Este documento describe los controles que existen en el código de la Fase 1.3.
No representa una certificación ni sustituye la configuración de red de cada
instalación.

| Control | Estado | Implementación / límite |
|---|---|---|
| CSRF en métodos que modifican estado | Implementado | Token HMAC-SHA256 ligado a la cookie de sesión o a una semilla preautenticación; token obligatorio para todo método distinto de GET, HEAD y OPTIONS. |
| Formularios HTML | Implementado | Campo oculto CSRF en formularios de login, configuración inicial, desbloqueo, cuenta y administración. |
| Cliente HTMX | Parcial | El JavaScript local adjunta el token y presenta errores CSRF, pero `htmx.min.js` continúa siendo un placeholder y no procesa realmente `hx-*`. |
| Validación de origen y host | Implementado | Si Origin/Referer está presente, esquema y autoridad deben coincidir con el transporte configurado y Host. Un host no confiable no puede ejecutar solicitudes inseguras. |
| CSP y cabeceras | Implementado | Política central aplicada a respuestas dinámicas y estáticas; CSP sin `unsafe-inline`; HSTS solo en modo HTTPS declarado. |
| Escape XSS | Implementado para las plantillas revisadas | Jinja2 autoescapa; el HTML de auditoría usa escape explícito; se retiraron handlers/script/estilos inline que impedían una CSP estricta. |
| Errores HTTP | Implementado | El cliente recibe mensajes genéricos ante errores inesperados; los logs de solicitud guardan identificador y tipo, no el mensaje de excepción. |
| TLS y firewall | Pendiente del operador | Tawara no termina TLS ni configura reglas de red. HTTP LAN no cifra credenciales ni cookies. |

## CSRF y formularios

Todos los métodos distintos de `GET`, `HEAD` y `OPTIONS` requieren prueba CSRF,
incluidas autenticación, configuración inicial, cierre de sesión, desbloqueo,
cambio de secreto y rutas administrativas. La comprobación ocurre como dependencia
global de FastAPI antes de ejecutar la ruta. Si falta el token, no se invoca el
caso de uso y por tanto no se escribe ni se audita una operación comercial.

- Tras login, el token se deriva mediante HMAC-SHA256 del token opaco de sesión;
  cambia al rotar la sesión. El valor del token de sesión no se registra.
- Antes del login, Tawara crea una semilla aleatoria de 256 bits en la cookie
  `tawar_csrf_seed` (HttpOnly, SameSite=Strict, Secure según transporte, Path `/`,
  duración de una hora). El token presentado en HTML se deriva de esa semilla; el
  identificador de dispositivo no es una clave CSRF y no se reutiliza como secreto.
- El login exitoso elimina la semilla preautenticación y emite una sesión nueva.
  Logout y cambio de secreto limpian ambas cookies de autenticación.
- Formularios HTML transmiten `csrf_token`; las solicitudes AJAX/HTMX pueden usar
  `X-CSRF-Token`. Si el cliente envía ambos y difieren, la solicitud se rechaza.
- Origin se prefiere a Referer. Si ambos faltan, se exige igualmente el token y un
  Host confiable; la ausencia de esos encabezados no crea un bypass.
- Los tokens se verifican con comparación constante. Las respuestas CSRF usan un
  mensaje genérico, y las solicitudes HX reciben `HX-CSRF-Error` para mostrar el
  error de forma segura mediante `textContent`.

Los valores host permitidos por defecto son `localhost` y direcciones IP privadas,
loopback o link-local. El operador puede añadir nombres exactos con
`trusted_hosts` en `config.toml` o `TAWAR_TRUSTED_HOSTS` (lista TOML o nombres
separados por comas en la variable de entorno); no se aceptan comodines. Para
HTTPS con un nombre DNS, debe enumerarse ese nombre. No se confía en
`X-Forwarded-Host` ni `X-Forwarded-Proto`.

## XSS y política CSP

Las plantillas usan el escape automático de Jinja2. No se encontró uso de `safe`
ni `Markup` en los puntos revisados. Los errores internos de `/setup` no muestran
trazas, rutas, SQL ni texto de excepción; los mensajes de dominio se renderizan
como texto escapado. Los resultados HTMX de auditoría también escapan el detalle.

Cabecera implementada:

```text
default-src 'self'; base-uri 'self'; object-src 'none';
script-src 'self'; style-src 'self'; img-src 'self' data:;
font-src 'self'; connect-src 'self'; form-action 'self';
frame-ancestors 'none'
```

Los scripts y estilos deben servirse desde el mismo origen. No se permiten
`unsafe-inline`, `unsafe-eval`, fuentes externas ni conexiones a terceros. Se
eliminaron los scripts inline de login y los estilos inline de verificación de
auditoría. Si una función futura requiere inline, debe migrarse a archivo local o
justificarse con nonce/hash y pruebas; no se debe relajar la política global.

## Cabeceras y caché

| Cabecera | Política |
|---|---|
| `Content-Security-Policy` | Política anterior; `frame-ancestors 'none'`. |
| `X-Content-Type-Options` | `nosniff`. |
| `X-Frame-Options` | `DENY` como defensa de compatibilidad. |
| `Referrer-Policy` | `no-referrer`. |
| `Permissions-Policy` | Cámara, micrófono, geolocalización, pagos y USB deshabilitados. |
| `Cache-Control` | `no-store` para rutas dinámicas no estáticas. |
| `Strict-Transport-Security` | `max-age=31536000` solo con `transport_mode = "https_proxy"`. |

## Transporte LAN HTTP y HTTPS detrás de proxy

HTTP LAN es un modo de compatibilidad local, no un transporte confidencial: un
dispositivo con acceso a la red puede observar credenciales, PIN o cookies. Limite
el listener y el firewall a redes privadas confiables; no publique el puerto ni
configure port-forwarding.

Para HTTPS, el operador debe instalar y mantener un proxy inverso con TLS válido,
configurar `transport_mode = "https_proxy"` y agregar el nombre público local a
`trusted_hosts`. Tawara no crea certificados ni termina TLS. El proxy debe
conservar el `Host` externo, restringir el acceso al backend y permitir únicamente
el puerto/origen esperado. Uvicorn se inicia con `proxy_headers=False`; encabezados
reenviados no cambian el esquema confiable ni habilitan cookies Secure.

```toml
# Ejemplo para HTTP en una LAN confiable; el nombre es opcional si se accede
# directamente mediante una IP privada.
transport_mode = "lan_http"
trusted_hosts = ["tawara.local"]

# Para un proxy que sirve https://tawara.local:
# transport_mode = "https_proxy"
# trusted_hosts = ["tawara.local"]
```

| Cookie | HttpOnly | SameSite | Secure | Path | Duración |
|---|---|---|---|---|---:|
| `tawar_session` | Sí | Strict | En `https_proxy` | `/` | 12 h |
| `tawar_device` | Sí | Lax | En `https_proxy` | `/` | 365 días |
| `tawar_csrf_seed` | Sí | Strict | En `https_proxy` | `/` | 1 h |

La compatibilidad heredada con `secure_cookies` se conserva en la carga de
configuración; si contradice `transport_mode`, el arranque falla. La configuración
explícita de modo representa una afirmación del operador: no se detecta TLS
automáticamente ni se confía en cabeceras manipulables por el cliente.

## Pruebas y riesgos pendientes

Las pruebas de integración cubren tokens ausentes, incorrectos, de otra sesión,
rotación, origen ajeno, Host no confiable, solicitud HTMX, login/logout, ausencia
de efectos laterales, escape XSS, cabeceras y modos HTTP/HTTPS.

Pendiente: HTMX real, prueba de navegador con recursos CSP, despliegue TLS/firewall
por instalación, rotación/renovación amigable de formularios abiertos por más de
una hora y revisión de seguridad independiente tras el cierre de cambios. Las
pruebas no cubren todos los navegadores, proxies o amenazas de un equipo local
comprometido.
