"""Главное окно приложения."""

from __future__ import annotations

import logging

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QDockWidget,
    QLabel,
    QMainWindow,
    QPlainTextEdit,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from mbtools.core.plugin import AppContext, PluginTab
from mbtools.core.registry import PluginLoadReport


class _LogEmitter(QObject):
    record = Signal(str)


class QtLogHandler(logging.Handler):
    """Обработчик logging, передающий записи в виджет журнала."""

    def __init__(self) -> None:
        super().__init__()
        self.emitter = _LogEmitter()
        self.setFormatter(
            logging.Formatter(
                "%(asctime)s  %(levelname)-7s  %(message)s", datefmt="%H:%M:%S"
            )
        )

    def emit(self, record: logging.LogRecord) -> None:
        try:
            text = self.format(record)
        except Exception:  # noqa: BLE001 — журнал не должен ломать приложение
            text = record.getMessage()
        self.emitter.record.emit(text)


class MainWindow(QMainWindow):
    """Главное окно: вкладки плагинов и панель журнала."""

    def __init__(self, ctx: AppContext) -> None:
        super().__init__()
        self.ctx = ctx
        self.setWindowTitle(f"MB Tools {ctx.app_version}")
        self.resize(1200, 800)

        self.tabs = QTabWidget(self)
        self.tabs.setDocumentMode(True)
        self.setCentralWidget(self.tabs)

        self._log_handler: QtLogHandler | None = None
        self._setup_log_dock()
        self._install_log_handler()
        self.statusBar().showMessage("Готово")

    def _setup_log_dock(self) -> None:
        self.log_view = QPlainTextEdit(self)
        self.log_view.setReadOnly(True)
        self.log_view.setMaximumBlockCount(5000)
        font = QFont("Consolas")
        font.setPointSize(9)
        self.log_view.setFont(font)

        dock = QDockWidget("Журнал", self)
        dock.setObjectName("logDock")
        dock.setWidget(self.log_view)
        dock.setAllowedAreas(
            Qt.DockWidgetArea.BottomDockWidgetArea
            | Qt.DockWidgetArea.RightDockWidgetArea
        )
        self.addDockWidget(Qt.DockWidgetArea.BottomDockWidgetArea, dock)
        self.log_dock = dock

    def _install_log_handler(self) -> None:
        handler = QtLogHandler()
        handler.emitter.record.connect(self.log_view.appendPlainText)
        self.ctx.logger.addHandler(handler)
        self._log_handler = handler

    def apply_plugins(self, report: PluginLoadReport) -> None:
        logger = self.ctx.logger
        for source, error in report.failed:
            logger.error("Плагин не загружен (%s): %s", source, error)

        added = 0
        for loaded in report.loaded:
            plugin = loaded.plugin
            try:
                tabs = plugin.create_tabs(self.ctx)
            except Exception:  # noqa: BLE001 — ошибка плагина не роняет приложение
                logger.exception(
                    "Плагин «%s» (%s): ошибка создания вкладок",
                    plugin.title,
                    loaded.source,
                )
                continue

            for tab in tabs:
                if not isinstance(tab, PluginTab) or not isinstance(
                    tab.widget, QWidget
                ):
                    logger.error(
                        "Плагин «%s»: create_tabs должен возвращать список PluginTab",
                        plugin.title,
                    )
                    continue
                self.tabs.addTab(tab.widget, tab.title)
                added += 1

            logger.info(
                "Загружен плагин «%s» (id=%s, %s): вкладок — %d",
                plugin.title,
                plugin.id,
                loaded.source,
                len(tabs),
            )

        if added == 0:
            self._add_empty_page()
        self.statusBar().showMessage(
            f"Плагинов загружено: {len(report.loaded)}, вкладок: {added}"
        )

    def _add_empty_page(self) -> None:
        page = QWidget(self)
        layout = QVBoxLayout(page)
        label = QLabel(
            "Плагины протоколов не найдены.\n"
            "Установите пакет с плагином или добавьте .py-файл плагина "
            "в папку plugins рядом с приложением.",
            page,
        )
        label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        label.setWordWrap(True)
        layout.addWidget(label)
        self.tabs.addTab(page, "Нет плагинов")

    def closeEvent(self, event) -> None:  # noqa: N802 — имя метода из Qt
        if self._log_handler is not None:
            self.ctx.logger.removeHandler(self._log_handler)
            self._log_handler = None
        self.ctx.tasks.shutdown(3000)
        super().closeEvent(event)
