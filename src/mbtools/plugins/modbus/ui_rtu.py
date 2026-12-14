"""Вкладка Modbus RTU и настройки COM-порта."""

from __future__ import annotations

from PySide6.QtWidgets import (
    QComboBox,
    QDoubleSpinBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from mbtools.core.models import Parity, SerialConfig
from mbtools.core.plugin import AppContext
from mbtools.core.serial_transport import list_serial_ports

from .rtu import ModbusRtuClient
from .ui_common import ModbusConnectionTab


class SerialSettingsWidget(QGroupBox):
    """Параметры последовательного порта для Modbus RTU."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__("Параметры COM-порта", parent)

        self.port_combo = QComboBox(self)
        self.port_combo.setMinimumWidth(240)
        self.refresh_button = QPushButton("Обновить", self)
        port_row_widget = QWidget(self)
        port_row = QHBoxLayout(port_row_widget)
        port_row.setContentsMargins(0, 0, 0, 0)
        port_row.addWidget(self.port_combo, 1)
        port_row.addWidget(self.refresh_button)

        self.baud_combo = QComboBox(self)
        self.baud_combo.setEditable(True)
        self.baud_combo.addItems(
            [
                "1200",
                "2400",
                "4800",
                "9600",
                "19200",
                "38400",
                "57600",
                "115200",
            ]
        )
        self.baud_combo.setCurrentText("9600")

        self.bytesize_combo = QComboBox(self)
        self.bytesize_combo.addItems(["8", "7"])

        self.parity_combo = QComboBox(self)
        self.parity_combo.addItem("N — нет", Parity.NONE.value)
        self.parity_combo.addItem("E — чётная", Parity.EVEN.value)
        self.parity_combo.addItem("O — нечётная", Parity.ODD.value)

        self.stopbits_combo = QComboBox(self)
        self.stopbits_combo.addItem("1", 1.0)
        self.stopbits_combo.addItem("1,5", 1.5)
        self.stopbits_combo.addItem("2", 2.0)

        self.timeout_spin = QDoubleSpinBox(self)
        self.timeout_spin.setRange(0.05, 10.0)
        self.timeout_spin.setDecimals(2)
        self.timeout_spin.setSingleStep(0.05)
        self.timeout_spin.setValue(0.5)
        self.timeout_spin.setSuffix(" с")

        self.retries_spin = QSpinBox(self)
        self.retries_spin.setRange(0, 10)
        self.retries_spin.setValue(1)

        self.delay_spin = QSpinBox(self)
        self.delay_spin.setRange(0, 1000)
        self.delay_spin.setValue(10)
        self.delay_spin.setSuffix(" мс")

        form = QFormLayout(self)
        form.addRow("Порт:", port_row_widget)
        form.addRow("Скорость:", self.baud_combo)
        form.addRow("Биты данных:", self.bytesize_combo)
        form.addRow("Чётность:", self.parity_combo)
        form.addRow("Стоп-биты:", self.stopbits_combo)
        form.addRow("Таймаут:", self.timeout_spin)
        form.addRow("Повторы:", self.retries_spin)
        form.addRow("Пауза между запросами:", self.delay_spin)

        self.refresh_button.clicked.connect(self.refresh_ports)
        self.refresh_ports()

    def refresh_ports(self) -> None:
        current = self.port_combo.currentData()
        self.port_combo.clear()
        ports = list_serial_ports()
        for port in ports:
            label = (
                f"{port.device} — {port.description}"
                if port.description
                else port.device
            )
            self.port_combo.addItem(label, port.device)
        if not ports:
            self.port_combo.addItem("Порты не найдены", "")
        elif current:
            index = self.port_combo.findData(current)
            if index >= 0:
                self.port_combo.setCurrentIndex(index)

    def serial_config(self) -> SerialConfig:
        port = self.port_combo.currentData()
        if not port:
            raise ValueError("Не выбран COM-порт")
        try:
            baudrate = int(self.baud_combo.currentText().strip())
        except ValueError as exc:
            raise ValueError("Некорректная скорость порта") from exc
        if baudrate <= 0:
            raise ValueError("Скорость порта должна быть больше нуля")
        return SerialConfig(
            port=str(port),
            baudrate=baudrate,
            bytesize=int(self.bytesize_combo.currentText()),
            parity=Parity(self.parity_combo.currentData()),
            stopbits=float(self.stopbits_combo.currentData()),
            timeout=float(self.timeout_spin.value()),
            retries=int(self.retries_spin.value()),
            inter_frame_delay=float(self.delay_spin.value()) / 1000.0,
        )

    def create_client(self) -> ModbusRtuClient:
        return ModbusRtuClient.from_config(self.serial_config())


class ModbusRtuTab(ModbusConnectionTab):
    """Вкладка Modbus RTU (COM-порт)."""

    def __init__(self, ctx: AppContext) -> None:
        settings = SerialSettingsWidget()
        super().__init__(ctx, settings)
