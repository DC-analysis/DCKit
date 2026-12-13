"""Progress dialog for tasks that take a while"""
import pathlib
import threading
import time

from PyQt6 import QtCore, QtGui, QtWidgets


class TaskProgress(QtWidgets.QDialog):
    """Modal dialog telling the user that a task is running

    Use it as a context manager. Long-running functions are executed
    in a separate thread with :func:`TaskProgress.run`, so that the
    dialog keeps being updated. The dialog is only shown if the task
    takes longer than `show_after` seconds.

    The progress bar shows

    - the progress of :func:`TaskProgress.run` if a function returning
      the progress was given,
    - an indeterminate (busy) progress bar during
      :func:`TaskProgress.run` otherwise, and
    - the number of items processed so far (see
      :func:`TaskProgress.next_item`) outside of
      :func:`TaskProgress.run`.
    """

    def __init__(self, parent, title, count=0, show_after=0.5):
        """
        Parameters
        ----------
        parent: QtWidgets.QWidget
            Parent widget
        title: str
            Description of the task, e.g. "Compressing .rtdc files"
        count: int
            Number of items (e.g. files) processed in the task
        show_after: float
            Only show the dialog if the task takes longer than this
            many seconds
        """
        super().__init__(parent)
        self.setWindowTitle("DCKit")
        self.setWindowModality(QtCore.Qt.WindowModality.ApplicationModal)
        # no close button (the task cannot be aborted)
        self.setWindowFlags(QtCore.Qt.WindowType.Dialog
                            | QtCore.Qt.WindowType.CustomizeWindowHint
                            | QtCore.Qt.WindowType.WindowTitleHint)
        self.setMinimumWidth(400)

        self.label_title = QtWidgets.QLabel(title)
        font = self.label_title.font()
        font.setBold(True)
        self.label_title.setFont(font)
        self.label_item = QtWidgets.QLabel()
        self.label_step = QtWidgets.QLabel()
        self.progress_bar = QtWidgets.QProgressBar()
        self.progress_bar.setTextVisible(False)
        layout = QtWidgets.QVBoxLayout(self)
        layout.addWidget(self.label_title)
        layout.addWidget(self.label_item)
        layout.addWidget(self.label_step)
        layout.addWidget(self.progress_bar)

        self.count = count
        self.index = 0
        self.show_after = show_after
        self.time_start = time.monotonic()
        self.set_progress(0)
        self.label_item.setVisible(False)
        self.label_step.setVisible(False)

    def __enter__(self):
        QtWidgets.QApplication.setOverrideCursor(
            QtGui.QCursor(QtCore.Qt.CursorShape.WaitCursor))
        return self

    def __exit__(self, exc_type, exc_value, tb):
        QtWidgets.QApplication.restoreOverrideCursor()
        self.done(0)
        self.deleteLater()

    def closeEvent(self, a0):
        """Ignore attempts to close the dialog (e.g. Alt+F4)"""
        if a0 is not None:
            a0.ignore()

    def keyPressEvent(self, a0):
        """Ignore the Escape key (which would close the dialog)"""
        if a0 is not None and a0.key() == QtCore.Qt.Key.Key_Escape:
            a0.ignore()
        else:
            super().keyPressEvent(a0)

    def next_item(self, name):
        """Start processing the next item

        Parameters
        ----------
        name: str or pathlib.Path
            Name of the item, e.g. a file name (only the name of a
            path is shown)
        """
        self.index += 1
        name = pathlib.Path(name).name
        if self.count > 1:
            text = f"{self.index} of {self.count}: {name}"
        else:
            text = f"{name}"
        self.label_item.setText(text)
        self.label_item.setVisible(True)
        self.set_step("")
        self.set_progress((self.index - 1) / max(self.count, 1))
        self.update_dialog()

    def run(self, func, *args, step="", progress=None, **kwargs):
        """Call `func(*args, **kwargs)` in a thread and return its result

        Exceptions raised by `func` are raised again.

        Parameters
        ----------
        func: callable
            Function to call; it must not access any Qt widgets
        step: str
            Description of what the function does (shown in the dialog)
        progress: callable
            Function returning the progress of `func` in the interval
            [0, 1]; if not given, an indeterminate progress bar is shown
        """
        self.set_step(step)
        result = {}

        def target():
            try:
                result["value"] = func(*args, **kwargs)
            except BaseException as exc:
                result["error"] = exc

        thread = threading.Thread(target=target, name="DCKitTask",
                                  daemon=True)
        thread.start()
        while thread.is_alive():
            self.set_progress(progress() if progress is not None else None)
            self.update_dialog()
            thread.join(0.05)
        if "error" in result:
            raise result["error"]
        return result["value"]

    def set_progress(self, value):
        """Set the progress (interval [0, 1]; None for indeterminate)"""
        if value is None:
            self.progress_bar.setRange(0, 0)
        else:
            self.progress_bar.setRange(0, 1000)
            self.progress_bar.setValue(int(min(max(value, 0), 1) * 1000))

    def set_step(self, step):
        """Describe what is currently being done (e.g. "repacking")"""
        self.label_step.setText(step)
        self.label_step.setVisible(bool(step))

    def update_dialog(self):
        """Show the dialog (if necessary) and process Qt events"""
        if (not self.isVisible()
                and time.monotonic() - self.time_start > self.show_after):
            self.show()
        if self.isVisible():
            # The modal dialog blocks user input to the main window.
            flags = QtCore.QEventLoop.ProcessEventsFlag.AllEvents
        else:
            # Do not allow the user to start other tasks in the meantime.
            flags = QtCore.QEventLoop.ProcessEventsFlag.ExcludeUserInputEvents
        QtWidgets.QApplication.processEvents(flags, 50)
