from __future__ import annotations

import time

from PySide6.QtCore import QEventLoop, QTimer

from mbtools.core.tasks import TaskRunner


def _wait_for(handle, timeout_ms: int = 3000) -> None:
    loop = QEventLoop()
    handle.finished.connect(loop.quit)
    QTimer.singleShot(timeout_ms, loop.quit)
    loop.exec()


def test_task_result_progress_and_messages(qapp) -> None:
    runner = TaskRunner()
    results: list[object] = []
    progress: list[tuple[int, int, str]] = []
    messages: list[str] = []

    def work(ctx):
        ctx.progress(1, 2, "первый")
        ctx.message("привет")
        return 42

    handle = runner.create(work, name="test")
    handle.result.connect(results.append)
    handle.progress.connect(lambda c, t, text: progress.append((c, t, text)))
    handle.message.connect(messages.append)
    handle.start()
    _wait_for(handle)

    assert results == [42]
    assert progress == [(1, 2, "первый")]
    assert messages == ["привет"]
    runner.shutdown(1000)


def test_task_error_is_reported(qapp) -> None:
    runner = TaskRunner()
    errors: list[tuple[str, object]] = []

    def work(ctx):
        raise ValueError("ошибка задачи")

    handle = runner.create(work)
    handle.error.connect(lambda text, exc: errors.append((text, exc)))
    handle.start()
    _wait_for(handle)

    assert len(errors) == 1
    assert errors[0][0] == "ошибка задачи"
    assert isinstance(errors[0][1], ValueError)
    runner.shutdown(1000)


def test_task_can_be_cancelled(qapp) -> None:
    runner = TaskRunner()
    results: list[object] = []

    def work(ctx):
        for _ in range(200):
            if ctx.is_cancelled:
                return "cancelled"
            time.sleep(0.01)
        return "done"

    handle = runner.create(work)
    handle.result.connect(results.append)
    handle.start()
    QTimer.singleShot(50, handle.cancel)
    _wait_for(handle)

    assert results == ["cancelled"]
    runner.shutdown(1000)
