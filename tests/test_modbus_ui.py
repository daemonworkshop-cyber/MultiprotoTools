from __future__ import annotations

import socket
import struct
import threading

from PySide6.QtCore import QEventLoop, QTimer

from mbtools.app import create_app


class MiniModbusTcpServer:
    def __init__(self, registers: dict[int, int] | None = None) -> None:
        self.registers = dict(registers or {})
        self._sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self._sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self._sock.bind(("127.0.0.1", 0))
        self._sock.listen(5)
        self._sock.settimeout(0.2)
        self.port = self._sock.getsockname()[1]
        self._stop = threading.Event()
        self._connections: list[socket.socket] = []
        self._thread = threading.Thread(target=self._serve, daemon=True)

    def start(self) -> None:
        self._thread.start()

    def _serve(self) -> None:
        while not self._stop.is_set():
            try:
                conn, _ = self._sock.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            self._connections.append(conn)
            threading.Thread(
                target=self._handle_conn, args=(conn,), daemon=True
            ).start()

    def _recv_exact(self, conn: socket.socket, size: int) -> bytes | None:
        buf = bytearray()
        while len(buf) < size:
            try:
                chunk = conn.recv(size - len(buf))
            except socket.timeout:
                if self._stop.is_set():
                    return None
                continue
            except OSError:
                return None
            if not chunk:
                return None
            buf.extend(chunk)
        return bytes(buf)

    def _handle_conn(self, conn: socket.socket) -> None:
        conn.settimeout(0.5)
        try:
            while not self._stop.is_set():
                header = self._recv_exact(conn, 7)
                if header is None:
                    break
                tid, _pid, length, unit = struct.unpack(">HHHB", header)
                pdu = self._recv_exact(conn, length - 1)
                if pdu is None:
                    break
                if unit != 1:
                    continue
                fc = pdu[0]
                if fc == 3:
                    start, qty = struct.unpack(">HH", pdu[1:5])
                    data = b"".join(
                        self.registers.get(start + i, 0).to_bytes(2, "big")
                        for i in range(qty)
                    )
                    resp_pdu = bytes([3, len(data)]) + data
                elif fc == 6:
                    addr, value = struct.unpack(">HH", pdu[1:5])
                    self.registers[addr] = value
                    resp_pdu = pdu[:5]
                else:
                    resp_pdu = bytes([fc | 0x80, 1])
                resp_header = struct.pack(
                    ">HHHB", tid, 0, len(resp_pdu) + 1, unit
                )
                conn.sendall(resp_header + resp_pdu)
        except OSError:
            pass
        finally:
            try:
                conn.close()
            except OSError:
                pass

    def stop(self) -> None:
        self._stop.set()
        try:
            self._sock.close()
        except OSError:
            pass
        for conn in self._connections:
            try:
                conn.close()
            except OSError:
                pass
        self._thread.join(timeout=2.0)


def _wait(handle, timeout_ms: int = 4000) -> None:
    loop = QEventLoop()
    handle.finished.connect(loop.quit)
    QTimer.singleShot(timeout_ms, loop.quit)
    loop.exec()


def test_modbus_tcp_tab_manual_read_write_and_poll(qapp) -> None:
    server = MiniModbusTcpServer({0: 0x1234, 1: 0x5678})
    server.start()
    _app, window = create_app([])
    try:
        titles = [
            window.tabs.tabText(i) for i in range(window.tabs.count())
        ]
        tab = window.tabs.widget(titles.index("Modbus TCP"))
        settings = tab.settings_widget
        settings.host_edit.setText("127.0.0.1")
        settings.port_spin.setValue(server.port)
        settings.retries_spin.setValue(0)
        settings.timeout_spin.setValue(1.0)

        manual = tab.manual
        manual.address_spin.setValue(0)
        manual.count_spin.setValue(1)
        manual.read_button.click()
        read_handle = manual._handle
        assert read_handle is not None
        _wait(read_handle)
        assert manual.result_table.rowCount() == 1
        assert manual.result_table.item(0, 2).text() == str(0x1234)

        manual.write_address_spin.setValue(2)
        manual.write_value_spin.setValue(777)
        manual.write_button.click()
        write_handle = manual._handle
        assert write_handle is not None
        _wait(write_handle)
        assert server.registers[2] == 777

        poller = tab.poller
        poller.interval_spin.setValue(100)
        poller.start_button.click()
        poll_handle = poller._handle
        assert poll_handle is not None

        loop = QEventLoop()
        poll_handle.data.connect(lambda _snapshot: loop.quit())
        QTimer.singleShot(4000, loop.quit)
        loop.exec()

        assert poller.values_table.item(0, 2).text() == str(0x1234)
        poller.stop_button.click()
        _wait(poll_handle)
        assert poller.status.text() == "Опрос остановлен"
    finally:
        window.close()
        server.stop()
