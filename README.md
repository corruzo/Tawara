# TAWAR

Sistema OFFLINE para licorerías y expendios de licor que reemplaza el papel donde se anotan los despachos y consumos de clientes (cervezas por barra, saldos prepagados, cuentas). Corre en un servidor local (laptop con Windows 10/11 o Linux) y se usa desde tablets o celulares del personal por red de área local (LAN).

## Requisitos

- Python 3.12+
- `uv` (recomendado) o entorno virtual estándar

## Instalación

1. Sincronizar o instalar dependencias:
   ```bash
   uv sync
   ```
   (o en un entorno virtual activo: `uv pip install -e .` o dependencias vía `pip`).

## Arranque del servidor

Para aplicar migraciones pendientes y levantar el servidor:

```bash
uv run python -m tawar
```

El servidor quedará escuchando en `http://0.0.0.0:8000`.

## Nota sobre el cortafuegos de Windows (Firewall)

La primera vez que se ejecuta el servidor en Windows, el sistema operativo mostrará una alerta de seguridad de Windows Defender Firewall preguntando si se permite el acceso a la red de Python.

> **IMPORTANTE:** Es imprescindible marcar la casilla de **redes privadas** y hacer clic en **"Permitir acceso"**. De lo contrario, los dispositivos (tablets o celulares del personal) conectados al router local no podrán conectarse a la dirección IP de la laptop.
