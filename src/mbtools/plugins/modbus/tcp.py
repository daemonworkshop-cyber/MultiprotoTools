"""Modbus TCP: MBAP-кадры поверх TCP-транспорта."""

from __future__ import annotations

import struct
import time

from mbtools.core.errors import ProtocolError
from mbtools.core.models import TcpConfig
from mbtools.core.tcp_transport import TcpTransport

from .client import ModbusClient


class ModbusTcpClient(ModbusClient):
    """Клиент Modbus TCP с общим MBAP-заголовком."""

    def __init__(
        self,
        transport: TcpTransport,
        *,
        timeout: float = 1.0,
        retries: int = 1,
    ) -> None:
        super().__init__(transport, timeout=timeout, retries=retries)
        self._transaction_id = 0

    @classmethod
    def from_config(cls, config: TcpConfig) -> "ModbusTcpClient":
        transport = TcpTransport(config.host, config.port, config.timeout)
        return cls(
            transport,
            timeout=config.timeout,
            retries=config.retries,
        )

    def _next_transaction_id(self) -> int:
        self._transaction_id = (self._transaction_id + 1) & 0xFFFF
        if self._transaction_id == 0:
            self._transaction_id = 1
        return self._transaction_id

    def _send_receive(self, unit_id: int, pdu: bytes, timeout: float) -> bytes:
        tid = self._next_transaction_id()
        header = struct.pack(">HHHB", tid, 0, len(pdu) + 1, unit_id)
        transport = self._transport
        transport.reset_input_buffer()
        transport.write(header + pdu)

        deadline = time.monotonic() + timeout
        resp_header = transport.read(
            7, max(0.001, deadline - time.monotonic())
        )
        resp_tid, protocol_id, resp_length, _unit = struct.unpack(
            ">HHHB", resp_header
        )
        if resp_tid != tid:
            raise ProtocolError(
                f"Идентификатор транзакции в ответе ({resp_tid}) "
                f"не совпадает с запросом ({tid})"
            )
        if protocol_id != 0:
            raise ProtocolError(
                f"Неверный идентификатор протокола MBAP: {protocol_id}"
            )
        if resp_length < 2 or resp_length > 260:
            raise ProtocolError(f"Некорректная длина MBAP: {resp_length}")
        return transport.read(
            resp_length - 1, max(0.001, deadline - time.monotonic())
        )
