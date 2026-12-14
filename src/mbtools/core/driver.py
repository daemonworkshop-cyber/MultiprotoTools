"""Абстракция драйвера протокола."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass


@dataclass(frozen=True)
class ProbeResult:
    """Результат проверки устройства по адресу (unit id).

    ok=True означает, что устройство ответило корректным кадром Modbus
    (в том числе ответом-исключением, код которого указан в exception_code).
    """

    unit_id: int
    ok: bool
    elapsed_ms: float | None = None
    exception_code: int | None = None
    detail: str = ""


class ProtocolDriver(ABC):
    """Протокол поверх транспорта."""

    @abstractmethod
    def open(self) -> None:
        """Открыть соединение."""

    @abstractmethod
    def close(self) -> None:
        """Закрыть соединение."""

    @abstractmethod
    def probe(self, unit_id: int) -> ProbeResult:
        """Проверить доступность устройства с указанным адресом."""
