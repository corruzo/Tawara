"""Coordinación entre el servidor y las operaciones de mantenimiento SQLite."""

from __future__ import annotations

import importlib
import os
import threading
from pathlib import Path
from typing import BinaryIO, ClassVar, Protocol, cast


class DatabaseBusyError(RuntimeError):
    """Indica que otra instancia u operación mantiene un lock de base de datos."""


class _WindowsLockApi(Protocol):
    LK_NBLCK: int
    LK_UNLCK: int

    def locking(self, file_descriptor: int, mode: int, nbytes: int) -> None: ...


class _PosixLockApi(Protocol):
    LOCK_EX: int
    LOCK_NB: int
    LOCK_UN: int

    def flock(self, file_descriptor: int, operation: int) -> None: ...


class DatabaseFileLock:
    """Lock de archivo compatible con Windows y POSIX."""

    _guard: ClassVar[threading.RLock] = threading.RLock()
    _held: ClassVar[dict[str, tuple[BinaryIO, int, bool]]] = {}

    def __init__(
        self,
        path: Path,
        purpose: str,
        *,
        allow_same_process_reentry: bool = False,
        reject_same_process_reentry: bool = False,
    ) -> None:
        self._path = path
        self._purpose = purpose
        self._allow_reentry = allow_same_process_reentry
        self._reject_reentry = reject_same_process_reentry
        self._key = os.path.normcase(str(path.resolve()))
        self._registered = False

    def __enter__(self) -> DatabaseFileLock:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        if self._path.is_symlink():
            raise DatabaseBusyError(
                f"No se puede {self._purpose}: el archivo de lock no es seguro."
            )
        with self._guard:
            held = self._held.get(self._key)
            if held is not None:
                if self._reject_reentry:
                    raise DatabaseBusyError(
                        f"No se puede {self._purpose}: Tawara está activo en este proceso."
                    )
                handle, users, reentrant = held
                if not self._allow_reentry or not reentrant:
                    raise DatabaseBusyError(
                        f"No se puede {self._purpose}: otra operación de base de datos está activa."
                    )
                self._held[self._key] = (handle, users + 1, reentrant)
                self._registered = True
                return self

            handle = self._path.open("a+b")
            try:
                if os.name == "nt":
                    msvcrt = cast(_WindowsLockApi, importlib.import_module("msvcrt"))

                    handle.seek(0, os.SEEK_END)
                    if handle.tell() == 0:
                        handle.write(b"\0")
                        handle.flush()
                    handle.seek(0)
                    msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
                else:
                    fcntl = cast(_PosixLockApi, importlib.import_module("fcntl"))
                    fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                if os.name != "nt":
                    os.chmod(self._path, 0o600)
            except OSError as exc:
                handle.close()
                raise DatabaseBusyError(
                    f"No se puede {self._purpose}: Tawara u otra operación de base de datos "
                    "está activa."
                ) from exc

            self._held[self._key] = (handle, 1, self._allow_reentry)
            self._registered = True
        return self

    def __exit__(self, exc_type: object, exc: object, traceback: object) -> None:
        if not self._registered:
            return
        with self._guard:
            held = self._held.get(self._key)
            if held is None:
                self._registered = False
                return
            handle, users, reentrant = held
            if users > 1:
                self._held[self._key] = (handle, users - 1, reentrant)
            else:
                del self._held[self._key]
                try:
                    if os.name == "nt":
                        msvcrt = cast(_WindowsLockApi, importlib.import_module("msvcrt"))

                        handle.seek(0)
                        msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
                    else:
                        fcntl = cast(_PosixLockApi, importlib.import_module("fcntl"))
                        fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
                finally:
                    handle.close()
            self._registered = False


def instance_lock_path(db_path: Path) -> Path:
    """Retorna el lock que impide restaurar mientras la aplicación está activa."""
    return Path(f"{db_path}.instance.lock")


def maintenance_lock_path(db_path: Path) -> Path:
    """Retorna el lock que serializa creación, validación, restauración y borrado."""
    return Path(f"{db_path}.maintenance.lock")
