from __future__ import annotations

import socket

from PySide6.QtCore import QEventLoop, QTimer

from mbtools.app import create_app


def test_mqtt_tab_reports_connection_error(qapp) -> None:
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.bind(("127.0.0.1", 0))
    closed_port = sock.getsockname()[1]
    sock.close()

    _app, window = create_app([])
    try:
        titles = [
            window.tabs.tabText(i) for i in range(window.tabs.count())
        ]
        assert "MQTT" in titles
        tab = window.tabs.widget(titles.index("MQTT"))
        tab.host_edit.setText("127.0.0.1")
        tab.port_spin.setValue(closed_port)

        tab.connect_button.click()
        handle = tab._handle
        assert handle is not None

        loop = QEventLoop()
        handle.finished.connect(loop.quit)
        QTimer.singleShot(4000, loop.quit)
        loop.exec()

        assert "Ошибка" in tab.status.text()
        assert tab.connect_button.isEnabled()
        assert not tab.subscribe_button.isEnabled()
        assert not tab.publish_button.isEnabled()
        assert tab.disconnect_button.isEnabled() is False
    finally:
        window.close()
