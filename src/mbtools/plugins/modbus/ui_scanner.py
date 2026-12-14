"""Панель сканера адресов Modbus."""

from __future__ import annotations

import csv

from PySide6.QtGui import QBrush, QColor
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from mbtools.core.models import RegisterKind, ScanConfig
from mbtools.core.plugin import AppContext
from mbtools.core.tasks import TaskContext, TaskHandle

from .scanner import ScanResult, scan_units
from .ui_common import LineGuard

_KINDS = [
    ("Holding registers (0x03)", RegisterKind.HOLDING),
    ("Input registers (0x04)", RegisterKind.INPUT),
    ("Coils (0x01)", RegisterKind.COIL),
    ("Discrete inputs (0x02)", RegisterKind.DISCRETE),
]


class ScannerPanel(QWidget):
    """Перебор адресов устройств на линии с отображением результатов."""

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
        self._owner = "Сканер адресов"
        self._results: list[ScanResult] = []

        self.start_spin = QSpinBox(self)
        self.start_spin.setRange(1, 247)
        self.start_spin.setValue(1)

        self.end_spin = QSpinBox(self)
        self.end_spin.setRange(1, 247)
        self.end_spin.setValue(247)

        self.kind_combo = QComboBox(self)
        for label, kind in _KINDS:
            self.kind_combo.addItem(label, kind.value)

        self.address_spin = QSpinBox(self)
        self.address_spin.setRange(0, 65535)

        self.count_spin = QSpinBox(self)
        self.count_spin.setRange(1, 2000)
        self.count_spin.setValue(1)

        self.timeout_spin = QDoubleSpinBox(self)
        self.timeout_spin.setRange(0.05, 30.0)
        self.timeout_spin.setDecimals(2)
        self.timeout_spin.setSingleStep(0.05)
        self.timeout_spin.setValue(0.2)
        self.timeout_spin.setSuffix(" с")

        form = QFormLayout()
        form.addRow("Адрес с:", self.start_spin)
        form.addRow("Адрес по:", self.end_spin)
        form.addRow("Область проверки:", self.kind_combo)
        form.addRow("Адрес регистра:", self.address_spin)
        form.addRow("Количество:", self.count_spin)
        form.addRow("Таймаут ответа:", self.timeout_spin)

        self.start_button = QPushButton("Сканировать", self)
        self.stop_button = QPushButton("Остановить", self)
        self.stop_button.setEnabled(False)
        self.export_button = QPushButton("Экспорт CSV", self)
        self.export_button.setEnabled(False)

        buttons = QHBoxLayout()
        buttons.addWidget(self.start_button)
        buttons.addWidget(self.stop_button)
        buttons.addWidget(self.export_button)
        buttons.addStretch(1)

        self.progress = QProgressBar(self)
        self.progress.setRange(0, 100)
        self.progress.setValue(0)

        self.status = QLabel("Готово", self)

        self.table = QTableWidget(0, 5, self)
        self.table.setHorizontalHeaderLabels(
            ["Адрес", "Статус", "Код исключения", "Время, мс", "Подробности"]
        )
        header = self.table.horizontalHeader()
        for column in range(4):
            header.setSectionResizeMode(
                column, QHeaderView.ResizeMode.ResizeToContents
            )
        header.setSectionResizeMode(4, QHeaderView.ResizeMode.Stretch)
        self.table.setEditTriggers(
            QAbstractItemView.EditTrigger.NoEditTriggers
        )
        self.table.setSelectionBehavior(
            QAbstractItemView.SelectionBehavior.SelectRows
        )

        form_group = QGroupBox("Диапазон и проверка", self)
        form_group.setLayout(form)

        layout = QVBoxLayout(self)
        layout.addWidget(form_group)
        layout.addLayout(buttons)
        layout.addWidget(self.progress)
        layout.addWidget(self.status)
        layout.addWidget(self.table, 1)

        self.start_button.clicked.connect(self._start_scan)
        self.stop_button.clicked.connect(self._stop_scan)
        self.export_button.clicked.connect(self._export_csv)

    def _set_running(self, running: bool) -> None:
        self.start_button.setEnabled(not running)
        self.stop_button.setEnabled(running)
        self.start_spin.setEnabled(not running)
        self.end_spin.setEnabled(not running)
        self.kind_combo.setEnabled(not running)
        self.address_spin.setEnabled(not running)
        self.count_spin.setEnabled(not running)
        self.timeout_spin.setEnabled(not running)

    def _start_scan(self) -> None:
        if self._handle is not None:
            return
        start = self.start_spin.value()
        end = self.end_spin.value()
        if end < start:
            self._show_error("Конец диапазона меньше начала")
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

        config = ScanConfig(
            unit_start=start,
            unit_end=end,
            kind=RegisterKind(self.kind_combo.currentData()),
            address=self.address_spin.value(),
            count=self.count_spin.value(),
            timeout=float(self.timeout_spin.value()),
        )
        self._results = []
        self.table.setRowCount(0)
        self.progress.setValue(0)
        self.export_button.setEnabled(False)

        handle = self.ctx.tasks.create(
            lambda tctx: self._scan_task(tctx, client, config),
            name="modbus-scan",
        )
        self._handle = handle
        handle.progress.connect(self._on_progress)
        handle.result.connect(self._on_result)
        handle.error.connect(self._on_error)
        handle.finished.connect(self._on_finished)
        self._set_running(True)
        self.status.setText("Сканирование…")
        self.ctx.logger.info(
            "Сканер Modbus: адреса %d..%d, %s, адрес=%d, таймаут=%.2f с",
            config.unit_start,
            config.unit_end,
            config.kind.value,
            config.address,
            config.timeout,
        )
        handle.start()

    def _scan_task(
        self, tctx: TaskContext, client, config: ScanConfig
    ) -> list[ScanResult]:
        return scan_units(
            client,
            config,
            progress=lambda current, total, text: tctx.progress(
                current, total, text
            ),
            is_cancelled=lambda: tctx.is_cancelled,
        )

    def _stop_scan(self) -> None:
        if self._handle is None:
            return
        self._handle.cancel()
        self.stop_button.setEnabled(False)
        self.status.setText("Остановка…")

    def _on_progress(self, current: int, total: int, text: str) -> None:
        percent = int(current * 100 / total) if total else 0
        self.progress.setValue(percent)
        self.status.setText(text)

    def _on_result(self, results: list[ScanResult]) -> None:
        self._results = list(results)
        self.table.setRowCount(0)
        brush_found = QBrush(QColor("#1b5e20"))
        brush_exception = QBrush(QColor("#e65100"))
        brush_failed = QBrush(QColor("#757575"))

        for result in results:
            row = self.table.rowCount()
            self.table.insertRow(row)
            if result.ok and result.exception_code is not None:
                status = "Ответ-исключение"
                brush = brush_exception
            elif result.ok:
                status = "Найдено"
                brush = brush_found
            else:
                status = "Нет ответа"
                brush = brush_failed
            cells = [
                str(result.unit_id),
                status,
                str(result.exception_code)
                if result.exception_code is not None
                else "—",
                f"{result.elapsed_ms:.1f}",
                result.detail,
            ]
            for column, text in enumerate(cells):
                item = QTableWidgetItem(text)
                if column in (0, 1):
                    item.setForeground(brush)
                self.table.setItem(row, column, item)

        found = sum(1 for item in results if item.ok)
        cancelled = self._handle is not None and self._handle.is_cancelled
        if cancelled:
            self.status.setText(
                f"Сканирование остановлено: проверено {len(results)}, найдено {found}"
            )
        else:
            self.progress.setValue(100)
            self.status.setText(
                f"Сканирование завершено: найдено {found} из {len(results)}"
            )
        self.export_button.setEnabled(bool(results))
        self.ctx.logger.info(
            "Сканер Modbus: проверено %d адресов, найдено %d",
            len(results),
            found,
        )

    def _on_error(self, message: str, exc: object) -> None:
        self._show_error(message)

    def _on_finished(self) -> None:
        self._handle = None
        self._set_running(False)

    def _export_csv(self) -> None:
        if not self._results:
            return
        path, _ = QFileDialog.getSaveFileName(
            self,
            "Экспорт результатов сканирования",
            "modbus_scan.csv",
            "CSV (*.csv)",
        )
        if not path:
            return
        try:
            with open(path, "w", newline="", encoding="utf-8-sig") as file:
                writer = csv.writer(file, delimiter=";")
                writer.writerow(
                    [
                        "Адрес",
                        "Статус",
                        "Код исключения",
                        "Время, мс",
                        "Подробности",
                    ]
                )
                for result in self._results:
                    if result.ok and result.exception_code is not None:
                        status = "Ответ-исключение"
                    elif result.ok:
                        status = "Найдено"
                    else:
                        status = "Нет ответа"
                    writer.writerow(
                        [
                            result.unit_id,
                            status,
                            result.exception_code
                            if result.exception_code is not None
                            else "",
                            f"{result.elapsed_ms:.1f}",
                            result.detail,
                        ]
                    )
        except OSError as exc:
            self._show_error(f"Не удалось сохранить CSV: {exc}")
            return
        self.ctx.logger.info("Результаты сканирования сохранены: %s", path)
        self.status.setText(f"Сохранено: {path}")

    def _show_error(self, message: str) -> None:
        self.status.setText(f"Ошибка: {message}")
        self.ctx.logger.error("Сканер Modbus: %s", message)
