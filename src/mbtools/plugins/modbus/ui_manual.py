"""Панель ручного чтения и записи Modbus."""

from __future__ import annotations

from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from mbtools.core.models import RegisterKind
from mbtools.core.plugin import AppContext
from mbtools.core.tasks import TaskContext, TaskHandle

from .ui_common import LineGuard

_KINDS = [
    ("Holding registers (0x03)", RegisterKind.HOLDING),
    ("Input registers (0x04)", RegisterKind.INPUT),
    ("Coils (0x01)", RegisterKind.COIL),
    ("Discrete inputs (0x02)", RegisterKind.DISCRETE),
]


class ManualPanel(QWidget):
    """Разовое чтение области и запись одного регистра/катушки."""

    def __init__(
        self,
        ctx: AppContext,
        guard: LineGuard,
        settings_widget: QWidget,
    ) -> None:
        super().__init__()
        self.ctx = ctx
        self.guard = guard
        self.settings_widget = settings_widget
        self._handle: TaskHandle | None = None
        self._owner = "Ручной обмен"

        self.unit_spin = QSpinBox(self)
        self.unit_spin.setRange(1, 247)
        self.unit_spin.setValue(1)

        self.kind_combo = QComboBox(self)
        for label, kind in _KINDS:
            self.kind_combo.addItem(label, kind.value)

        self.address_spin = QSpinBox(self)
        self.address_spin.setRange(0, 65535)

        self.count_spin = QSpinBox(self)
        self.count_spin.setRange(1, 2000)
        self.count_spin.setValue(1)

        self.read_button = QPushButton("Прочитать", self)

        read_form = QFormLayout()
        read_form.addRow("Адрес устройства:", self.unit_spin)
        read_form.addRow("Область:", self.kind_combo)
        read_form.addRow("Начальный адрес:", self.address_spin)
        read_form.addRow("Количество:", self.count_spin)
        read_form.addRow(self.read_button)
        read_group = QGroupBox("Чтение", self)
        read_group.setLayout(read_form)

        self.result_table = QTableWidget(0, 3, self)
        self.result_table.setHorizontalHeaderLabels(["Адрес", "HEX", "Значение"])
        self.result_table.horizontalHeader().setStretchLastSection(True)
        self.result_table.setEditTriggers(
            QAbstractItemView.EditTrigger.NoEditTriggers
        )
        self.result_table.setSelectionBehavior(
            QAbstractItemView.SelectionBehavior.SelectRows
        )

        self.write_kind_combo = QComboBox(self)
        self.write_kind_combo.addItem("Регистр (0x06)", "register")
        self.write_kind_combo.addItem("Катушка (0x05)", "coil")

        self.write_address_spin = QSpinBox(self)
        self.write_address_spin.setRange(0, 65535)

        self.write_value_spin = QSpinBox(self)
        self.write_value_spin.setRange(0, 65535)

        self.write_button = QPushButton("Записать", self)

        write_form = QFormLayout()
        write_form.addRow("Тип записи:", self.write_kind_combo)
        write_form.addRow("Адрес:", self.write_address_spin)
        write_form.addRow("Значение:", self.write_value_spin)
        write_form.addRow(self.write_button)
        write_group = QGroupBox("Запись", self)
        write_group.setLayout(write_form)

        self.status = QLabel("Готово", self)

        layout = QVBoxLayout(self)
        layout.addWidget(read_group)
        layout.addWidget(self.result_table, 1)
        bottom = QHBoxLayout()
        bottom.addWidget(write_group, 1)
        status_box = QVBoxLayout()
        status_box.addWidget(self.status)
        status_box.addStretch(1)
        bottom.addLayout(status_box, 1)
        layout.addLayout(bottom)

        self.read_button.clicked.connect(self._start_read)
        self.write_button.clicked.connect(self._start_write)
        self.write_kind_combo.currentIndexChanged.connect(
            self._update_write_value_range
        )

    def _update_write_value_range(self) -> None:
        if self.write_kind_combo.currentData() == "coil":
            self.write_value_spin.setRange(0, 1)
        else:
            self.write_value_spin.setRange(0, 65535)

    def _set_busy(self, busy: bool) -> None:
        self.read_button.setEnabled(not busy)
        self.write_button.setEnabled(not busy)

    def _start_read(self) -> None:
        if self._handle is not None:
            return
        if not self.guard.acquire(self._owner):
            self._warn_busy()
            return
        try:
            client = self.settings_widget.create_client()
        except Exception as exc:  # noqa: BLE001
            self.guard.release(self._owner)
            self._show_error(str(exc))
            return

        unit_id = self.unit_spin.value()
        kind = RegisterKind(self.kind_combo.currentData())
        address = self.address_spin.value()
        count = self.count_spin.value()

        handle = self.ctx.tasks.create(
            lambda tctx: self._read_task(
                tctx, client, unit_id, kind, address, count
            ),
            name="modbus-manual-read",
        )
        self._handle = handle
        handle.result.connect(
            lambda values, u=unit_id, k=kind, a=address: self._on_read_result(
                values, u, k, a
            )
        )
        handle.error.connect(self._on_error)
        handle.finished.connect(self._on_finished)
        self._set_busy(True)
        self.status.setText("Чтение…")
        handle.start()

    def _read_task(
        self,
        tctx: TaskContext,
        client,
        unit_id: int,
        kind: RegisterKind,
        address: int,
        count: int,
    ) -> list[int]:
        client.open()
        try:
            return client.read(unit_id, kind, address, count)
        finally:
            client.close()

    def _start_write(self) -> None:
        if self._handle is not None:
            return
        if not self.guard.acquire(self._owner):
            self._warn_busy()
            return
        try:
            client = self.settings_widget.create_client()
        except Exception as exc:  # noqa: BLE001
            self.guard.release(self._owner)
            self._show_error(str(exc))
            return

        unit_id = self.unit_spin.value()
        address = self.write_address_spin.value()
        value = self.write_value_spin.value()
        is_coil = self.write_kind_combo.currentData() == "coil"

        handle = self.ctx.tasks.create(
            lambda tctx: self._write_task(
                tctx, client, unit_id, address, value, is_coil
            ),
            name="modbus-manual-write",
        )
        self._handle = handle
        handle.result.connect(
            lambda _res, u=unit_id, a=address, v=value, c=is_coil: self._on_write_result(
                u, a, v, c
            )
        )
        handle.error.connect(self._on_error)
        handle.finished.connect(self._on_finished)
        self._set_busy(True)
        self.status.setText("Запись…")
        handle.start()

    def _write_task(
        self,
        tctx: TaskContext,
        client,
        unit_id: int,
        address: int,
        value: int,
        is_coil: bool,
    ) -> bool:
        client.open()
        try:
            if is_coil:
                client.write_coil(unit_id, address, bool(value))
            else:
                client.write_register(unit_id, address, value)
            return True
        finally:
            client.close()

    def _on_read_result(
        self,
        values: list[int],
        unit_id: int,
        kind: RegisterKind,
        address: int,
    ) -> None:
        self.result_table.setRowCount(0)
        for index, value in enumerate(values):
            row = self.result_table.rowCount()
            self.result_table.insertRow(row)
            addr = address + index
            self.result_table.setItem(row, 0, QTableWidgetItem(str(addr)))
            if kind in (RegisterKind.HOLDING, RegisterKind.INPUT):
                self.result_table.setItem(
                    row, 1, QTableWidgetItem(f"0x{int(value) & 0xFFFF:04X}")
                )
                self.result_table.setItem(
                    row, 2, QTableWidgetItem(str(int(value)))
                )
            else:
                self.result_table.setItem(row, 1, QTableWidgetItem("—"))
                self.result_table.setItem(
                    row, 2, QTableWidgetItem("ON" if value else "OFF")
                )
        self.status.setText(f"Прочитано значений: {len(values)}")
        self.ctx.logger.info(
            "Modbus: чтение unit=%d, %s, адрес=%d, кол-во=%d — успешно",
            unit_id,
            kind.value,
            address,
            len(values),
        )

    def _on_write_result(
        self, unit_id: int, address: int, value: int, is_coil: bool
    ) -> None:
        self.status.setText(
            f"Запись выполнена: {'катушка' if is_coil else 'регистр'} "
            f"{address} = {value}"
        )
        self.ctx.logger.info(
            "Modbus: запись unit=%d, %s %d = %d",
            unit_id,
            "coil" if is_coil else "register",
            address,
            value,
        )

    def _on_error(self, message: str, exc: object) -> None:
        self.status.setText(f"Ошибка: {message}")
        self.ctx.logger.error("Ошибка ручного обмена Modbus: %s", message)

    def _on_finished(self) -> None:
        self._handle = None
        self._set_busy(False)
        self.guard.release(self._owner)

    def _warn_busy(self) -> None:
        QMessageBox.information(
            self,
            "Линия занята",
            f"Сейчас выполняется: {self.guard.owner}.",
        )

    def _show_error(self, message: str) -> None:
        self.status.setText(f"Ошибка: {message}")
        self.ctx.logger.error("Modbus: %s", message)
