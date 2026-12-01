# Operación y verificación de Tawara

Esta guía separa las comprobaciones automatizadas de las que deben ejecutarse en el
equipo físico del comercio. Una ejecución correcta de CI no certifica el disco,
firewall, antivirus, permisos ni router de una instalación concreta.

## 1. Arranque, cierre y reinicio en Windows

Requisitos: Windows 10/11, Python 3.12 y `uv`. Desde la raíz del proyecto:

```powershell
uv sync
.`TAWAR_Iniciar.bat`
```

El launcher comprueba primero `http://127.0.0.1:8000/health`. Si ya existe un Tawara
saludable no crea otra instancia; si no, abre una ventana separada para el servidor,
espera hasta 45 segundos y abre el navegador. Mantenga abierta la ventana
`TAWAR - Servidor` mientras use el sistema. Para detenerlo, use `Ctrl+C` en esa
ventana y espere a que el proceso termine.

Comprobación de aceptación en el PC del comercio:

1. Inicie con el launcher y confirme que el dashboard o la configuración inicial
   aparecen sin errores.
2. Abra otra vez el launcher: debe detectar la instancia existente y no duplicarla.
3. Detenga el servidor con `Ctrl+C`; confirme que el proceso termina.
4. Inicie de nuevo y compruebe que los usuarios y datos siguen disponibles.
5. Abra `http://127.0.0.1:8000/health`; debe responder HTTP 200 con
   `"status":"ok"` y una versión de esquema.
6. Repita tras reiniciar Windows. No elimine archivos `.lock`, `-wal` o `-shm`
   manualmente.

Si el launcher no detecta salud en 45 segundos, revise la ventana del servidor y
`data/logs/tawar.log`. Un puerto 8000 ocupado por otra aplicación también puede
impedir el inicio; no mate procesos desconocidos. Cambie el puerto de Tawara solo
después de comprobar qué proceso lo utiliza.

## 2. Integridad, backup y restauración

Desde PowerShell, en la raíz del proyecto:

```powershell
uv run python -m tawar.interfaces.cli backup-create
uv run python -m tawar.interfaces.cli backup-list
uv run python -m tawar.interfaces.cli backup-validate <UUID>
```

Para ensayar restauración, use primero una instalación de prueba o una copia aislada
de la carpeta de datos. No practique por primera vez sobre la base de producción.
La restauración requiere el servidor detenido:

```powershell
uv run python -m tawar.interfaces.cli backup-restore <UUID>
uv run python -m tawar.interfaces.cli verify-audit
```

Después de restaurar, inicie Tawara y verifique inicio de sesión, conteos y algunos
registros conocidos. Conserve la copia preventiva que genera el proceso. Copie
periódicamente el directorio completo del backup a un medio externo desconectado o
protegido; un backup en el mismo disco no protege frente a daño o robo del equipo.

Los backups actuales no están cifrados. Restrinja la carpeta a las cuentas de Windows
autorizadas y no los envíe por canales públicos.

## 3. Diagnóstico básico

| Síntoma | Comprobación |
|---|---|
| El navegador no abre | Revisar la ventana del servidor, `data/logs/tawar.log` y `/health`. |
| El launcher dice que no está listo | Confirmar que Python/uv están instalados, revisar errores de configuración y puerto ocupado. |
| Un móvil no conecta | Confirmar misma Wi-Fi/LAN, IP correcta, perfil de firewall Privado y puerto TCP permitido. |
| La hora/zona horaria falla | Ejecutar `uv sync` para instalar `tzdata`; revisar `timezone` en `config.toml`. |
| La base está ocupada | Esperar a que termine la operación; no borrar locks ni sidecars de SQLite. |
| La restauración se rechaza | Cerrar el servidor y otras herramientas que abran la base; reintentar sin forzar archivos. |

No comparta públicamente `tawar.log`, bases de datos, backups, tokens ni capturas con
información de clientes. Antes de enviar logs a soporte, revise que no contengan datos
personales.

## 4. Acceso por red local y seguridad

- El modo predeterminado `lan_http` no cifra contraseñas, PIN ni cookies en tránsito.
  Úselo solo en una LAN privada y confiable, con Wi-Fi protegida y dispositivos
  autorizados. No exponga el puerto 8000 a Internet, no configure port-forwarding y
  no use redes Wi-Fi públicas.
- En la primera alerta de Windows Defender Firewall, permita Python únicamente en
  redes privadas. Si la regla no aparece, cree una regla de entrada TCP para el puerto
  configurado y aplíquela solo al perfil Privado. No habilite el perfil Público.
- Si se requiere acceso fuera de la LAN o una red compartida no confiable, no basta
  con cambiar una opción: configure un proxy inverso con TLS válido, restrinja el
  backend al proxy, establezca `transport_mode = "https_proxy"` y enumere el nombre
  DNS exacto en `trusted_hosts`. La aplicación no instala certificados ni configura
  el firewall.
- Mantenga Windows, navegador y router actualizados. Use una contraseña de propietario
  robusta y PIN distintos por trabajador. Limite el acceso físico al PC servidor.

## 5. Qué valida CI y qué requiere instalación real

CI ejecuta pytest, Ruff (lint y formato) y mypy en Ubuntu y Windows con Python 3.12.
Las pruebas automatizadas cubren migraciones, conexiones SQLite, concurrencia HTTP,
locks entre procesos, backups, validación/restauración, CSRF, permisos, cabeceras,
login y ciclo de vida de arranque/reinicio de la aplicación.

CI no puede validar la calidad del disco del comercio, reinicios eléctricos, reglas
reales de Defender Firewall, aislamiento de la Wi-Fi, cobertura del router, navegador
móvil real ni recuperación desde un USB externo. Esas comprobaciones deben firmarse
en la aceptación de cada instalación antes de cargar datos reales.
