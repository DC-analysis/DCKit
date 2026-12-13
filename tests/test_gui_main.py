"""Tests for the main window (dialogs, table, exception hook)"""
import pathlib

from PyQt6 import QtCore, QtGui, QtWidgets
from PyQt6.QtWidgets import QDialog, QMessageBox

from dckit import main
from dckit.main import DCKit

from helper_methods import retrieve_data


def drop_paths(mw, paths):
    """Drag and drop paths onto the main window"""
    mime_data = QtCore.QMimeData()
    mime_data.setUrls([QtCore.QUrl.fromLocalFile(str(pp)) for pp in paths])
    pos = QtCore.QPointF(10, 10)
    action = QtCore.Qt.DropAction.CopyAction
    button = QtCore.Qt.MouseButton.LeftButton
    modifier = QtCore.Qt.KeyboardModifier.NoModifier
    enter = QtGui.QDragEnterEvent(
        pos.toPoint(), action, mime_data, button, modifier)
    mw.dragEnterEvent(enter)
    assert enter.isAccepted()
    drop = QtGui.QDropEvent(pos, action, mime_data, button, modifier)
    mw.dropEvent(drop)


def test_drop_files_and_folders(qtbot, monkeypatch):
    """Dropped data files and the data in dropped folders are added"""
    monkeypatch.setattr(QMessageBox, "exec", lambda self: None)
    mw = DCKit()
    qtbot.addWidget(mw)
    path_rtdc = pathlib.Path(retrieve_data("rtdc_data_hdf5_rtfdc.zip"))
    path_tdms = pathlib.Path(retrieve_data("rtdc_data_traces_video.zip"))
    path_other = path_rtdc.with_name("notes.txt")
    path_other.write_text("not RT-DC data")
    drop_paths(mw, [path_rtdc, path_other, path_tdms.parent])
    qtbot.waitUntil(lambda: mw.ui.tableWidget.rowCount() == 2)
    assert mw.pathlist == [path_rtdc, path_tdms]


def test_drop_without_data(qtbot, monkeypatch):
    """Dropping files without RT-DC data shows a message"""
    messages = []
    monkeypatch.setattr(QMessageBox, "exec",
                        lambda self: messages.append(self.text()))
    mw = DCKit()
    qtbot.addWidget(mw)
    path_other = pathlib.Path(retrieve_data("rtdc_data_hdf5_rtfdc.zip")
                              ).with_name("notes.txt")
    path_other.write_text("not RT-DC data")
    drop_paths(mw, [path_other])
    qtbot.waitUntil(lambda: len(messages) == 1)
    assert messages[0].startswith("No RT-DC data")
    assert mw.ui.tableWidget.rowCount() == 0


def test_excepthook_copy_to_clipboard(qtbot, monkeypatch):
    """"Copy text && Close" copies the traceback to the clipboard"""
    monkeypatch.setattr(QMessageBox, "exec", lambda self: None)
    monkeypatch.setattr(
        QMessageBox, "clickedButton",
        lambda self: next(b for b in self.buttons() if "Copy" in b.text()))
    cb = QtWidgets.QApplication.clipboard()
    cb.setText("nothing")
    try:
        raise ValueError("Peter Pan")
    except ValueError as exc:
        main.excepthook(ValueError, exc, exc.__traceback__)
    text = cb.text()
    assert text.startswith("Unhandled exception in DCKit version")
    assert "ValueError: Peter Pan" in text


def test_excepthook_close(qtbot, monkeypatch):
    """"Close" does not touch the clipboard"""
    monkeypatch.setattr(QMessageBox, "exec", lambda self: None)
    monkeypatch.setattr(
        QMessageBox, "clickedButton",
        lambda self: next(b for b in self.buttons() if b.text() == "Close"))
    cb = QtWidgets.QApplication.clipboard()
    cb.setText("nothing")
    try:
        raise ValueError("Peter Pan")
    except ValueError as exc:
        main.excepthook(ValueError, exc, exc.__traceback__)
    assert cb.text() == "nothing"


def test_integrity_check_button(qtbot, monkeypatch):
    """Clicking the button of a dataset runs the integrity check"""
    # accept the dialog immediately
    monkeypatch.setattr(QDialog, "exec", lambda self: self.done(1))
    mw = DCKit()
    qtbot.addWidget(mw)
    mw.append_paths([retrieve_data("rtdc_data_hdf5_rtfdc.zip")])
    btn = mw.integrity_buttons[0]
    assert btn.text() == "run check"
    btn.click()
    assert btn.text() in ["passed", "tolerable", "failed"]
    assert btn.styleSheet().startswith("color: #")


def test_sample_name_reset_when_empty(qtbot):
    """An empty sample name is reset to the sample name of the dataset"""
    mw = DCKit()
    qtbot.addWidget(mw)
    mw.append_paths([retrieve_data("rtdc_data_hdf5_rtfdc.zip")])
    mw.ui.tableWidget.setCurrentCell(0, 3)
    mw.get_table_item(0, 3).setText("")
    assert mw.get_table_text(0, 3) == "calibration_beads"


def test_software_dialog(qtbot, monkeypatch):
    texts = []
    monkeypatch.setattr(QMessageBox, "information",
                        lambda parent, title, text: texts.append(text))
    mw = DCKit()
    qtbot.addWidget(mw)
    mw.on_action_software()
    assert len(texts) == 1
    assert "- dclab " in texts[0]
    assert "- PyQt6 " in texts[0]
    assert "(Qt 6." in texts[0]


def test_update_available_message(qtbot, monkeypatch):
    texts = []
    monkeypatch.setattr(QMessageBox, "exec",
                        lambda self: texts.append(self.text()))
    mw = DCKit()
    qtbot.addWidget(mw)
    mdict = {"version": "99.0.0",
             "releases url": "https://github.com/DC-analysis/DCKit/releases",
             "binary url": None}
    mw.on_action_check_update_finished(mdict)
    mdict["binary url"] = "https://example.com/DCKit_99.0.0_setup.exe"
    mw.on_action_check_update_finished(mdict)
    assert "pip install --upgrade dckit" in texts[0]
    assert "https://example.com/DCKit_99.0.0_setup.exe" in texts[1]
