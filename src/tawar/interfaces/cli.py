"""CLI de administración de TAWAR."""

import getpass
import sys

from tawar.config import load_config
from tawar.domain.auth import Role
from tawar.domain.password_policy import validate_secret_for_role
from tawar.infrastructure.db.connection import create_connection
from tawar.infrastructure.db.migrator import Migrator
from tawar.infrastructure.repositories.session import SqliteSessionRepository
from tawar.infrastructure.repositories.user import SqliteUserRepository
from tawar.infrastructure.security.hasher import hash_secret


def reset_owner_password() -> None:
    """Restablece la contraseña del dueño desde la consola con acceso físico."""
    config = load_config()
    conn = create_connection(config.db_path)
    migrator = Migrator(conn)
    migrator.run_migrations()

    user_repo = SqliteUserRepository(conn)
    session_repo = SqliteSessionRepository(conn)

    cursor = conn.cursor()
    cursor.execute(
        "SELECT id, username FROM user WHERE role = ? AND active = 1 ORDER BY id ASC LIMIT 1",
        (Role.OWNER.value,),
    )
    row = cursor.fetchone()
    cursor.close()

    if not row:
        print("Error: No existe un usuario dueño activo en el sistema.", file=sys.stderr)
        conn.close()
        sys.exit(1)

    owner_id = int(row["id"])
    owner_username = str(row["username"])
    print(f"Restableciendo contraseña para el dueño: {owner_username}")

    new_password = getpass.getpass("Nueva contraseña (mínimo 10 caracteres): ")
    confirm_password = getpass.getpass("Confirmar contraseña: ")

    if new_password != confirm_password:
        print("Error: Las contraseñas no coinciden.", file=sys.stderr)
        conn.close()
        sys.exit(1)

    try:
        validate_secret_for_role(new_password, Role.OWNER)
    except Exception as exc:
        print(f"Error de validación: {exc}", file=sys.stderr)
        conn.close()
        sys.exit(1)

    new_hash = hash_secret(new_password)
    from datetime import UTC, datetime

    now_utc = datetime.now(UTC)

    conn.execute("BEGIN IMMEDIATE")
    try:
        user_repo.update_secret(owner_id, new_hash)
        session_repo.revoke_all_for_user(owner_id, now_utc)
        conn.execute("COMMIT")
        print("Contraseña del dueño restablecida con éxito. Sesiones previas revocadas.")
    except Exception as exc:
        conn.execute("ROLLBACK")
        print(f"Error al actualizar la base de datos: {exc}", file=sys.stderr)
        sys.exit(1)
    finally:
        conn.close()


def main() -> None:
    if len(sys.argv) < 2:
        print("Uso: python -m tawar.interfaces.cli <comando>")
        print("Comandos disponibles:")
        print("  reset-owner-password    Restablece la contraseña del dueño")
        sys.exit(1)

    command = sys.argv[1]
    if command == "reset-owner-password":
        reset_owner_password()
    else:
        print(f"Comando desconocido: '{command}'", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
