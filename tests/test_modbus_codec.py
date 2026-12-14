from __future__ import annotations

import pytest

from mbtools.core.models import (
    ByteOrder,
    RegisterDef,
    RegisterKind,
    RegisterType,
)
from mbtools.plugins.modbus import codec


def test_crc16_known_vector() -> None:
    request = bytes.fromhex("01030000000A")
    assert codec.crc16_modbus(request) == 0xCDC5
    assert codec.append_crc(request) == bytes.fromhex("01030000000AC5CD")
    assert codec.verify_crc(bytes.fromhex("01030000000AC5CD"))
    assert not codec.verify_crc(bytes.fromhex("01030000000AC5CE"))


def test_build_and_parse_read_registers() -> None:
    pdu = codec.build_read_request(RegisterKind.HOLDING, 0, 2)
    assert pdu == bytes.fromhex("0300000002")
    response = bytes.fromhex("03041234ABCD")
    assert codec.parse_read_response(RegisterKind.HOLDING, response, 2) == [
        0x1234,
        0xABCD,
    ]


def test_parse_read_coils() -> None:
    response = bytes.fromhex("01020502")
    assert codec.parse_read_response(RegisterKind.COIL, response, 10) == [
        1,
        0,
        1,
        0,
        0,
        0,
        0,
        0,
        0,
        1,
    ]


def test_parse_read_response_rejects_bad_length() -> None:
    with pytest.raises(Exception):
        codec.parse_read_response(
            RegisterKind.HOLDING, bytes.fromhex("03021234"), 2
        )


def test_build_write_requests_and_echo_check() -> None:
    pdu = codec.build_write_single_register(1, 42)
    assert pdu == bytes.fromhex("060001002A")
    codec.parse_write_response(pdu, pdu)
    with pytest.raises(Exception):
        codec.parse_write_response(pdu, bytes.fromhex("060001002B"))

    coil = codec.build_write_single_coil(5, True)
    assert coil == bytes.fromhex("050005FF00")
    codec.parse_write_response(coil, coil)


def test_decode_simple_types() -> None:
    assert codec.decode_registers([0xFFFF], RegisterType.UINT16) == 65535
    assert codec.decode_registers([0xFFFF], RegisterType.INT16) == -1
    assert codec.decode_registers([230], RegisterType.UINT16) == 230


@pytest.mark.parametrize(
    "registers,order",
    [
        ([0x3FC0, 0x0000], ByteOrder.ABCD),
        ([0x0000, 0x3FC0], ByteOrder.CDAB),
        ([0xC03F, 0x0000], ByteOrder.BADC),
        ([0x0000, 0xC03F], ByteOrder.DCBA),
    ],
)
def test_decode_float32_byte_orders(
    registers: list[int], order: ByteOrder
) -> None:
    value = codec.decode_registers(registers, RegisterType.FLOAT32, order)
    assert value == pytest.approx(1.5)


def test_decode_uint32_and_bytes() -> None:
    assert (
        codec.decode_registers(
            [0x0001, 0x0002], RegisterType.UINT32, ByteOrder.ABCD
        )
        == 0x00010002
    )
    assert (
        codec.decode_registers(
            [0x0001, 0x0002], RegisterType.UINT32, ByteOrder.CDAB
        )
        == 0x00020001
    )
    assert (
        codec.decode_registers(
            [0x1234, 0xABCD], RegisterType.BYTES, ByteOrder.ABCD
        )
        == bytes.fromhex("1234ABCD")
    )


def test_register_words() -> None:
    assert codec.register_words(RegisterDef("a", 0, RegisterType.UINT16)) == 1
    assert codec.register_words(RegisterDef("a", 0, RegisterType.FLOAT32)) == 2
    assert codec.register_words(RegisterDef("a", 0, RegisterType.FLOAT64)) == 4
    assert (
        codec.register_words(
            RegisterDef("a", 0, RegisterType.BYTES, count=3)
        )
        == 3
    )
