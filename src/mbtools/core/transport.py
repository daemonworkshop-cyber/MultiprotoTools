"""Абстракция канала связи (COM-порт, TCP-сокет)."""

from __future__ import annotations

from abc import ABC, abstractmethod


class Transport(ABC):
    """Байтовый канал связи с устройством."""

    @abstractmethod
    def open(self) -> None:
        """Открыть канал."""

    @abstractmethod
    def close(self) -> None:
        """Закрыть канал."""

    @property
    @abstractmethod
    def is_open(self) -> bool:
        """Открыт ли канал в данный момент."""

    @abstractmethod
    def write(self, data: bytes) -> None:
        """Записать байты в канал."""

    @abstractmethod
    def read(self, size: int, timeout: float | None = None) -> bytes:
        """Прочитать ровно size байт или выбросить ResponseTimeoutError."""

    @abstractmethod
    def reset_input_buffer(self) -> None:
        """Очистить буфер входящих данных."""

    def __enter__(self) -> "Transport":
        self.open()
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self.close()
