"""Фоновые задачи: QThread, прогресс, результат, ошибка, отмена."""

from __future__ import annotations

import logging
import threading
from typing import Any, Callable

from PySide6.QtCore import QObject, QThread, Signal

logger = logging.getLogger(__name__)


class TaskContext:
    """Интерфейс задачи: прогресс, сообщения и признак отмены."""

    def __init__(self, worker: "_Worker") -> None:
        self._worker = worker

    @property
    def is_cancelled(self) -> bool:
        return self._worker.is_cancelled

    def progress(self, current: int, total: int, text: str = "") -> None:
        self._worker.progress.emit(current, total, text)

    def message(self, text: str) -> None:
        self._worker.message.emit(text)

    def data(self, value: object) -> None:
        """Отправить в UI порцию данных (например, снимок опроса)."""
        self._worker.data.emit(value)


class _Worker(QObject):
    progress = Signal(int, int, str)
    message = Signal(str)
    data = Signal(object)
    result = Signal(object)
    error = Signal(str, object)
    done = Signal()

    def __init__(self, fn: Callable[[TaskContext], Any]) -> None:
        super().__init__()
        self._fn = fn
        self._cancel_event = threading.Event()

    @property
    def is_cancelled(self) -> bool:
        return self._cancel_event.is_set()

    def cancel(self) -> None:
        self._cancel_event.set()

    def run(self) -> None:
        try:
            value = self._fn(TaskContext(self))
        except Exception as exc:  # noqa: BLE001 — задача не должна ронять поток
            logger.exception("Фоновая задача завершилась с ошибкой")
            self.error.emit(str(exc) or type(exc).__name__, exc)
        else:
            self.result.emit(value)
        finally:
            self.done.emit()


class TaskHandle(QObject):
    """Управление одной фоновой задачей и её сигналы."""

    progress = Signal(int, int, str)
    message = Signal(str)
    data = Signal(object)
    result = Signal(object)
    error = Signal(str, object)
    finished = Signal()

    def __init__(self, fn: Callable[[TaskContext], Any], *, name: str = "") -> None:
        super().__init__()
        self.name = name
        self._fn = fn
        self._worker: _Worker | None = None
        self._thread: QThread | None = None
        self._started = False

    @property
    def is_cancelled(self) -> bool:
        return self._worker is not None and self._worker.is_cancelled

    def cancel(self) -> None:
        if self._worker is not None:
            self._worker.cancel()

    def start(self) -> None:
        if self._started:
            raise RuntimeError("Задача уже запущена")
        self._started = True

        thread = QThread()
        thread.setObjectName(f"mbtools-task-{self.name or 'task'}")
        worker = _Worker(self._fn)
        worker.moveToThread(thread)
        self._worker = worker
        self._thread = thread

        thread.started.connect(worker.run)
        worker.progress.connect(self.progress)
        worker.message.connect(self.message)
        worker.data.connect(self.data)
        worker.result.connect(self.result)
        worker.error.connect(self.error)
        worker.done.connect(thread.quit)
        worker.done.connect(worker.deleteLater)
        worker.done.connect(self._on_done)
        thread.finished.connect(thread.deleteLater)
        thread.start()

    def _on_done(self) -> None:
        self.finished.emit()

    def wait(self, timeout_ms: int = 3000) -> bool:
        thread = self._thread
        if thread is None or not thread.isRunning():
            return True
        return thread.wait(timeout_ms)


class TaskRunner(QObject):
    """Запуск фоновых задач и контроль их завершения при выходе."""

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._active: set[TaskHandle] = set()

    def create(
        self,
        fn: Callable[[TaskContext], Any],
        *,
        name: str = "",
    ) -> TaskHandle:
        """Создать задачу, не запуская её (чтобы подключить сигналы)."""
        handle = TaskHandle(fn, name=name)
        handle.finished.connect(lambda h=handle: self._forget(h))
        self._active.add(handle)
        return handle

    def run(self, fn: Callable[[TaskContext], Any], *, name: str = "") -> TaskHandle:
        handle = self.create(fn, name=name)
        handle.start()
        return handle

    def _forget(self, handle: TaskHandle) -> None:
        self._active.discard(handle)

    def cancel_all(self) -> None:
        for handle in list(self._active):
            handle.cancel()

    def shutdown(self, timeout_ms: int = 3000) -> None:
        handles = list(self._active)
        for handle in handles:
            handle.cancel()
        for handle in handles:
            handle.wait(timeout_ms)
