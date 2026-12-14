"""Вкладка Modbus TCP и настройки сетевого соединения."""

from __future__ import annotations

from PySide6.QtWidgets import (
    QDoubleSpinBox,
    QFormLayout,
    QGroupBox,
    QLineEdit,
    QSpinBox,
    QWidget,
)

from mbtools.core.models import TcpConfig
from mbtools.core.plugin import AppContext

from .tcp import ModbusTcpClient
from .ui_common import ModbusConnectionTab


class TcpSettingsWidget(QGroupBox):
    """Параметры соединения Modbus TCP."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__("Параметры Modbus TCP", parent)

        self.host_edit = QLineEdit("127.0.0.1", self)
        self.host_edit.setMinimumWidth(200)
        self.host_edit.setPlaceholderText("IP-адрес или имя хоста")

        self.port_spin = QSpinBox(self)
        self.port_spin.setRange(1, 65535)
        self.port_spin.setValue(502)

        self.timeout_spin = QDoubleSpinBox(self)
        self.timeout_spin.setRange(0.05, 30.0)
        self.timeout_spin.setDecimals(2)
        self.timeout_spin.setSingleStep(0.1)
        self.timeout_spin.setValue(1.0)
        self.timeout_spin.setSuffix(" с")

        self.retries_spin = QSpinBox(self)
        self.retries_spin.setRange(0, 10)
        self.retries_spin.setValue(1)

        form = QFormLayout(self)
        form.addRow("Хост:", self.host_edit)
        form.addRow("Порт:", self.port_spin)
        form.addRow("Таймаут:", self.timeout_spin)
        form.addRow("Повторы:", self.retries_spin)

    def tcp_config(self) -> TcpConfig:
        host = self.host_edit.text().strip()
        if not host:
            raise ValueError("Не указан адрес хоста")
        return TcpConfig(
            host=host,
            port=int(self.port_spin.value()),
            timeout=float(self.timeout_spin.value()),
            retries=int(self.retries_spin.value()),
        )

    def create_client(self) -> ModbusTcpClient:
        return ModbusTcpClient.from_config(self.tcp_config())


class ModbusTcpTab(ModbusConnectionTab):
    """Вкладка Modbus TCP."""

    def __init__(self, ctx: AppContext) -> None:
        settings = TcpSettingsWidget()
        super().__init__(ctx, settings)
