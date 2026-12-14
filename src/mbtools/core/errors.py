"""Единая модель ошибок приложения."""

from __future__ import annotations


class MbtoolsError(Exception):
    """Базовая ошибка MB Tools."""


class TransportError(MbtoolsError):
    """Ошибка открытия или обмена данными по каналу связи."""


class PortClosedError(TransportError):
    """Порт или соединение закрыто."""


class ResponseTimeoutError(TransportError):
    """Устройство не ответило за отведённое время."""


class ProtocolError(MbtoolsError):
    """Ошибка разбора или формирования кадра протокола."""


class ChecksumError(ProtocolError):
    """Неверная контрольная сумма ответа."""


class ModbusExceptionError(ProtocolError):
    """Устройство вернуло код исключения Modbus."""

    def __init__(self, code: int, name: str = "") -> None:
        self.code = code
        self.name = name
        text = f"Исключение Modbus, код {code}"
        if name:
            text += f" ({name})"
        super().__init__(text)


class PluginError(MbtoolsError):
    """Ошибка загрузки или проверки плагина."""
