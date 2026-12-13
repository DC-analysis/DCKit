"""Tests for the compression options (#26)"""
import pathlib
import shutil

import h5py
from PyQt6 import QtCore
from PyQt6.QtWidgets import QDialog, QMessageBox
import pytest

from dckit import history
from dckit.dlg_compress import CompressDialog
from dckit.main import DCKit

from helper_methods import retrieve_data


SETTINGS_KEYS = ["compress/replace",
                 "compress/output directory",
                 "compress/preserve structure",
                 "compress/custom name",
                 "compress/name components"]


@pytest.fixture(autouse=True)
def no_message_boxes(monkeypatch):
    monkeypatch.setattr(QMessageBox, "exec",
                        lambda *args: QMessageBox.StandardButton.Ok)
    yield
    settings = QtCore.QSettings()
    for key in SETTINGS_KEYS:
        settings.remove(key)


def make_data_tree():
    """Two .rtdc files in subdirectories `a` and `b`"""
    path = retrieve_data("rtdc_data_hdf5_rtfdc.zip")
    base = path.parent / "measurements"
    paths = []
    for sub, name in [("a", "M1_data.rtdc"), ("b", "M2_data.rtdc")]:
        pp = base / sub / name
        pp.parent.mkdir(parents=True)
        shutil.copy2(path, pp)
        paths.append(pp)
    # the second file must have a different hash
    with h5py.File(paths[1], "a") as h5:
        h5.attrs["experiment:run index"] = 2
    return base, paths


def is_compressed(path):
    with h5py.File(path, "r") as h5:
        return h5["events/deform"].compression is not None


def test_compress_replace(qtbot):
    base, paths = make_data_tree()
    assert not is_compressed(paths[0]), "sanity check"
    mw = DCKit()
    qtbot.addWidget(mw)
    mw.append_paths(paths)
    pouts, invalid, errors = mw.compress_datasets(replace=True)
    assert not errors
    assert not invalid
    assert pouts == paths
    for pp in paths:
        assert is_compressed(pp)
        assert history.read_history(pp)[-1]["task"]["name"] == \
            "compress HDF5 data"
    # no temporary files left
    assert sorted(base.rglob("*.rtdc")) == sorted(paths)
    assert not list(base.rglob("*.rtdc~"))


def test_compress_replace_needs_confirmation(qtbot, monkeypatch):
    _, paths = make_data_tree()
    monkeypatch.setattr(CompressDialog, "exec",
                        lambda self: QDialog.DialogCode.Accepted)
    monkeypatch.setattr(CompressDialog, "get_options",
                        lambda self: {"replace": True,
                                      "path_out": None,
                                      "preserve_structure": False,
                                      "name_components": None})
    monkeypatch.setattr(QMessageBox, "question",
                        lambda *args: QMessageBox.StandardButton.No)
    mw = DCKit()
    qtbot.addWidget(mw)
    mw.append_paths(paths)
    assert mw.on_task_compress() is None
    for pp in paths:
        assert not is_compressed(pp)


def test_compress_preserve_structure(qtbot, tmp_path):
    _, paths = make_data_tree()
    mw = DCKit()
    qtbot.addWidget(mw)
    mw.append_paths(paths)
    pouts, _, errors = mw.compress_datasets(path_out=tmp_path,
                                            preserve_structure=True,
                                            name_components=None)
    assert not errors
    assert pouts == [tmp_path / "a" / "M1_data.rtdc",
                     tmp_path / "b" / "M2_data.rtdc"]
    for pp in pouts:
        assert is_compressed(pp)
    # the input files are not modified
    for pp in paths:
        assert not is_compressed(pp)


@pytest.mark.parametrize("components,name", [
    (None, "M1_data.rtdc"),
    (["sample"], "calibration_beads.rtdc"),
    (["run index", "chip region", "file name"], "M1_channel_M1_data.rtdc"),
    ([], "M1_data.rtdc"),
])
def test_compress_name_components(qtbot, tmp_path, components, name):
    _, paths = make_data_tree()
    mw = DCKit()
    qtbot.addWidget(mw)
    mw.append_paths(paths[:1])
    pouts, _, errors = mw.compress_datasets(path_out=tmp_path,
                                            name_components=components)
    assert not errors
    assert [pp.name for pp in pouts] == [name]


def test_compress_name_components_default(qtbot, tmp_path):
    """The default file names did not change"""
    _, paths = make_data_tree()
    mw = DCKit()
    qtbot.addWidget(mw)
    mw.append_paths(paths[:1])
    pouts, _, errors = mw.compress_datasets(path_out=tmp_path)
    assert not errors
    name = pouts[0].name
    parts = name[:-5].split("_")
    # date, run index, flow rate, sample (with underscore), hash
    assert parts[1] == "M1"
    assert parts[2].endswith("uls")
    assert "_calibration_beads_" in name
    assert len(parts[-1]) == 8


def test_compress_name_not_unique(qtbot, tmp_path):
    """Files are not overwritten if the output names are not unique"""
    _, paths = make_data_tree()
    mw = DCKit()
    qtbot.addWidget(mw)
    mw.append_paths(paths)
    pouts, _, errors = mw.compress_datasets(path_out=tmp_path,
                                            name_components=["sample"])
    assert pouts == [tmp_path / "calibration_beads.rtdc"]
    assert len(errors) == 1
    assert errors[0][0] == paths[1]
    assert "is not unique" in errors[0][1]
    # the output file of the first dataset is still there
    assert history.read_history(pouts[0])


def test_compress_output_is_input(qtbot):
    """The input file is never overwritten in the directory mode"""
    _, paths = make_data_tree()
    mw = DCKit()
    qtbot.addWidget(mw)
    mw.append_paths(paths[:1])
    pouts, _, errors = mw.compress_datasets(path_out=paths[0].parent,
                                            name_components=None)
    assert not pouts
    assert len(errors) == 1
    assert "is an input file" in errors[0][1]
    assert not is_compressed(paths[0])


def test_compress_dialog_options(qtbot, tmp_path):
    dlg = CompressDialog(None, example_name_function=lambda comps: "x.rtdc")
    qtbot.addWidget(dlg)
    dlg.ui.radioButton_directory.setChecked(True)
    dlg.ui.lineEdit_directory.setText(str(tmp_path))
    dlg.ui.checkBox_structure.setChecked(True)
    dlg.ui.groupBox_name.setChecked(True)
    for cb in [dlg.ui.checkBox_date, dlg.ui.checkBox_run_index,
               dlg.ui.checkBox_flow_rate, dlg.ui.checkBox_chip_region,
               dlg.ui.checkBox_sample, dlg.ui.checkBox_file_name,
               dlg.ui.checkBox_hash]:
        cb.setChecked(False)
    dlg.ui.checkBox_sample.setChecked(True)
    dlg.ui.checkBox_hash.setChecked(True)
    assert dlg.ui.label_example.text() == "Example: x.rtdc"
    options = dlg.get_options()
    assert options == {"replace": False,
                       "path_out": pathlib.Path(tmp_path),
                       "preserve_structure": True,
                       "name_components": ["sample", "hash"]}
    dlg.on_accept()
    assert dlg.result() == QDialog.DialogCode.Accepted

    # the options are remembered
    dlg2 = CompressDialog(None)
    qtbot.addWidget(dlg2)
    assert dlg2.get_options() == options

    # original file names
    dlg2.ui.groupBox_name.setChecked(False)
    assert dlg2.get_options()["name_components"] is None

    # replace mode
    dlg2.ui.radioButton_replace.setChecked(True)
    assert not dlg2.ui.groupBox_name.isEnabled()
    assert dlg2.get_options() == {"replace": True,
                                  "path_out": None,
                                  "preserve_structure": False,
                                  "name_components": None}


def test_compress_dialog_requires_directory(qtbot, monkeypatch):
    messages = []
    monkeypatch.setattr(QMessageBox, "exec",
                        lambda self: messages.append(self.text()))
    dlg = CompressDialog(None)
    qtbot.addWidget(dlg)
    dlg.ui.radioButton_directory.setChecked(True)
    dlg.ui.lineEdit_directory.setText("")
    dlg.on_accept()
    assert messages == ["Please select an output directory!"]
    assert dlg.result() != QDialog.DialogCode.Accepted


@pytest.mark.parametrize("text", ["output", "./output", "../output"])
def test_compress_dialog_rejects_relative_directory(qtbot, monkeypatch,
                                                    text):
    """Relative paths would be relative to the working directory"""
    messages = []
    monkeypatch.setattr(QMessageBox, "exec",
                        lambda self: messages.append(self.text()))
    dlg = CompressDialog(None)
    qtbot.addWidget(dlg)
    dlg.ui.radioButton_directory.setChecked(True)
    dlg.ui.lineEdit_directory.setText(text)
    dlg.on_accept()
    assert len(messages) == 1
    assert "is not an absolute path" in messages[0]
    assert dlg.result() != QDialog.DialogCode.Accepted


def test_compress_dialog_rejects_file(qtbot, monkeypatch, tmp_path):
    messages = []
    monkeypatch.setattr(QMessageBox, "exec",
                        lambda self: messages.append(self.text()))
    path = tmp_path / "file.rtdc"
    path.write_text("data")
    dlg = CompressDialog(None)
    qtbot.addWidget(dlg)
    dlg.ui.radioButton_directory.setChecked(True)
    dlg.ui.lineEdit_directory.setText(str(path))
    dlg.on_accept()
    assert len(messages) == 1
    assert "is not a directory" in messages[0]
    assert dlg.result() != QDialog.DialogCode.Accepted
    assert path.read_text() == "data"


def test_compress_dialog_expands_user(qtbot):
    dlg = CompressDialog(None)
    qtbot.addWidget(dlg)
    dlg.ui.radioButton_directory.setChecked(True)
    dlg.ui.lineEdit_directory.setText("~/compressed")
    path_out = dlg.get_options()["path_out"]
    assert path_out == pathlib.Path.home() / "compressed"
    assert path_out.is_absolute()
