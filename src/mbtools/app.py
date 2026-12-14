"""Сборка и запуск приложения."""

from __future__ import annotations

import logging
import os
import sys

from PySide6.QtWidgets import QApplication

from . import __version__
from .core.logging_setup import setup_logging
from .core.paths import resolve_base_dir, resolve_data_dir
from .core.plugin import AppContext
from .core.registry import PluginRegistry
from .core.tasks import TaskRunner
from .ui.main_window import MainWindow


def create_app(
    argv: list[str] | None = None,
) -> tuple[QApplication, MainWindow]:
    """Создать QApplication, контекст, главное окно и загрузить плагины."""
    existing = QApplication.instance()
    app = existing if isinstance(existing, QApplication) else QApplication(
        argv if argv is not None else sys.argv
    )
    app.setApplicationName("MB_Tools")
    app.setApplicationDisplayName("MB Tools")
    app.setOrganizationName("MB_Tools")

    data_dir = resolve_data_dir()
    log_file = setup_logging(data_dir)
    logger = logging.getLogger("mbtools")
    logger.info("Запуск MB Tools %s", __version__)
    logger.debug("Файл журнала: %s", log_file)

    base_dir = resolve_base_dir()
    plugins_dir = base_dir / "plugins"

    ctx = AppContext(
        app_version=__version__,
        base_dir=base_dir,
        data_dir=data_dir,
        plugins_dir=plugins_dir,
        logger=logger,
        tasks=TaskRunner(),
    )

    window = MainWindow(ctx)
    report = PluginRegistry(plugins_dir=plugins_dir).load_all()
    window.apply_plugins(report)
    return app, window


def _self_test(argv: list[str]) -> int:
    """Быстрая проверка запуска и загрузки плагинов (для сборки)."""
    from PySide6.QtCore import QTimer

    app, window = create_app(argv)
    window.show()
    titles = [window.tabs.tabText(i) for i in range(window.tabs.count())]
    logging.getLogger("mbtools").info(
        "Самопроверка: вкладки %s", titles
    )
    ok = {"Modbus RTU (COM)", "Modbus TCP", "MQTT"}.issubset(set(titles))
    QTimer.singleShot(200, app.quit)
    app.exec()
    window.close()
    return 0 if ok else 2


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv if argv is None else argv)
    if "--self-test" in args:
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        args = [arg for arg in args if arg != "--self-test"]
        return _self_test(args)
    app, window = create_app(args)
    window.show()
    return app.exec()
