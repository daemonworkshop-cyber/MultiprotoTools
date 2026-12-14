"""Кодеки Modbus: CRC16, PDU-запросы/ответы, декодирование регистров."""

from __future__ import annotations

import struct

from mbtools.core.errors import ProtocolError
from mbtools.core.models import (
    ByteOrder,
    RegisterDef,
    RegisterKind,
    RegisterType,
)

EXCEPTION_NAMES: dict[int, str] = {
    1: "Недопустимая функция",
    2: "Недопустимый адрес данных",
    3: "Недопустимое значение данных",
    4: "Отказ устройства",
    5: "Запрос принят (подтверждение)",
    6: "Устройство занято",
    8: "Ошибка чётности памяти",
    10: "Шлюз: путь недоступен",
    11: "Шлюз: целевое устройство не отвечает",
}

READ_FC: dict[RegisterKind, int] = {
    RegisterKind.HOLDING: 0x03,
    RegisterKind.INPUT: 0x04,
    RegisterKind.COIL: 0x01,
    RegisterKind.DISCRETE: 0x02,
}

BIT_KINDS = {RegisterKind.COIL, RegisterKind.DISCRETE}


def crc16_modbus(data: bytes) -> int:
    """Контрольная сумма CRC-16/Modbus."""
    crc = 0xFFFF
    for byte in data:
        crc ^= byte
        for _ in range(8):
            if crc & 0x01:
                crc = (crc >> 1) ^ 0xA001
            else:
                crc >>= 1
    return crc & 0xFFFF


def append_crc(data: bytes) -> bytes:
    return data + crc16_modbus(data).to_bytes(2, "little")


def verify_crc(frame: bytes) -> bool:
    if len(frame) < 3:
        return False
    expected = int.from_bytes(frame[-2:], "little")
    return crc16_modbus(frame[:-2]) == expected


def build_read_request(kind: RegisterKind, address: int, count: int) -> bytes:
    if not 0 <= address <= 0xFFFF:
        raise ValueError(f"Адрес вне диапазона 0..65535: {address}")
    if count < 1:
        raise ValueError("Количество должно быть больше нуля")
    if address + count - 1 > 0xFFFF:
        raise ValueError("Адрес и количество выходят за предел 65535")
    if kind in BIT_KINDS:
        if count > 2000:
            raise ValueError("За один запрос можно прочитать не более 2000 бит")
    elif count > 125:
        raise ValueError("За один запрос можно прочитать не более 125 регистров")
    fc = READ_FC[kind]
    return struct.pack(">BHH", fc, address, count)


def parse_read_response(kind: RegisterKind, pdu: bytes, count: int) -> list[int]:
    fc = READ_FC[kind]
    if len(pdu) < 2:
        raise ProtocolError("Слишком короткий ответ Modbus")
    if pdu[0] != fc:
        raise ProtocolError(f"Неожиданный код функции в ответе: 0x{pdu[0]:02X}")
    byte_count = pdu[1]
    data = pdu[2:]
    if len(data) != byte_count:
        raise ProtocolError(
            f"Длина данных в ответе ({len(data)}) не совпадает "
            f"с указанной в кадре ({byte_count})"
        )
    if kind in BIT_KINDS:
        expected = (count + 7) // 8
        if byte_count != expected:
            raise ProtocolError(
                f"Ожидалось {expected} байт битовых данных, получено {byte_count}"
            )
        return [(data[i // 8] >> (i % 8)) & 1 for i in range(count)]
    expected = count * 2
    if byte_count != expected:
        raise ProtocolError(
            f"Ожидалось {expected} байт данных регистров, получено {byte_count}"
        )
    return [
        int.from_bytes(data[i : i + 2], "big")
        for i in range(0, len(data), 2)
    ]


def build_write_single_register(address: int, value: int) -> bytes:
    if not 0 <= address <= 0xFFFF:
        raise ValueError(f"Адрес вне диапазона 0..65535: {address}")
    if not 0 <= value <= 0xFFFF:
        raise ValueError(f"Значение регистра вне диапазона 0..65535: {value}")
    return struct.pack(">BHH", 0x06, address, value)


def build_write_single_coil(address: int, value: bool) -> bytes:
    if not 0 <= address <= 0xFFFF:
        raise ValueError(f"Адрес вне диапазона 0..65535: {address}")
    raw = 0xFF00 if value else 0x0000
    return struct.pack(">BHH", 0x05, address, raw)


def parse_write_response(pdu: bytes, response: bytes) -> None:
    if len(response) < 5:
        raise ProtocolError("Слишком короткий ответ на запись")
    if response[:5] != pdu[:5]:
        raise ProtocolError("Ответ на запись не совпадает с запросом")


_REGISTER_WORDS: dict[RegisterType, int] = {
    RegisterType.UINT16: 1,
    RegisterType.INT16: 1,
    RegisterType.UINT32: 2,
    RegisterType.INT32: 2,
    RegisterType.FLOAT32: 2,
    RegisterType.FLOAT64: 4,
}


def register_words(definition: RegisterDef) -> int:
    """Сколько 16-битных регистров занимает значение."""
    if definition.type == RegisterType.BYTES:
        if definition.count < 1:
            raise ValueError("Для типа bytes количество регистров должно быть >= 1")
        return definition.count
    return _REGISTER_WORDS[definition.type]


def apply_byte_order(data: bytes, order: ByteOrder) -> bytes:
    """Переставить байты/слова для 32- и 64-битных значений."""
    if len(data) <= 2:
        return data
    if order == ByteOrder.ABCD:
        return data
    if order == ByteOrder.CDAB:
        words = [data[i : i + 2] for i in range(0, len(data), 2)]
        return b"".join(reversed(words))
    if order == ByteOrder.BADC:
        return b"".join(
            data[i : i + 2][::-1] for i in range(0, len(data), 2)
        )
    if order == ByteOrder.DCBA:
        return data[::-1]
    return data


def decode_registers(
    registers: list[int],
    reg_type: RegisterType,
    byte_order: ByteOrder = ByteOrder.ABCD,
) -> object:
    """Преобразовать прочитанные регистры в число/строку/байты."""
    if not registers:
        raise ValueError("Нет данных для декодирования")
    if reg_type == RegisterType.UINT16:
        return registers[0] & 0xFFFF
    if reg_type == RegisterType.INT16:
        return struct.unpack(">h", (registers[0] & 0xFFFF).to_bytes(2, "big"))[0]

    raw = b"".join((r & 0xFFFF).to_bytes(2, "big") for r in registers)
    ordered = apply_byte_order(raw, byte_order)

    if reg_type in (RegisterType.UINT32, RegisterType.INT32):
        if len(ordered) < 4:
            raise ValueError("Для 32-битного значения нужно 2 регистра")
        return int.from_bytes(
            ordered[:4],
            "big",
            signed=(reg_type == RegisterType.INT32),
        )
    if reg_type == RegisterType.FLOAT32:
        if len(ordered) < 4:
            raise ValueError("Для float32 нужно 2 регистра")
        return struct.unpack(">f", ordered[:4])[0]
    if reg_type == RegisterType.FLOAT64:
        if len(ordered) < 8:
            raise ValueError("Для float64 нужно 4 регистра")
        return struct.unpack(">d", ordered[:8])[0]
    if reg_type == RegisterType.BYTES:
        return ordered
    raise ValueError(f"Неизвестный тип регистра: {reg_type}")
