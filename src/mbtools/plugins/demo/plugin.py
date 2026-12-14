"""Тестовый плагин: проверяет загрузку вкладки и работу фоновых задач."""

from __future__ import annotations

import time

from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from mbtools.core.plugin import AppContext, PluginTab, ProtocolPlugin
from mbtools.core.tasks import TaskContext, TaskHandle


class DemoTab(QWidget):
    """Вкладка с запуском тестовой фоновой задачи."""

    def __init__(self, ctx: AppContext) -> None:
        super().__init__()
        self.ctx = ctx
        self._handle: TaskHandle | None = None

        title = QLabel("Проверка плагинной системы", self)
        title_font = title.font()
        title_font.setPointSize(title_font.pointSize() + 3)
        title_font.setBold(True)
        title.setFont(title_font)

        description = QLabel(
            "Этот тестовый плагин загружается через точку входа mbtools.plugins. "
            "Кнопка запускает фоновую задачу через TaskRunner: прогресс, сообщения, "
            "результат и отмена.",
            self,
        )
        description.setWordWrap(True)

        self.start_button = QPushButton("Запустить тестовую задачу", self)
        self.cancel_button = QPushButton("Отмена", self)
        self.cancel_button.setEnabled(False)

        self.progress = QProgressBar(self)
        self.progress.setRange(0, 100)
        self.progress.setValue(0)

        self.status = QLabel("Ожидание", self)

        buttons = QHBoxLayout()
        buttons.addWidget(self.start_button)
        buttons.addWidget(self.cancel_button)
        buttons.addStretch(1)

        layout = QVBoxLayout(self)
        layout.addWidget(title)
        layout.addWidget(description)
        layout.addLayout(buttons)
        layout.addWidget(self.progress)
        layout.addWidget(self.status)
        layout.addStretch(1)

        self.start_button.clicked.connect(self._start_task)
        self.cancel_button.clicked.connect(self._cancel_task)

    def _start_task(self) -> None:
        if self._handle is not None:
            return

        handle = self.ctx.tasks.create(self._demo_task, name="demo")
        self._handle = handle
        handle.progress.connect(self._on_progress)
        handle.message.connect(self._on_message)
        handle.result.connect(self._on_result)
        handle.error.connect(self._on_error)
        handle.finished.connect(self._on_finished)

        self.start_button.setEnabled(False)
        self.cancel_button.setEnabled(True)
        self.progress.setValue(0)
        self.status.setText("Выполняется…")
        handle.start()

    def _cancel_task(self) -> None:
        if self._handle is None:
            return
        self._handle.cancel()
        self.cancel_button.setEnabled(False)
        self.status.setText("Отмена…")

    def _demo_task(self, tctx: TaskContext) -> str:
        total = 40
        for step in range(1, total + 1):
            if tctx.is_cancelled:
                return "Отменено"
            time.sleep(0.05)
            tctx.progress(step, total, f"Шаг {step} из {total}")
            if step % 10 == 0:
                tctx.message(f"Выполнено {step} из {total}")
        return "Задача завершена"

    def _on_progress(self, current: int, total: int, text: str) -> None:
        percent = int(current * 100 / total) if total else 0
        self.progress.setValue(percent)
        self.progress.setFormat(f"{percent}% — {text}")

    def _on_message(self, text: str) -> None:
        self.ctx.logger.info("Демо-задача: %s", text)

    def _on_result(self, value: object) -> None:
        self.status.setText(f"Результат: {value}")
        if value == "Задача завершена":
            self.progress.setValue(100)
        elif value == "Отменено":
            self.progress.setFormat("Отменено")

    def _on_error(self, message: str, exc: object) -> None:
        self.status.setText(f"Ошибка: {message}")

    def _on_finished(self) -> None:
        self._handle = None
        self.start_button.setEnabled(True)
        self.cancel_button.setEnabled(False)


class DemoPlugin(ProtocolPlugin):
    api_version = 1
    id = "demo"
    title = "Демо"
    order = 900

    def create_tabs(self, ctx: AppContext) -> list[PluginTab]:
        return [PluginTab(title="Демо плагина", widget=DemoTab(ctx))]
