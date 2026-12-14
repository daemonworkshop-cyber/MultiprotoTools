from __future__ import annotations

from PySide6.QtCore import QEventLoop, QTimer

from mbtools.app import create_app
from mbtools.plugins.demo.plugin import DemoTab


def test_app_starts_and_shows_demo_tab(qapp) -> None:
    _app, window = create_app([])
    try:
        tab_titles = [
            window.tabs.tabText(i) for i in range(window.tabs.count())
        ]
        assert "Modbus RTU (COM)" in tab_titles
        assert "Modbus TCP" in tab_titles
        assert "MQTT" in tab_titles
        assert "Демо плагина" in tab_titles

        tab_widget = window.tabs.widget(tab_titles.index("Демо плагина"))
        assert isinstance(tab_widget, DemoTab)

        tab_widget.start_button.click()
        handle = tab_widget._handle
        assert handle is not None

        loop = QEventLoop()
        handle.finished.connect(loop.quit)
        QTimer.singleShot(5000, loop.quit)
        loop.exec()

        assert tab_widget.status.text() == "Результат: Задача завершена"
        assert tab_widget.progress.value() == 100
    finally:
        window.close()
