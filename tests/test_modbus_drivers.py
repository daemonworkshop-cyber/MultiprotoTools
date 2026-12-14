from __future__ import annotations

import struct

import pytest

from mbtools.core.errors import (
    ModbusExceptionError,
    ProtocolError,
    ResponseTimeoutError,
)
from mbtools.core.models import RegisterKind
from mbtools.core.transport import Transport
from mbtools.plugins.modbus import codec
from mbtools.plugins.modbus.rtu import ModbusRtuClient
from mbtools.plugins.modbus.tcp import ModbusTcpClient


class FakeTransport(Transport):
    def __init__(self) -> None:
        self.opened = False
        self.written: list[bytes] = []
        self.responses: list[bytes] = []
        self._incoming = bytearray()

    @property
    def is_open(self) -> bool:
        return self.opened

    def open(self) -> None:
        self.opened = True

    def close(self) -> None:
        self.opened = False

    def write(self, data: bytes) -> None:
        self.written.append(data)
        if self.responses:
            self._incoming.extend(self.responses.pop(0))

    def read(self, size: int, timeout: float | None = None) -> bytes:
        if len(self._incoming) < size:
            raise ResponseTimeoutError("таймаут")
        data = bytes(self._incoming[:size])
        del self._incoming[:size]
        return data

    def reset_input_buffer(self) -> None:
        pass


def _rtu_frame(payload: bytes) -> bytes:
    return codec.append_crc(payload)


def test_rtu_read_holding_registers() -> None:
    transport = FakeTransport()
    client = ModbusRtuClient(transport, timeout=0.1, retries=0)
    transport.responses.append(
        _rtu_frame(bytes.fromhex("0103041234ABCD"))
    )
    client.open()
    values = client.read(1, RegisterKind.HOLDING, 0, 2)
    assert values == [0x1234, 0xABCD]
    assert transport.written[0] == codec.append_crc(
        bytes.fromhex("010300000002")
    )


def test_rtu_write_single_register() -> None:
    transport = FakeTransport()
    client = ModbusRtuClient(transport, timeout=0.1, retries=0)
    frame = _rtu_frame(bytes.fromhex("01060001002A"))
    transport.responses.append(frame)
    client.open()
    client.write_register(1, 1, 42)
    assert transport.written[0] == frame


def test_rtu_probe_exception_response() -> None:
    transport = FakeTransport()
    client = ModbusRtuClient(transport, timeout=0.1, retries=0)
    transport.responses.append(_rtu_frame(bytes.fromhex("018302")))
    client.open()
    result = client.probe(1)
    assert result.ok is True
    assert result.exception_code == 2
    assert "адрес" in result.detail.lower()


def test_rtu_bad_crc_is_retried() -> None:
    transport = FakeTransport()
    client = ModbusRtuClient(transport, timeout=0.1, retries=1)
    good = _rtu_frame(bytes.fromhex("0103020007"))
    bad = bytearray(good)
    bad[-1] ^= 0xFF
    transport.responses.extend([bytes(bad), good])
    client.open()
    assert client.read(1, RegisterKind.HOLDING, 0, 1) == [7]
    assert len(transport.written) == 2


def test_rtu_timeout_sets_probe_not_ok() -> None:
    transport = FakeTransport()
    client = ModbusRtuClient(transport, timeout=0.1, retries=0)
    client.open()
    result = client.probe(1)
    assert result.ok is False
    assert "таймаут" in result.detail.lower()


def test_tcp_read_holding_registers() -> None:
    transport = FakeTransport()
    client = ModbusTcpClient(transport, timeout=0.1, retries=0)
    response_pdu = bytes.fromhex("03041234ABCD")
    header = struct.pack(">HHHB", 1, 0, len(response_pdu) + 1, 1)
    transport.responses.append(header + response_pdu)

    client.open()
    values = client.read(1, RegisterKind.HOLDING, 0, 2)
    assert values == [0x1234, 0xABCD]
    assert transport.written[0] == bytes.fromhex(
        "000100000006010300000002"
    )


def test_tcp_wrong_transaction_id() -> None:
    transport = FakeTransport()
    client = ModbusTcpClient(transport, timeout=0.1, retries=0)
    response_pdu = bytes.fromhex("03020005")
    header = struct.pack(">HHHB", 99, 0, len(response_pdu) + 1, 1)
    transport.responses.append(header + response_pdu)
    client.open()
    with pytest.raises(ProtocolError):
        client.read(1, RegisterKind.HOLDING, 0, 1)


def test_tcp_exception_response() -> None:
    transport = FakeTransport()
    client = ModbusTcpClient(transport, timeout=0.1, retries=0)
    response_pdu = bytes.fromhex("8302")
    header = struct.pack(">HHHB", 1, 0, len(response_pdu) + 1, 1)
    transport.responses.append(header + response_pdu)
    client.open()
    with pytest.raises(ModbusExceptionError) as info:
        client.read(1, RegisterKind.HOLDING, 0, 1)
    assert info.value.code == 2
