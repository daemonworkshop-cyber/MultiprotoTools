from __future__ import annotations

import pytest

from mbtools.core.driver import ProbeResult
from mbtools.core.models import ScanConfig
from mbtools.plugins.modbus.scanner import scan_units


class StubClient:
    def __init__(self, respond: dict[int, ProbeResult]) -> None:
        self.respond = respond
        self.is_open = False
        self.open_calls = 0
        self.close_calls = 0

    def open(self) -> None:
        self.is_open = True
        self.open_calls += 1

    def close(self) -> None:
        self.is_open = False
        self.close_calls += 1

    def probe(self, unit_id, *, kind=None, address=0, count=1, timeout=None):
        if unit_id in self.respond:
            return self.respond[unit_id]
        return ProbeResult(
            unit_id=unit_id, ok=False, elapsed_ms=12.0, detail="Таймаут"
        )


def test_scan_finds_devices_and_exceptions() -> None:
    client = StubClient(
        {
            2: ProbeResult(2, True, 5.0, None, "Ответ получен"),
            4: ProbeResult(4, True, 6.0, 2, "Исключение Modbus, код 2"),
        }
    )
    config = ScanConfig(unit_start=1, unit_end=5, timeout=0.1)
    progress_calls: list[tuple[int, int, str]] = []

    results = scan_units(
        client,
        config,
        progress=lambda c, t, text: progress_calls.append((c, t, text)),
    )

    assert [r.unit_id for r in results] == [1, 2, 3, 4, 5]
    found = [r.unit_id for r in results if r.ok]
    assert found == [2, 4]
    exception = next(r for r in results if r.unit_id == 4)
    assert exception.exception_code == 2
    assert len(progress_calls) == 5
    assert progress_calls[-1][:2] == (5, 5)
    assert client.open_calls == 1
    assert client.close_calls == 1
    assert client.is_open is False


def test_scan_can_be_cancelled() -> None:
    client = StubClient(
        {
            1: ProbeResult(1, True, 1.0, None, "ok"),
            2: ProbeResult(2, True, 1.0, None, "ok"),
            3: ProbeResult(3, True, 1.0, None, "ok"),
        }
    )
    config = ScanConfig(unit_start=1, unit_end=10)
    completed: list[int] = []

    def on_progress(current: int, total: int, text: str) -> None:
        completed.append(current)

    results = scan_units(
        client,
        config,
        progress=on_progress,
        is_cancelled=lambda: len(completed) >= 2,
    )

    assert [r.unit_id for r in results] == [1, 2]
    assert client.close_calls == 1


def test_scan_rejects_invalid_range() -> None:
    client = StubClient({})
    with pytest.raises(ValueError):
        scan_units(client, ScanConfig(unit_start=5, unit_end=1))
    with pytest.raises(ValueError):
        scan_units(client, ScanConfig(unit_start=1, unit_end=300))
