from __future__ import annotations

from pathlib import Path

import pytest

from mbtools.core.errors import ModbusExceptionError, ResponseTimeoutError
from mbtools.core.models import (
    ByteOrder,
    RegisterDef,
    RegisterKind,
    RegisterType,
)
from mbtools.plugins.modbus.poller import (
    load_register_profile,
    poll_loop,
    poll_once,
    save_register_profile,
)


class FakeReadClient:
    def __init__(self, data, raises=None) -> None:
        self.data = data
        self.raises = raises or {}
        self.is_open = True
        self.open_calls = 0
        self.close_calls = 0

    def open(self) -> None:
        self.is_open = True
        self.open_calls += 1

    def close(self) -> None:
        self.is_open = False
        self.close_calls += 1

    def read(self, unit_id, kind, address, count, *, timeout=None):
        key = (kind.value, address)
        if key in self.raises:
            raise self.raises[key]
        return self.data[key]


def test_poll_once_decodes_registers() -> None:
    registers = [
        RegisterDef(
            "Температура",
            0,
            RegisterType.FLOAT32,
            RegisterKind.HOLDING,
            ByteOrder.ABCD,
        ),
        RegisterDef(
            "Счётчик",
            10,
            RegisterType.UINT32,
            RegisterKind.HOLDING,
            ByteOrder.CDAB,
        ),
        RegisterDef(
            "Напряжение",
            2,
            RegisterType.UINT16,
            RegisterKind.HOLDING,
            scale=0.1,
            unit="В",
        ),
    ]
    client = FakeReadClient(
        {
            ("holding", 0): [0x3FC0, 0x0000],
            ("holding", 10): [0x0000, 0x0001],
            ("holding", 2): [230],
        }
    )

    snapshot = poll_once(client, 1, registers)

    assert snapshot.error == ""
    assert [item.ok for item in snapshot.items] == [True, True, True]
    assert snapshot.items[0].value == pytest.approx(1.5)
    assert snapshot.items[1].value == 0x00010000
    assert snapshot.items[2].text == "23"
    assert snapshot.items[2].raw == (230,)


def test_poll_once_continues_after_modbus_exception() -> None:
    registers = [
        RegisterDef("Плохой", 0),
        RegisterDef("Хороший", 1),
    ]
    client = FakeReadClient(
        {("holding", 1): [7]},
        raises={
            ("holding", 0): ModbusExceptionError(
                2, "Недопустимый адрес данных"
            )
        },
    )
    snapshot = poll_once(client, 1, registers)
    assert snapshot.error == ""
    assert snapshot.items[0].ok is False
    assert "Исключение Modbus" in snapshot.items[0].error
    assert snapshot.items[1].ok is True
    assert snapshot.items[1].text == "7"


def test_poll_once_stops_on_transport_error() -> None:
    registers = [
        RegisterDef("Первый", 0),
        RegisterDef("Второй", 1),
    ]
    client = FakeReadClient(
        {},
        raises={("holding", 0): ResponseTimeoutError("нет ответа")},
    )
    snapshot = poll_once(client, 1, registers)
    assert snapshot.error == "нет ответа"
    assert len(snapshot.items) == 1
    assert snapshot.items[0].ok is False


def test_poll_loop_publishes_and_closes() -> None:
    registers = [RegisterDef("R", 0)]
    client = FakeReadClient({("holding", 0): [123]})
    snapshots = []

    def on_snapshot(snapshot) -> None:
        snapshots.append(snapshot)

    poll_loop(
        client,
        1,
        registers,
        50,
        on_snapshot=on_snapshot,
        is_cancelled=lambda: len(snapshots) >= 2,
    )

    assert len(snapshots) == 2
    assert snapshots[0].items[0].text == "123"
    assert client.close_calls >= 1
    assert client.is_open is False


def test_register_profile_roundtrip(tmp_path: Path) -> None:
    registers = [
        RegisterDef(
            "Температура",
            10,
            RegisterType.FLOAT32,
            RegisterKind.INPUT,
            ByteOrder.CDAB,
            scale=0.5,
            unit="°C",
        ),
        RegisterDef(
            "Байты",
            20,
            RegisterType.BYTES,
            RegisterKind.HOLDING,
            ByteOrder.ABCD,
            count=3,
        ),
    ]
    path = tmp_path / "profile.json"
    save_register_profile(path, 5, registers)
    unit_id, loaded = load_register_profile(path)

    assert unit_id == 5
    assert loaded == registers
