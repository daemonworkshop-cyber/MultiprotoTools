from __future__ import annotations

import socket
import struct
import threading

from mbtools.core.models import RegisterKind
from mbtools.core.tcp_transport import TcpTransport
from mbtools.plugins.modbus.tcp import ModbusTcpClient


def test_tcp_transport_with_local_server() -> None:
    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.bind(("127.0.0.1", 0))
    server.listen(1)
    port = server.getsockname()[1]

    def serve() -> None:
        conn, _ = server.accept()
        with conn:
            request = conn.recv(1024)
            tid, _pid, _length, _unit = struct.unpack(">HHHB", request[:7])
            response_pdu = bytes.fromhex("03021234")
            header = struct.pack(
                ">HHHB", tid, 0, len(response_pdu) + 1, 1
            )
            conn.sendall(header + response_pdu)
        server.close()

    thread = threading.Thread(target=serve, daemon=True)
    thread.start()

    transport = TcpTransport("127.0.0.1", port, timeout=2.0)
    client = ModbusTcpClient(transport, timeout=2.0, retries=0)
    try:
        client.open()
        assert client.read(1, RegisterKind.HOLDING, 0, 1) == [0x1234]
    finally:
        client.close()
        thread.join(timeout=3.0)
