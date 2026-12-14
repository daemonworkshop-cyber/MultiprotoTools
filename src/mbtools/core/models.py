"""Общие модели данных приложения."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum


class Parity(str, Enum):
    NONE = "N"
    EVEN = "E"
    ODD = "O"


class RegisterKind(str, Enum):
    HOLDING = "holding"
    INPUT = "input"
    COIL = "coil"
    DISCRETE = "discrete"


class RegisterType(str, Enum):
    UINT16 = "uint16"
    INT16 = "int16"
    UINT32 = "uint32"
    INT32 = "int32"
    FLOAT32 = "float32"
    FLOAT64 = "float64"
    BYTES = "bytes"


class ByteOrder(str, Enum):
    ABCD = "ABCD"
    CDAB = "CDAB"
    BADC = "BADC"
    DCBA = "DCBA"


@dataclass
class SerialConfig:
    port: str = ""
    baudrate: int = 9600
    bytesize: int = 8
    parity: Parity = Parity.NONE
    stopbits: float = 1
    timeout: float = 0.5
    retries: int = 1
    inter_frame_delay: float = 0.01


@dataclass
class TcpConfig:
    host: str = "127.0.0.1"
    port: int = 502
    timeout: float = 1.0
    retries: int = 1


@dataclass
class ScanConfig:
    unit_start: int = 1
    unit_end: int = 247
    kind: RegisterKind = RegisterKind.HOLDING
    address: int = 0
    count: int = 1
    timeout: float = 0.2


@dataclass
class RegisterDef:
    name: str
    address: int
    type: RegisterType = RegisterType.UINT16
    kind: RegisterKind = RegisterKind.HOLDING
    byte_order: ByteOrder = ByteOrder.ABCD
    scale: float = 1.0
    unit: str = ""
    count: int = 1


@dataclass
class DeviceProfile:
    name: str
    connection: SerialConfig | TcpConfig
    unit_id: int = 1
    registers: list[RegisterDef] = field(default_factory=list)
