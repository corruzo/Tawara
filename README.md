# TAWAR

Sistema OFFLINE para licorerías y expendios de licor que reemplaza el papel donde se anotan los despachos y consumos de clientes (cervezas por barra, saldos prepagados, cuentas). Corre en un servidor local (laptop con Windows 10/11 o Linux) y se usa desde tablets o celulares del personal por red de área local (LAN).

Antes de poner una instalación en producción, siga la [guía de operación, recuperación y aceptación](docs/OPERATIONS_RUNBOOK.md). Distingue las pruebas automatizadas de las verificaciones que deben hacerse en el PC y la red del comercio.

## Requisitos

- Python 3.12+
- `tzdata` (incluido como dependencia para disponibilidad de zonas IANA en Windows)
- `uv` (recomendado) o entorno virtual estándar

## Instalación

1. Sincronizar o instalar dependencias:
   ```bash
   uv sync
   ```
   (o en un entorno virtual activo: `uv pip install -e .` o dependencias vía `pip`).

## Arranque del servidor

### Inicio rápido en Windows

Después de `git pull` y `uv sync`, haga doble clic en `TAWAR_Iniciar.bat` en la raíz del repositorio. Abre una ventana dedicada, espera un health check y abre el navegador. Si detecta una instancia saludable en el puerto 8000, no duplica el servidor. Detenga con `Ctrl+C` en la ventana `TAWAR - Servidor`. El launcher asume el puerto predeterminado 8000.


Para aplicar migraciones pendientes y levantar el servidor:

```bash
uv run python -m tawar
```

El servidor quedará escuchando en `http://0.0.0.0:8000`.

## Configuración

TAWAR lee primero `config.toml` en la raíz del repositorio y permite sobrescribir cada
opción mediante variables de entorno con prefijo `TAWAR_`. Ejemplo para una instalación
local en Venezuela:

```toml
db_path = "data/tawar.db"
host = "0.0.0.0"
port = 8000
timezone = "America/Caracas"
idle_timeout_staff_seconds = 180
idle_timeout_owner_seconds = 600
log_dir = "data/logs"
backup_dir = "data/backups"
transport_mode = "lan_http"
trusted_hosts = []
```

Para una instalación detrás de un proxy que termina TLS, configure
`transport_mode = "https_proxy"` y enumere los hosts exactos en `trusted_hosts`.
El modo predeterminado `lan_http` no cifra el tráfico de la red local: úselo solo en
una LAN privada y controlada, con firewall restringido. No exponga directamente el
puerto 8000 a Internet.

Variables equivalentes: `TAWAR_DB_PATH`, `TAWAR_HOST`, `TAWAR_PORT`,
`TAWAR_TIMEZONE`, `TAWAR_IDLE_TIMEOUT_STAFF_SECONDS`,
`TAWAR_IDLE_TIMEOUT_OWNER_SECONDS`, `TAWAR_LOG_DIR`, `TAWAR_BACKUP_DIR`,
`TAWAR_TRANSPORT_MODE` y `TAWAR_TRUSTED_HOSTS`. Esta última acepta hosts
separados por comas.

## Validación de calidad

Desde la raíz del repositorio, con dependencias sincronizadas:

```bash
uv run pytest
uv run ruff check .
uv run ruff format --check .
uv run mypy
uv build
```

## Inventario

El inventario avanzado (productos, almacenes, kardex, costos USD/Bs, compras,
transferencias, conteos, alertas y reportes) está documentado en
[docs/INVENTORY.md](docs/INVENTORY.md). La migración 0009 es aditiva; antes de
actualizar una base existente, confirme que hay un backup válido con los comandos
de esta sección. Para el estado de implementación, limitaciones y validación,
consulte [INVENTARIO.md](INVENTARIO.md).

## Backups y recuperación SQLite

Los backups locales se crean con la API nativa de SQLite y se validan antes de publicarse:

```bash
uv run python -m tawar.interfaces.cli backup-create
uv run python -m tawar.interfaces.cli backup-list
uv run python -m tawar.interfaces.cli backup-validate <UUID>
```

La restauración debe ejecutarse con el servidor detenido:

```bash
uv run python -m tawar.interfaces.cli backup-restore <UUID>
```

Por defecto los respaldos quedan en `data/backups`. Configure `backup_dir` en
`config.toml` o `TAWAR_BACKUP_DIR` para cambiarla. Consulte
[docs/BACKUP_AND_RECOVERY.md](docs/BACKUP_AND_RECOVERY.md) antes de restaurar,
conservar o copiar respaldos. Los backups no están cifrados y no reemplazan una
copia externa periódica.

## Cadena de Auditoría y Anclas Externas

El libro de auditoría (`audit_log`) utiliza una cadena de hashes SHA-256 solo-agregar para garantizar que ningún registro sea alterado o eliminado sin ser detectado.

> **NOTA SOBRE SEGURIDAD Y TRUNCAMIENTO:** La cadena criptográfica detecta automáticamente cualquier alteración de campos o eliminación de registros intermedios. No obstante, el borrado de los **últimos** registros de la tabla solo puede detectarse si se compara contra un ancla guardada fuera del servidor (por ejemplo, exportando el ancla al cierre de turno y enviándola al dueño por WhatsApp):
> ```bash
> # Obtener el ancla actual (seq:hash):
> uv run python -m tawar.interfaces.cli export-anchor
>
> # Verificar integridad contra un ancla previa:
> uv run python -m tawar.interfaces.cli verify-audit --anchor 45:a1b2c3...
> ```

## Nota sobre el cortafuegos de Windows (Firewall)

La primera vez que se ejecuta el servidor en Windows, el sistema operativo mostrará una alerta de seguridad de Windows Defender Firewall preguntando si se permite el acceso a la red de Python.

> **IMPORTANTE:** Es imprescindible marcar la casilla de **redes privadas** y hacer clic en **"Permitir acceso"**. De lo contrario, los dispositivos (tablets o celulares del personal) conectados al router local no podrán conectarse a la dirección IP de la laptop.
