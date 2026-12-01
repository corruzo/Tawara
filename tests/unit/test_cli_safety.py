"""Safety checks for administrative CLI operations."""

from tawar.config import Config
from tawar.infrastructure.db.locks import (
    DatabaseBusyError,
    DatabaseFileLock,
    instance_lock_path,
)
from tawar.interfaces import cli


def test_owner_password_reset_is_refused_while_server_is_running(
    test_config: Config,
    monkeypatch,
) -> None:
    monkeypatch.setattr(cli, "load_config", lambda: test_config)

    with DatabaseFileLock(
        instance_lock_path(test_config.db_path),
        "start test server",
        allow_same_process_reentry=True,
    ):
        try:
            cli.reset_owner_password()
        except DatabaseBusyError:
            pass
        else:
            raise AssertionError("Credential reset must require a stopped server.")
