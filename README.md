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
