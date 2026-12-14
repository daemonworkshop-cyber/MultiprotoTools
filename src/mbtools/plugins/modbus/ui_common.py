"""Общие элементы вкладок Modbus: защита линии и каркас вкладки."""

from __future__ import annotations

from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import (
    QMessageBox,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from mbtools.core.plugin import AppContext


class LineGuard(QObject):
    """Не даёт запускать две операции на одной линии связи одновременно."""

    busy_changed = Signal(bool)

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._owner = ""

    @property
    def owner(self) -> str:
        return self._owner

    @property
    def busy(self) -> bool:
        return bool(self._owner)

    def acquire(self, owner: str) -> bool:
        if self._owner:
            return False
        self._owner = owner
        self.busy_changed.emit(True)
        return True

    def release(self, owner: str) -> None:
        if self._owner == owner:
            self._owner = ""
            self.busy_changed.emit(False)


class ModbusConnectionTab(QWidget):
    """Вкладка подключения: настройки, ручной обмен, сканер, опрос."""

    def __init__(
        self,
        ctx: AppContext,
        settings_widget: QWidget,
    ) -> None:
        super().__init__()
        self.ctx = ctx
        self.settings_widget = settings_widget
        self.guard = LineGuard(self)

        layout = QVBoxLayout(self)
        layout.addWidget(settings_widget)

        self.inner_tabs = QTabWidget(self)
        layout.addWidget(self.inner_tabs, 1)

        from .ui_manual import ManualPanel
        from .ui_poller import PollerPanel
        from .ui_scanner import ScannerPanel

        self.manual = ManualPanel(ctx, self.guard, settings_widget)
        self.scanner = ScannerPanel(ctx, self.guard, settings_widget)
        self.poller = PollerPanel(ctx, self.guard, settings_widget)

        self.inner_tabs.addTab(self.manual, "Чтение / запись")
        self.inner_tabs.addTab(self.scanner, "Сканер адресов")
        self.inner_tabs.addTab(self.poller, "Опрос регистров")

    def report_busy(self) -> None:
        QMessageBox.information(
            self,
            "Линия занята",
            f"Сейчас выполняется: {self.guard.owner}.\n"
            "Дождитесь завершения или остановите операцию.",
        )
