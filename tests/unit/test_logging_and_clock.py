"""Pruebas unitarias del filtro de logging y reloj."""

from datetime import UTC, datetime

from tawar.infrastructure.clock import FakeClock
from tawar.infrastructure.logging import SensitiveDataFilter


def test_sensitive_data_filter_masks_json_and_params() -> None:
    f = SensitiveDataFilter()
    msg = 'Login attempt with pin="1234" and password="secretPassword" and token="abc"'
    masked = f.mask_sensitive(msg)
    assert "1234" not in masked
    assert "secretPassword" not in masked
    assert "abc" not in masked
    assert "[PROTEGIDO]" in masked


def test_clock_utc_and_local() -> None:
    fake = FakeClock(datetime(2026, 11, 23, 16, 0, 0, tzinfo=UTC))
    local_str = fake.to_local_string(fake.now_utc(), "America/Caracas")
    # UTC 16:00 son las 12:00 en Caracas (-04:00)
    assert "12:00:00" in local_str
