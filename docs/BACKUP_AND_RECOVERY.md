# Backups y recuperación de Tawara

## Alcance y límites

El backup es local y no necesita Internet ni un servicio central. Se genera con la API
nativa `sqlite3.Connection.backup()`, por lo que incluye una vista consistente de los
datos confirmados aunque la base activa use WAL. No se copia directamente el archivo
`.db` activo.

La función está implementada como servicio de mantenimiento SQLite y comandos CLI;
todavía no existe una pantalla de administración, programación automática, cifrado de
backups ni copia automática fuera del equipo. Las pruebas usan SQLite y filesystem
reales, pero no sustituyen un ensayo de recuperación periódica en el equipo del comercio.

## Ubicación y formato

Por defecto, si `db_path = "data/tawar.db"`, Tawara guarda backups en `data/backups`,
fuera de los recursos web estáticos. La ubicación se puede cambiar en `config.toml`:

```toml
db_path = "data/tawar.db"
backup_dir = "data/backups"
```

También se puede definir `TAWAR_BACKUP_DIR`. Las rutas relativas se resuelven desde el
directorio de trabajo, igual que las demás rutas de configuración. Tawara rechaza una
ubicación dentro de `static`.

Cada copia final es un directorio completo `backup-<UUID>` con:

- `database.sqlite3`: snapshot independiente y portable.
- `manifest.json`: versión del formato, UUID del backup, fecha UTC, versión de Tawara
  (o `unknown` si no está disponible), UUID de instalación, esquema, versión de SQLite,
  tamaño, SHA-256 y resultados declarados de integridad.

El directorio se construye como `.incomplete-<UUID>` y solo se publica con un rename
atómico cuando el archivo y el manifiesto están escritos. Las carpetas incompletas no
aparecen como backups; una interrupción abrupta puede dejarlas para limpieza manual.
Antes de publicar, el snapshot realiza `wal_checkpoint(TRUNCATE)` y cambia a modo
`DELETE`, por lo que `database.sqlite3` queda autocontenido sin archivos `-wal`/`-shm`.
La validación rechaza directorios con archivos adicionales o enlaces simbólicos.
No se deben mover archivos individuales ni editar el manifiesto. Para copiar una
reserva a otro medio, copie el directorio `backup-<UUID>` completo.

El checksum detecta cambios accidentales y corrupción, pero no autentica al creador:
un atacante que pueda cambiar el archivo y su manifiesto puede recalcular el hash. No
hay firma criptográfica ni cifrado.

## Crear, listar y validar

Desde la raíz del proyecto, en PowerShell:

```powershell
.\.venv\Scripts\python.exe -m tawar.interfaces.cli backup-create
.\.venv\Scripts\python.exe -m tawar.interfaces.cli backup-list
.\.venv\Scripts\python.exe -m tawar.interfaces.cli backup-validate <UUID>
```

`backup-create` puede ejecutarse mientras el servidor funciona. Utiliza el snapshot
SQLite, valida el resultado antes de publicarlo y devuelve un error explícito ante
espacio insuficiente, fallos de escritura o integridad inválida. Una escritura no
confirmada concurrente no se incluye en el snapshot.

La validación comprueba el checksum SHA-256, tamaño, manifiesto, archivo SQLite real,
`PRAGMA integrity_check`, `PRAGMA foreign_key_check`, UUID de instalación, versión de
esquema y checksums de las migraciones conocidas. Las copias con esquema futuro o
migraciones incompatibles se rechazan. `backup-list` vuelve a validar cada directorio
finalizado y muestra los inválidos como tales; no considera `.incomplete-*` como una
copia disponible.

El espacio libre se comprueba antes de empezar. Si la escritura falla, el directorio
temporal se retira cuando es posible y el comando no informa éxito.

## Restaurar en el mismo equipo

1. Verifique la copia con `backup-validate <UUID>` (la restauración también vuelve a
   validarla).
2. Detenga Tawara con el procedimiento normal del equipo. La aplicación mantiene un
   lock de instancia durante su ciclo de vida; si el servidor sigue activo, restore
   se rechaza antes de modificar la base.
3. Ejecute:

   ```powershell
   .\.venv\Scripts\python.exe -m tawar.interfaces.cli backup-restore <UUID>
   ```

4. El proceso crea primero un backup preventivo de la base actual. Si falla, cancela
   antes del reemplazo.
5. Se copia el archivo a staging junto a la base, se valida el checksum, se aplican
   las migraciones compatibles y se comprueba integridad. Después se cierra/checkpoint
   del WAL de la base actual y se reemplaza el archivo mediante `os.replace`.
6. La base instalada se verifica otra vez y se agrega el evento `database_restored` a
   la cadena de auditoría recuperada. La CLI muestra el identificador de la copia
   preventiva. Reinicie Tawara solo después de que el comando informe éxito.

El lock de mantenimiento serializa backup/validación/borrado y restauración iniciados
por CLI. Los locks son archivos locales junto a la base (`.instance.lock` y
`.maintenance.lock`); no deben borrarse mientras Tawara o una operación de
mantenimiento estén activos.

Si el reemplazo atómico falla, la base original permanece. Si falla la verificación
posterior al reemplazo, Tawara intenta restaurar atómicamente el backup preventivo.
Si esa recuperación también falla, conserve el identificador de la copia preventiva y
no inicie el servidor: contacte soporte para recuperar desde esa copia. Una interrupción
después del reemplazo pero antes del evento de auditoría puede dejar una base restaurada
válida sin ese evento; el backup preventivo se conserva.

El lock coordina el servidor Tawara y los comandos de mantenimiento oficiales. No
coordina scripts externos que abran SQLite directamente; cierre esas herramientas
antes de restaurar. Una conexión ajena puede impedir checkpoint/reemplazo, especialmente
en Windows; no intente forzar ni borrar archivos WAL/SHM.

## Recuperación en otra PC

1. Instale una versión de Tawara que conozca el esquema del backup; no use una versión
   anterior incompatible.
2. Copie a un medio controlado el directorio completo `backup-<UUID>`. En el nuevo
   equipo, defina `backup_dir` (o `TAWAR_BACKUP_DIR`) para que contenga ese directorio
   y configure `db_path` como una ruta local nueva.
3. Antes de iniciar el servidor, valide y restaure:

   ```powershell
   .\.venv\Scripts\python.exe -m tawar.interfaces.cli backup-validate <UUID>
   .\.venv\Scripts\python.exe -m tawar.interfaces.cli backup-restore <UUID>
   ```

   Si no existe todavía una base en `db_path`, no hay copia preventiva que crear.
4. Inicie Tawara y, si corresponde, verifique la cadena de auditoría:

   ```powershell
   .\.venv\Scripts\python.exe -m tawar.interfaces.cli verify-audit
   .\.venv\Scripts\python.exe -m tawar
   ```

El UUID de instalación se conserva al restaurar; no se crea una instalación comercial
nueva. No copie `tawar.db-wal` o `tawar.db-shm` manualmente.

## Retención, privacidad y riesgos

- No hay retención automática ni borrado por edad/cantidad. Revise el espacio y copie
  periódicamente backups a otro medio bajo control del comercio.
- `backup-delete <UUID>` solo elimina una copia válida y se niega a borrar la última
  copia válida conocida. No elimina carpetas temporales o inválidas.
- La ubicación por defecto está en el mismo disco del servidor: no protege frente a
  robo, incendio, fallo del disco o ransomware que alcance ese disco. Mantenga una
  copia adicional desconectada o protegida por el sistema operativo.
- Los backups contienen datos comerciales y potencialmente personales. En POSIX,
  Tawara limita el directorio a modo `0700` y los archivos a `0600`; en Windows se
  heredan las ACL del directorio y Tawara no las audita ni las modifica. Verifique que
  solo cuentas autorizadas accedan a la carpeta y al medio extraíble.
- Los backups no están cifrados. No deben describirse como protegidos frente al robo
  físico del dispositivo o del medio. Antes de añadir cifrado se necesita definir
  custodia, recuperación y rotación de claves; no use claves embebidas en Tawara.
- No coloque la base activa en NAS, SMB o carpetas sincronizadas. La base activa debe
  estar en almacenamiento local fiable; una copia fuera del equipo debe ser una
  transferencia de backup, no un archivo SQLite compartido en vivo.
- `integrity_check` y los checksums no verifican que los registros de la cadena de
  auditoría sean matemáticamente válidos ni protegen contra un administrador local que
  reescriba el archivo. Use `verify-audit` y conserve anclas fuera del equipo si se
  requiere esa garantía.

## Limpieza de temporales

Una caída del proceso puede dejar `.incomplete-<UUID>` en la carpeta de backups o
`.<nombre-db>.restore-*.tmp` junto a la base. No se presentan como backups válidos.
Confirme primero que el servidor y las operaciones CLI están detenidos; preserve una
copia del directorio si hay dudas y retire solo temporales concretos ya identificados.
No borre archivos `-wal`/`-shm` manualmente.
