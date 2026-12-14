"""Транспорт COM-порта на базе pyserial."""

from __future__ import annotations

import time

import serial
from serial.tools import list_ports

from .errors import PortClosedError, ResponseTimeoutError, TransportError
from .models import Parity, SerialConfig
from .transport import Transport

_PARITY_MAP = {
    Parity.NONE: serial.PARITY_NONE,
    Parity.EVEN: serial.PARITY_EVEN,
    Parity.ODD: serial.PARITY_ODD,
}


class PortInfo:
    """Краткая информация о COM-порте."""

    def __init__(self, device: str, description: str) -> None:
        self.device = device
        self.description = description

    def __repr__(self) -> str:
        return f"PortInfo({self.device!r}, {self.description!r})"


def list_serial_ports() -> list[PortInfo]:
    """Список доступных COM-портов."""
    ports = []
    for port in sorted(list_ports.comports(), key=lambda p: p.device):
        ports.append(PortInfo(port.device, port.description or ""))
    return ports


class SerialTransport(Transport):
    """Обмен байтами через COM-порт (RS485/RS232)."""

    def __init__(self, config: SerialConfig) -> None:
        self.config = config
        self._serial: serial.Serial | None = None

    @property
    def is_open(self) -> bool:
        return self._serial is not None and self._serial.is_open

    def open(self) -> None:
        if self.is_open:
            return
        if not self.config.port:
            raise TransportError("Не выбран COM-порт")
        try:
            self._serial = serial.Serial(
                port=self.config.port,
                baudrate=self.config.baudrate,
                bytesize=self.config.bytesize,
                parity=_PARITY_MAP[self.config.parity],
                stopbits=self.config.stopbits,
                timeout=self.config.timeout,
                write_timeout=self.config.timeout,
            )
        except (serial.SerialException, OSError, ValueError) as exc:
            self._serial = None
            raise TransportError(
                f"Не удалось открыть порт {self.config.port}: {exc}"
            ) from exc

    def close(self) -> None:
        ser = self._serial
        self._serial = None
        if ser is not None:
            try:
                ser.close()
            except Exception:  # noqa: BLE001 — закрытие не должно падать
                pass

    def write(self, data: bytes) -> None:
        ser = self._serial
        if ser is None or not ser.is_open:
            raise PortClosedError("COM-порт не открыт")
        try:
            written = ser.write(data)
            ser.flush()
        except serial.SerialException as exc:
            raise TransportError(
                f"Ошибка записи в {self.config.port}: {exc}"
            ) from exc
        if written != len(data):
            raise TransportError(
                f"Записано {written} из {len(data)} байт в {self.config.port}"
            )

    def read(self, size: int, timeout: float | None = None) -> bytes:
        ser = self._serial
        if ser is None or not ser.is_open:
            raise PortClosedError("COM-порт не открыт")
        wait = self.config.timeout if timeout is None else timeout
        deadline = time.monotonic() + max(0.0, wait)
        buffer = bytearray()
        while len(buffer) < size:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise ResponseTimeoutError(
                    f"Таймаут чтения из {self.config.port}: "
                    f"получено {len(buffer)} из {size} байт"
                )
            try:
                ser.timeout = remaining
                chunk = ser.read(size - len(buffer))
            except serial.SerialException as exc:
                raise TransportError(
                    f"Ошибка чтения из {self.config.port}: {exc}"
                ) from exc
            if chunk:
                buffer.extend(chunk)
        return bytes(buffer)

    def reset_input_buffer(self) -> None:
        ser = self._serial
        if ser is None or not ser.is_open:
            return
        try:
            ser.reset_input_buffer()
        except serial.SerialException:
            pass
