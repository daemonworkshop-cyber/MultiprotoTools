"""Опрос карты регистров Modbus, форматирование и профили."""

from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from mbtools.core.errors import (
    ModbusExceptionError,
    ProtocolError,
    TransportError,
)
from mbtools.core.models import (
    ByteOrder,
    RegisterDef,
    RegisterKind,
    RegisterType,
)

from . import codec
from .client import ModbusClient


@dataclass(frozen=True)
class PollValue:
    name: str
    address: int
    ok: bool
    raw: tuple[int, ...] = ()
    value: object = None
    text: str = ""
    error: str = ""


@dataclass
class PollSnapshot:
    timestamp: float
    unit_id: int
    items: list[PollValue] = field(default_factory=list)
    error: str = ""


def format_register_value(definition: RegisterDef, value: object) -> str:
    if isinstance(value, (bytes, bytearray)):
        return value.hex(" ").upper()
    if isinstance(value, float):
        return f"{value * definition.scale:.7g}"
    if isinstance(value, int):
        if definition.scale == 1.0:
            return str(value)
        scaled = value * definition.scale
        return f"{scaled:.6f}".rstrip("0").rstrip(".")
    return str(value)


def poll_once(
    client: ModbusClient,
    unit_id: int,
    registers: list[RegisterDef],
    *,
    timeout: float | None = None,
) -> PollSnapshot:
    snapshot = PollSnapshot(timestamp=time.time(), unit_id=unit_id)
    if not client.is_open:
        try:
            client.open()
        except Exception as exc:  # noqa: BLE001
            snapshot.error = str(exc) or type(exc).__name__
            return snapshot

    for definition in registers:
        words = codec.register_words(definition)
        try:
            raw = client.read(
                unit_id,
                definition.kind,
                definition.address,
                words,
                timeout=timeout,
            )
            value = codec.decode_registers(
                raw, definition.type, definition.byte_order
            )
            text = format_register_value(definition, value)
            snapshot.items.append(
                PollValue(
                    name=definition.name,
                    address=definition.address,
                    ok=True,
                    raw=tuple(raw),
                    value=value,
                    text=text,
                )
            )
        except ModbusExceptionError as exc:
            snapshot.items.append(
                PollValue(
                    name=definition.name,
                    address=definition.address,
                    ok=False,
                    error=str(exc),
                )
            )
        except (TransportError, ProtocolError, ValueError) as exc:
            snapshot.error = str(exc) or type(exc).__name__
            snapshot.items.append(
                PollValue(
                    name=definition.name,
                    address=definition.address,
                    ok=False,
                    error=snapshot.error,
                )
            )
            break
    return snapshot


def _sleep_until(deadline: float, is_cancelled: Callable[[], bool]) -> None:
    while not is_cancelled():
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return
        time.sleep(min(remaining, 0.05))


def poll_loop(
    client: ModbusClient,
    unit_id: int,
    registers: list[RegisterDef],
    interval_ms: int,
    *,
    on_snapshot: Callable[[PollSnapshot], None],
    is_cancelled: Callable[[], bool],
    timeout: float | None = None,
) -> None:
    """Циклический опрос до отмены; при обрыве переоткрывает соединение."""
    interval = max(0.05, interval_ms / 1000.0)
    try:
        while not is_cancelled():
            cycle_start = time.monotonic()
            snapshot = poll_once(
                client, unit_id, registers, timeout=timeout
            )
            if snapshot.error:
                try:
                    client.close()
                except Exception:  # noqa: BLE001
                    pass
            on_snapshot(snapshot)
            _sleep_until(cycle_start + interval, is_cancelled)
    finally:
        client.close()


def register_to_dict(definition: RegisterDef) -> dict[str, object]:
    return {
        "name": definition.name,
        "address": definition.address,
        "type": definition.type.value,
        "kind": definition.kind.value,
        "byte_order": definition.byte_order.value,
        "scale": definition.scale,
        "unit": definition.unit,
        "count": definition.count,
    }


def register_from_dict(data: dict[str, object]) -> RegisterDef:
    return RegisterDef(
        name=str(data.get("name", "")),
        address=int(data["address"]),
        type=RegisterType(str(data.get("type", RegisterType.UINT16.value))),
        kind=RegisterKind(
            str(data.get("kind", RegisterKind.HOLDING.value))
        ),
        byte_order=ByteOrder(
            str(data.get("byte_order", ByteOrder.ABCD.value))
        ),
        scale=float(data.get("scale", 1.0)),
        unit=str(data.get("unit", "")),
        count=int(data.get("count", 1)),
    )


def save_register_profile(
    path: Path, unit_id: int, registers: list[RegisterDef]
) -> None:
    payload = {
        "version": 1,
        "unit_id": unit_id,
        "registers": [register_to_dict(item) for item in registers],
    }
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
    )


def load_register_profile(path: Path) -> tuple[int, list[RegisterDef]]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    unit_id = int(payload.get("unit_id", 1))
    registers = [
        register_from_dict(item) for item in payload.get("registers", [])
    ]
    return unit_id, registers
