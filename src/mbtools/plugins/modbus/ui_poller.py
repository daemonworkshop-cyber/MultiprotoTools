"""Панель опроса регистров Modbus: карта регистров, значения, CSV, профили."""

from __future__ import annotations

import csv
import time
from pathlib import Path

from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from mbtools.core.models import (
    ByteOrder,
    RegisterDef,
    RegisterKind,
    RegisterType,
)
from mbtools.core.plugin import AppContext
from mbtools.core.tasks import TaskContext, TaskHandle

from .poller import (
    PollSnapshot,
    load_register_profile,
    poll_loop,
    save_register_profile,
)
from .ui_common import LineGuard

COL_NAME = 0
COL_ADDR = 1
COL_TYPE = 2
COL_KIND = 3
COL_ORDER = 4
COL_COUNT = 5
COL_SCALE = 6
COL_UNIT = 7


class PollerPanel(QWidget):
    """Циклический опрос карты регистров с отображением и CSV-логом."""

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
        self._owner = "Опрос регистров"
        self._history: list[tuple[object, ...]] = []
        self._max_history = 50_000

        self.unit_spin = QSpinBox(self)
        self.unit_spin.setRange(1, 247)
        self.unit_spin.setValue(1)

        self.interval_spin = QSpinBox(self)
        self.interval_spin.setRange(50, 60000)
        self.interval_spin.setValue(1000)
        self.interval_spin.setSuffix(" мс")

        self.start_button = QPushButton("Старт опроса", self)
        self.stop_button = QPushButton("Стоп", self)
        self.stop_button.setEnabled(False)
        self.export_button = QPushButton("Экспорт CSV", self)
        self.export_button.setEnabled(False)

        top_row = QHBoxLayout()
        top_row.addWidget(QLabel("Адрес устройства:", self))
        top_row.addWidget(self.unit_spin)
        top_row.addSpacing(12)
        top_row.addWidget(QLabel("Интервал:", self))
        top_row.addWidget(self.interval_spin)
        top_row.addSpacing(12)
        top_row.addWidget(self.start_button)
        top_row.addWidget(self.stop_button)
        top_row.addWidget(self.export_button)
        top_row.addStretch(1)

        # --- Карта регистров ---
        self.add_button = QPushButton("Добавить регистр", self)
        self.remove_button = QPushButton("Удалить выбранный", self)
        self.load_button = QPushButton("Загрузить профиль", self)
        self.save_button = QPushButton("Сохранить профиль", self)
        self._map_buttons = [
            self.add_button,
            self.remove_button,
            self.load_button,
            self.save_button,
        ]

        map_buttons_row = QHBoxLayout()
        for button in self._map_buttons:
            map_buttons_row.addWidget(button)
        map_buttons_row.addStretch(1)

        self.map_table = QTableWidget(0, 8, self)
        self.map_table.setHorizontalHeaderLabels(
            [
                "Имя",
                "Адрес",
                "Тип",
                "Область",
                "Порядок байт",
                "Рег.",
                "Множитель",
                "Ед.",
            ]
        )
        map_header = self.map_table.horizontalHeader()
        map_header.setSectionResizeMode(
            COL_NAME, QHeaderView.ResizeMode.Stretch
        )
        for column in range(1, 8):
            map_header.setSectionResizeMode(
                column, QHeaderView.ResizeMode.ResizeToContents
            )
        self.map_table.setSelectionBehavior(
            QAbstractItemView.SelectionBehavior.SelectRows
        )

        map_layout = QVBoxLayout()
        map_layout.addLayout(map_buttons_row)
        map_layout.addWidget(self.map_table)
        map_group = QGroupBox("Карта регистров", self)
        map_group.setLayout(map_layout)

        # --- Значения ---
        self.values_table = QTableWidget(0, 5, self)
        self.values_table.setHorizontalHeaderLabels(
            ["Имя", "Адрес", "Значение", "Ед.", "Обновлено"]
        )
        values_header = self.values_table.horizontalHeader()
        values_header.setSectionResizeMode(
            0, QHeaderView.ResizeMode.Stretch
        )
        for column in (1, 2, 3, 4):
            values_header.setSectionResizeMode(
                column, QHeaderView.ResizeMode.ResizeToContents
            )
        self.values_table.setEditTriggers(
            QAbstractItemView.EditTrigger.NoEditTriggers
        )
        self.values_table.setSelectionBehavior(
            QAbstractItemView.SelectionBehavior.SelectRows
        )

        values_layout = QVBoxLayout()
        values_layout.addWidget(self.values_table)
        values_group = QGroupBox("Текущие значения", self)
        values_group.setLayout(values_layout)

        self.status = QLabel("Готово", self)

        layout = QVBoxLayout(self)
        layout.addLayout(top_row)
        layout.addWidget(map_group, 1)
        layout.addWidget(values_group, 1)
        layout.addWidget(self.status)

        self._add_row(RegisterDef(name="Регистр 1", address=0))

        self.add_button.clicked.connect(lambda: self._add_row())
        self.remove_button.clicked.connect(self._remove_selected_row)
        self.load_button.clicked.connect(self._load_profile)
        self.save_button.clicked.connect(self._save_profile)
        self.start_button.clicked.connect(self._start_poll)
        self.stop_button.clicked.connect(self._stop_poll)
        self.export_button.clicked.connect(self._export_csv)

    # --- Карта регистров ---
    def _add_row(self, definition: RegisterDef | None = None) -> None:
        data = definition or RegisterDef(
            name=f"Регистр {self.map_table.rowCount() + 1}", address=0
        )
        row = self.map_table.rowCount()
        self.map_table.insertRow(row)

        self.map_table.setItem(row, COL_NAME, QTableWidgetItem(data.name))

        address_spin = QSpinBox(self)
        address_spin.setRange(0, 65535)
        address_spin.setValue(data.address)
        self.map_table.setCellWidget(row, COL_ADDR, address_spin)

        type_combo = QComboBox(self)
        for reg_type in RegisterType:
            type_combo.addItem(reg_type.value, reg_type.value)
        type_combo.setCurrentIndex(type_combo.findData(data.type.value))
        self.map_table.setCellWidget(row, COL_TYPE, type_combo)

        kind_combo = QComboBox(self)
        kind_combo.addItem("holding", RegisterKind.HOLDING.value)
        kind_combo.addItem("input", RegisterKind.INPUT.value)
        kind_combo.setCurrentIndex(kind_combo.findData(data.kind.value))
        self.map_table.setCellWidget(row, COL_KIND, kind_combo)

        order_combo = QComboBox(self)
        for order in ByteOrder:
            order_combo.addItem(order.value, order.value)
        order_combo.setCurrentIndex(order_combo.findData(data.byte_order.value))
        self.map_table.setCellWidget(row, COL_ORDER, order_combo)

        count_spin = QSpinBox(self)
        count_spin.setRange(1, 125)
        count_spin.setValue(data.count)
        count_spin.setToolTip("Число регистров (используется для типа bytes)")
        self.map_table.setCellWidget(row, COL_COUNT, count_spin)

        scale_spin = QDoubleSpinBox(self)
        scale_spin.setRange(-1_000_000_000.0, 1_000_000_000.0)
        scale_spin.setDecimals(4)
        scale_spin.setValue(data.scale)
        self.map_table.setCellWidget(row, COL_SCALE, scale_spin)

        self.map_table.setItem(row, COL_UNIT, QTableWidgetItem(data.unit))

    def _remove_selected_row(self) -> None:
        row = self.map_table.currentRow()
        if row >= 0:
            self.map_table.removeRow(row)

    def _collect_registers(self) -> list[RegisterDef]:
        registers: list[RegisterDef] = []
        for row in range(self.map_table.rowCount()):
            name_item = self.map_table.item(row, COL_NAME)
            name = name_item.text().strip() if name_item else ""
            if not name:
                name = f"Регистр {row + 1}"
            address_spin = self.map_table.cellWidget(row, COL_ADDR)
            type_combo = self.map_table.cellWidget(row, COL_TYPE)
            kind_combo = self.map_table.cellWidget(row, COL_KIND)
            order_combo = self.map_table.cellWidget(row, COL_ORDER)
            count_spin = self.map_table.cellWidget(row, COL_COUNT)
            scale_spin = self.map_table.cellWidget(row, COL_SCALE)
            unit_item = self.map_table.item(row, COL_UNIT)
            unit = unit_item.text().strip() if unit_item else ""
            registers.append(
                RegisterDef(
                    name=name,
                    address=int(address_spin.value()),
                    type=RegisterType(type_combo.currentData()),
                    kind=RegisterKind(kind_combo.currentData()),
                    byte_order=ByteOrder(order_combo.currentData()),
                    scale=float(scale_spin.value()),
                    unit=unit,
                    count=int(count_spin.value()),
                )
            )
        return registers

    # --- Профили ---
    def _save_profile(self) -> None:
        try:
            registers = self._collect_registers()
        except Exception as exc:  # noqa: BLE001
            self._show_error(str(exc))
            return
        path, _ = QFileDialog.getSaveFileName(
            self,
            "Сохранить профиль регистров",
            "modbus_profile.json",
            "JSON (*.json)",
        )
        if not path:
            return
        try:
            save_register_profile(
                Path(path), int(self.unit_spin.value()), registers
            )
        except OSError as exc:
            self._show_error(f"Не удалось сохранить профиль: {exc}")
            return
        self.ctx.logger.info("Профиль регистров сохранён: %s", path)
        self.status.setText(f"Профиль сохранён: {path}")

    def _load_profile(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Загрузить профиль регистров",
            "",
            "JSON (*.json)",
        )
        if not path:
            return
        try:
            unit_id, registers = load_register_profile(Path(path))
        except Exception as exc:  # noqa: BLE001
            self._show_error(f"Не удалось загрузить профиль: {exc}")
            return
        self.map_table.setRowCount(0)
        for definition in registers:
            self._add_row(definition)
        self.unit_spin.setValue(max(1, min(247, unit_id)))
        self.ctx.logger.info(
            "Профиль регистров загружен: %s (%d регистров)",
            path,
            len(registers),
        )
        self.status.setText(
            f"Профиль загружен: {len(registers)} регистров"
        )

    # --- Опрос ---
    def _set_running(self, running: bool) -> None:
        self.start_button.setEnabled(not running)
        self.stop_button.setEnabled(running)
        self.unit_spin.setEnabled(not running)
        self.interval_spin.setEnabled(not running)
        for button in self._map_buttons:
            button.setEnabled(not running)
        self.map_table.setEnabled(not running)
        self.export_button.setEnabled(not running and bool(self._history))

    def _start_poll(self) -> None:
        if self._handle is not None:
            return
        try:
            registers = self._collect_registers()
        except Exception as exc:  # noqa: BLE001
            self._show_error(str(exc))
            return
        if not registers:
            self._show_error("Карта регистров пуста")
            return
        if not self.guard.acquire(self._owner):
            QMessageBox.information(
                self,
                "Линия занята",
                f"Сейчас выполняется: {self.guard.owner}.",
            )
            return
        try:
            client = self.settings_widget.create_client()
        except Exception as exc:  # noqa: BLE001
            self.guard.release(self._owner)
            self._show_error(str(exc))
            return

        unit_id = int(self.unit_spin.value())
        interval_ms = int(self.interval_spin.value())
        self._history.clear()
        self._setup_value_rows(registers)

        handle = self.ctx.tasks.create(
            lambda tctx: self._poll_task(
                tctx, client, unit_id, registers, interval_ms
            ),
            name="modbus-poll",
        )
        self._handle = handle
        handle.data.connect(
            lambda snapshot: self._on_snapshot(snapshot, registers)
        )
        handle.error.connect(self._on_error)
        handle.finished.connect(self._on_finished)
        self._set_running(True)
        self.status.setText("Опрос запущен")
        self.ctx.logger.info(
            "Запущен опрос Modbus: unit=%d, регистров=%d, интервал=%d мс",
            unit_id,
            len(registers),
            interval_ms,
        )
        handle.start()

    def _poll_task(
        self,
        tctx: TaskContext,
        client,
        unit_id: int,
        registers: list[RegisterDef],
        interval_ms: int,
    ) -> None:
        poll_loop(
            client,
            unit_id,
            registers,
            interval_ms,
            on_snapshot=lambda snapshot: tctx.data(snapshot),
            is_cancelled=lambda: tctx.is_cancelled,
        )

    def _stop_poll(self) -> None:
        if self._handle is None:
            return
        self._handle.cancel()
        self.stop_button.setEnabled(False)
        self.status.setText("Остановка опроса…")

    def _setup_value_rows(self, registers: list[RegisterDef]) -> None:
        self.values_table.setRowCount(len(registers))
        for row, definition in enumerate(registers):
            self.values_table.setItem(
                row, 0, QTableWidgetItem(definition.name)
            )
            self.values_table.setItem(
                row, 1, QTableWidgetItem(str(definition.address))
            )
            self.values_table.setItem(row, 2, QTableWidgetItem("—"))
            self.values_table.setItem(
                row, 3, QTableWidgetItem(definition.unit)
            )
            self.values_table.setItem(row, 4, QTableWidgetItem(""))

    def _on_snapshot(
        self, snapshot: PollSnapshot, registers: list[RegisterDef]
    ) -> None:
        stamp_full = time.strftime(
            "%Y-%m-%d %H:%M:%S", time.localtime(snapshot.timestamp)
        )
        stamp_short = time.strftime(
            "%H:%M:%S", time.localtime(snapshot.timestamp)
        )
        for row, item in enumerate(snapshot.items):
            if row >= self.values_table.rowCount():
                break
            value_text = item.text if item.ok else f"Ошибка: {item.error}"
            self.values_table.setItem(
                row, 2, QTableWidgetItem(value_text)
            )
            self.values_table.setItem(
                row, 4, QTableWidgetItem(stamp_short)
            )
            if item.ok:
                unit = (
                    registers[row].unit if row < len(registers) else ""
                )
                self._history.append(
                    (
                        stamp_full,
                        snapshot.unit_id,
                        item.name,
                        item.address,
                        item.text,
                        unit,
                    )
                )
        if len(self._history) > self._max_history:
            del self._history[:10_000]

        if snapshot.error:
            self.status.setText(f"Ошибка: {snapshot.error}")
            self.ctx.logger.warning("Опрос Modbus: %s", snapshot.error)
        else:
            errors = sum(1 for item in snapshot.items if not item.ok)
            suffix = f", ошибок: {errors}" if errors else ""
            self.status.setText(
                f"Опрос выполнен: {stamp_short}{suffix}"
            )

    def _on_error(self, message: str, exc: object) -> None:
        self._show_error(message)

    def _on_finished(self) -> None:
        handle = self._handle
        self._handle = None
        if handle is not None and handle.is_cancelled:
            self.status.setText("Опрос остановлен")
        self._set_running(False)

    # --- Экспорт ---
    def _export_csv(self) -> None:
        if not self._history:
            return
        path, _ = QFileDialog.getSaveFileName(
            self,
            "Экспорт лога опроса",
            "modbus_poll.csv",
            "CSV (*.csv)",
        )
        if not path:
            return
        try:
            with open(path, "w", newline="", encoding="utf-8-sig") as file:
                writer = csv.writer(file, delimiter=";")
                writer.writerow(
                    [
                        "Время",
                        "Адрес устройства",
                        "Регистр",
                        "Адрес",
                        "Значение",
                        "Ед.",
                    ]
                )
                for row in self._history:
                    writer.writerow(row)
        except OSError as exc:
            self._show_error(f"Не удалось сохранить CSV: {exc}")
            return
        self.ctx.logger.info(
            "Лог опроса сохранён: %s (%d строк)", path, len(self._history)
        )
        self.status.setText(
            f"Сохранено строк: {len(self._history)} — {path}"
        )

    def _show_error(self, message: str) -> None:
        self.status.setText(f"Ошибка: {message}")
        self.ctx.logger.error("Опрос Modbus: %s", message)
