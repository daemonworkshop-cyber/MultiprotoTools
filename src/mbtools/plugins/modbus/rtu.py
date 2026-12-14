"""Modbus RTU поверх последовательного транспорта."""

from __future__ import annotations

import time

from mbtools.core.errors import (
    ChecksumError,
    ProtocolError,
    ResponseTimeoutError,
)
from mbtools.core.models import SerialConfig
from mbtools.core.serial_transport import SerialTransport

from . import codec
from .client import ModbusClient


class ModbusRtuClient(ModbusClient):
    """Клиент Modbus RTU: адрес, PDU и CRC16 в одном кадре."""

    def __init__(
        self,
        transport: SerialTransport,
        *,
        timeout: float = 0.5,
        retries: int = 1,
        inter_frame_delay: float = 0.01,
    ) -> None:
        super().__init__(transport, timeout=timeout, retries=retries)
        self._inter_frame_delay = max(0.0, inter_frame_delay)

    @classmethod
    def from_config(cls, config: SerialConfig) -> "ModbusRtuClient":
        transport = SerialTransport(config)
        return cls(
            transport,
            timeout=config.timeout,
            retries=config.retries,
            inter_frame_delay=config.inter_frame_delay,
        )

    def _send_receive(self, unit_id: int, pdu: bytes, timeout: float) -> bytes:
        request = codec.append_crc(bytes([unit_id]) + pdu)
        transport = self._transport
        transport.reset_input_buffer()
        transport.write(request)
        deadline = time.monotonic() + timeout
        try:
            return self._read_frame(unit_id, deadline)
        finally:
            if self._inter_frame_delay:
                time.sleep(self._inter_frame_delay)

    def _read_exact(self, size: int, deadline: float) -> bytes:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise ResponseTimeoutError("Таймаут ответа Modbus RTU")
        return self._transport.read(size, remaining)

    def _read_frame(self, unit_id: int, deadline: float) -> bytes:
        header = self._read_exact(2, deadline)
        resp_unit = header[0]
        resp_fc = header[1]
        if resp_unit != unit_id:
            raise ProtocolError(
                f"Ответ от адреса {resp_unit}, ожидался адрес {unit_id}"
            )
        if resp_fc & 0x80:
            tail = self._read_exact(3, deadline)
            raw = header + tail
        elif resp_fc in (0x01, 0x02, 0x03, 0x04):
            count_byte = self._read_exact(1, deadline)
            byte_count = count_byte[0]
            rest = self._read_exact(byte_count + 2, deadline)
            raw = header + count_byte + rest
        elif resp_fc in (0x05, 0x06, 0x0F, 0x10):
            rest = self._read_exact(6, deadline)
            raw = header + rest
        else:
            raise ProtocolError(
                f"Неизвестный код функции в ответе: 0x{resp_fc:02X}"
            )
        if not codec.verify_crc(raw):
            raise ChecksumError("Неверная CRC в ответе Modbus RTU")
        return raw[1:-2]
