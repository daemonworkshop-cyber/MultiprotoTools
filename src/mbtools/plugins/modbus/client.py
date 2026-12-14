"""Общий клиент Modbus поверх абстракции Transport."""

from __future__ import annotations

import threading
import time
from abc import abstractmethod

from mbtools.core.driver import ProbeResult, ProtocolDriver
from mbtools.core.errors import (
    ChecksumError,
    ModbusExceptionError,
    PortClosedError,
    ProtocolError,
    ResponseTimeoutError,
    TransportError,
)
from mbtools.core.models import RegisterKind
from mbtools.core.transport import Transport

from . import codec


class ModbusClient(ProtocolDriver):
    """Общие операции Modbus: чтение, запись, проверка устройства."""

    def __init__(
        self,
        transport: Transport,
        *,
        timeout: float = 1.0,
        retries: int = 1,
    ) -> None:
        self._transport = transport
        self._timeout = timeout
        self._retries = max(0, int(retries))
        self._lock = threading.RLock()

    @property
    def is_open(self) -> bool:
        return self._transport.is_open

    def open(self) -> None:
        with self._lock:
            if not self._transport.is_open:
                self._transport.open()

    def close(self) -> None:
        with self._lock:
            self._transport.close()

    def read(
        self,
        unit_id: int,
        kind: RegisterKind,
        address: int,
        count: int,
        *,
        timeout: float | None = None,
    ) -> list[int]:
        self._validate_unit(unit_id)
        pdu = codec.build_read_request(kind, address, count)
        response = self._transact(unit_id, pdu, timeout)
        return codec.parse_read_response(kind, response, count)

    def write_register(
        self,
        unit_id: int,
        address: int,
        value: int,
        *,
        timeout: float | None = None,
    ) -> None:
        self._validate_unit(unit_id)
        pdu = codec.build_write_single_register(address, value)
        response = self._transact(unit_id, pdu, timeout)
        codec.parse_write_response(pdu, response)

    def write_coil(
        self,
        unit_id: int,
        address: int,
        value: bool,
        *,
        timeout: float | None = None,
    ) -> None:
        self._validate_unit(unit_id)
        pdu = codec.build_write_single_coil(address, value)
        response = self._transact(unit_id, pdu, timeout)
        codec.parse_write_response(pdu, response)

    def probe(
        self,
        unit_id: int,
        *,
        kind: RegisterKind = RegisterKind.HOLDING,
        address: int = 0,
        count: int = 1,
        timeout: float | None = None,
    ) -> ProbeResult:
        started = time.perf_counter()
        try:
            self.read(unit_id, kind, address, count, timeout=timeout)
        except ModbusExceptionError as exc:
            return ProbeResult(
                unit_id=unit_id,
                ok=True,
                elapsed_ms=(time.perf_counter() - started) * 1000.0,
                exception_code=exc.code,
                detail=str(exc),
            )
        except Exception as exc:  # noqa: BLE001 — результат проверки, не падение
            return ProbeResult(
                unit_id=unit_id,
                ok=False,
                elapsed_ms=(time.perf_counter() - started) * 1000.0,
                exception_code=None,
                detail=str(exc) or type(exc).__name__,
            )
        return ProbeResult(
            unit_id=unit_id,
            ok=True,
            elapsed_ms=(time.perf_counter() - started) * 1000.0,
            exception_code=None,
            detail="Ответ получен",
        )

    @staticmethod
    def _validate_unit(unit_id: int) -> None:
        if not 1 <= unit_id <= 247:
            raise ValueError(f"Адрес устройства вне диапазона 1..247: {unit_id}")

    def _transact(
        self, unit_id: int, pdu: bytes, timeout: float | None
    ) -> bytes:
        with self._lock:
            if not self._transport.is_open:
                raise PortClosedError("Соединение не открыто")
            wait = self._timeout if timeout is None else timeout
            attempts = self._retries + 1
            last_error: Exception | None = None
            for attempt in range(attempts):
                try:
                    response = self._send_receive(unit_id, pdu, wait)
                    return self._check_response(pdu, response)
                except ModbusExceptionError:
                    raise
                except (
                    ResponseTimeoutError,
                    ChecksumError,
                    TransportError,
                    ProtocolError,
                ) as exc:
                    last_error = exc
                    if attempt + 1 < attempts:
                        time.sleep(0.05)
            if last_error is not None:
                raise last_error
            raise ProtocolError("Не удалось выполнить запрос Modbus")

    @staticmethod
    def _check_response(pdu: bytes, response: bytes) -> bytes:
        if not response:
            raise ProtocolError("Пустой ответ Modbus")
        fc = pdu[0]
        if response[0] == (fc | 0x80):
            code = response[1] if len(response) > 1 else 0
            name = codec.EXCEPTION_NAMES.get(code, "Неизвестное исключение")
            raise ModbusExceptionError(code, name)
        if response[0] != fc:
            raise ProtocolError(
                f"Неожиданный код функции в ответе: 0x{response[0]:02X} "
                f"(ожидался 0x{fc:02X})"
            )
        return response

    @abstractmethod
    def _send_receive(self, unit_id: int, pdu: bytes, timeout: float) -> bytes:
        """Отправить PDU и вернуть PDU ответа (без проверки исключения)."""
