"""Tests for the progress dialog of tasks"""
import threading
import time

import pytest

from dckit.progress import TaskProgress


def test_run_returns_result_and_shows_dialog(qtbot):
    """The function runs in a thread and the dialog is shown"""
    def func(a, b=0):
        time.sleep(0.3)
        return a + b, threading.current_thread().name

    with TaskProgress(None, "Adding numbers", show_after=0) as prog:
        qtbot.addWidget(prog)
        result, thread_name = prog.run(func, 1, b=2, step="adding")
        assert prog.isVisible()
        assert prog.label_step.text() == "adding"
        # indeterminate progress bar
        assert prog.progress_bar.maximum() == 0
    assert result == 3
    assert thread_name == "DCKitTask"
    assert not prog.isVisible()


def test_run_not_shown_for_fast_tasks(qtbot):
    """The dialog is not shown if the task finishes quickly"""
    with TaskProgress(None, "Fast", show_after=10) as prog:
        qtbot.addWidget(prog)
        prog.run(time.sleep, 0.1)
        assert not prog.isVisible()


def test_run_raises_exception(qtbot):
    """Exceptions in the thread are raised again"""
    def func():
        raise ValueError("Peter Pan")

    with TaskProgress(None, "Failing") as prog:
        qtbot.addWidget(prog)
        with pytest.raises(ValueError, match="Peter Pan") as exc_info:
            prog.run(func)
    # the traceback includes the function that raised the exception
    assert exc_info.traceback[-1].name == "func"


def test_run_with_progress(qtbot):
    """A function returning the progress gives a determinate progress bar"""
    values = []
    with TaskProgress(None, "Progress", show_after=0) as prog:
        qtbot.addWidget(prog)
        prog.progress_bar.valueChanged.connect(values.append)
        prog.run(time.sleep, 0.2, progress=lambda: 0.5)
        assert prog.progress_bar.maximum() == 1000
        assert prog.progress_bar.value() == 500
    assert 500 in values


def test_next_item(qtbot, tmp_path):
    """The current item and the number of processed items are shown"""
    with TaskProgress(None, "Items", count=4) as prog:
        qtbot.addWidget(prog)
        prog.next_item(tmp_path / "M1_data.rtdc")
        assert prog.label_item.text() == "1 of 4: M1_data.rtdc"
        assert prog.progress_bar.value() == 0
        prog.next_item("M2_data.rtdc")
        assert prog.label_item.text() == "2 of 4: M2_data.rtdc"
        assert prog.progress_bar.value() == 250


def test_next_item_single(qtbot):
    """For a single item, the number of items is not shown"""
    with TaskProgress(None, "Joining") as prog:
        qtbot.addWidget(prog)
        prog.next_item("joined.rtdc")
        assert prog.label_item.text() == "joined.rtdc"
