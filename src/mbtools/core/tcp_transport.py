"""Транспорт TCP-сокета."""

from __future__ import annotations

import socket
import time

from .errors import PortClosedError, ResponseTimeoutError, TransportError
from .transport import Transport


class TcpTransport(Transport):
    """Байтовый канал поверх TCP-соединения."""

    def __init__(self, host: str, port: int, timeout: float = 1.0) -> None:
        self.host = host
        self.port = port
        self.timeout = timeout
        self._sock: socket.socket | None = None

    @property
    def is_open(self) -> bool:
        return self._sock is not None

    def open(self) -> None:
        if self.is_open:
            return
        if not self.host.strip():
            raise TransportError("Не указан адрес хоста")
        try:
            sock = socket.create_connection(
                (self.host, self.port), timeout=self.timeout
            )
            sock.settimeout(self.timeout)
            sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        except OSError as exc:
            raise TransportError(
                f"Не удалось подключиться к {self.host}:{self.port}: {exc}"
            ) from exc
        self._sock = sock

    def close(self) -> None:
        sock = self._sock
        self._sock = None
        if sock is not None:
            try:
                sock.close()
            except OSError:
                pass

    def write(self, data: bytes) -> None:
        sock = self._sock
        if sock is None:
            raise PortClosedError("TCP-соединение не открыто")
        try:
            sock.sendall(data)
        except OSError as exc:
            raise TransportError(
                f"Ошибка отправки на {self.host}:{self.port}: {exc}"
            ) from exc

    def read(self, size: int, timeout: float | None = None) -> bytes:
        sock = self._sock
        if sock is None:
            raise PortClosedError("TCP-соединение не открыто")
        wait = self.timeout if timeout is None else timeout
        deadline = time.monotonic() + max(0.0, wait)
        buffer = bytearray()
        while len(buffer) < size:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise ResponseTimeoutError(
                    f"Таймаут чтения от {self.host}:{self.port}: "
                    f"получено {len(buffer)} из {size} байт"
                )
            try:
                sock.settimeout(remaining)
                chunk = sock.recv(size - len(buffer))
            except socket.timeout as exc:
                raise ResponseTimeoutError(
                    f"Таймаут чтения от {self.host}:{self.port}"
                ) from exc
            except OSError as exc:
                raise TransportError(
                    f"Ошибка чтения от {self.host}:{self.port}: {exc}"
                ) from exc
            if not chunk:
                raise PortClosedError(
                    f"Соединение с {self.host}:{self.port} закрыто удалённой стороной"
                )
            buffer.extend(chunk)
        return bytes(buffer)

    def reset_input_buffer(self) -> None:
        sock = self._sock
        if sock is None:
            return
        try:
            sock.setblocking(False)
            while sock.recv(4096):
                pass
        except (BlockingIOError, OSError):
            pass
        finally:
            try:
                sock.settimeout(self.timeout)
            except OSError:
                pass
