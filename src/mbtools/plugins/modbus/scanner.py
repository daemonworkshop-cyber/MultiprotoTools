"""Сканирование адресов устройств Modbus (unit id)."""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Callable

from mbtools.core.models import ScanConfig

from .client import ModbusClient


@dataclass(frozen=True)
class ScanResult:
    unit_id: int
    ok: bool
    elapsed_ms: float = 0.0
    exception_code: int | None = None
    detail: str = ""


def scan_units(
    client: ModbusClient,
    config: ScanConfig,
    *,
    progress: Callable[[int, int, str], None] | None = None,
    is_cancelled: Callable[[], bool] | None = None,
) -> list[ScanResult]:
    """Перебрать адреса из config и вернуть результаты проверки."""
    if not 1 <= config.unit_start <= 247 or not 1 <= config.unit_end <= 247:
        raise ValueError("Диапазон адресов должен быть в пределах 1..247")
    if config.unit_end < config.unit_start:
        raise ValueError("Конец диапазона меньше начала")

    results: list[ScanResult] = []
    total = config.unit_end - config.unit_start + 1
    opened_here = False
    if not client.is_open:
        client.open()
        opened_here = True

    try:
        for index, unit_id in enumerate(
            range(config.unit_start, config.unit_end + 1), start=1
        ):
            if is_cancelled is not None and is_cancelled():
                break
            started = time.perf_counter()
            probe = client.probe(
                unit_id,
                kind=config.kind,
                address=config.address,
                count=config.count,
                timeout=config.timeout,
            )
            elapsed = probe.elapsed_ms
            if elapsed is None:
                elapsed = (time.perf_counter() - started) * 1000.0
            result = ScanResult(
                unit_id=unit_id,
                ok=probe.ok,
                elapsed_ms=elapsed,
                exception_code=probe.exception_code,
                detail=probe.detail,
            )
            results.append(result)
            if progress is not None:
                if result.ok and result.exception_code is not None:
                    status = f"Адрес {unit_id}: исключение {result.exception_code}"
                elif result.ok:
                    status = f"Адрес {unit_id}: ответ получен"
                else:
                    status = f"Адрес {unit_id}: нет ответа"
                progress(index, total, status)
    finally:
        if opened_here:
            client.close()
    return results
