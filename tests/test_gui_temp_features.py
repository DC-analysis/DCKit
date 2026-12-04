import dclab
from dclab.rtdc_dataset.feat_temp import deregister_all
import h5py
import numpy as np
from PyQt6 import QtCore
from PyQt6.QtWidgets import QFileDialog, QDialog, QMessageBox
import pytest

from dckit.main import DCKit
from dckit.preferences import Preferences, register_temporary_features

from helper_methods import retrieve_data


@pytest.fixture(autouse=True)
def run_around_tests():
    # Code that will run before your test, for example:
    # A test function will be run at this point
    yield
    # Code that will run after your test, for example:
    # Remove all temporary features
    deregister_all()
    settings = QtCore.QSettings()
    settings.remove("included features")


def test_task_compress_with_scalar_feature(qtbot, monkeypatch):
    path = retrieve_data("rtdc_data_hdf5_rtfdc.zip")
    path_out = path.with_name("compressed")
    path_out.mkdir()
    # Monkeypatch
    monkeypatch.setattr(QDialog, "exec",
                        lambda *args: QMessageBox.StandardButton.Ok)
    monkeypatch.setattr(QMessageBox, "exec",
                        lambda *args: QMessageBox.StandardButton.Ok)
    monkeypatch.setattr(QFileDialog, "getExistingDirectory",
                        lambda *args: str(path_out))

    # add a temporary feature to the dataset
    with h5py.File(path, "a") as h5:
        data = np.linspace(2, 3, len(h5["events/deform"]))
        h5["events/peter"] = data

    mw = DCKit()
    qtbot.addWidget(mw)
    mw.append_paths([path])

    # Without any registered temporary features, the "peter" feature
    # will not be available.
    paths_cmp, _, errors = mw.compress_datasets(path_out=path_out)
    assert not errors

    with h5py.File(paths_cmp[0], "r") as h5:
        assert "peter" not in h5["events"]

    # If we register the "peter" feature, then it should also be exported.
    settings = QtCore.QSettings()
    settings.setValue("included features", "peter")
    settings.setValue("feature scalar peter", "1")
    paths_cmp[0].unlink()
    register_temporary_features()
    mw.compress_datasets(path_out=path_out)

    with h5py.File(paths_cmp[0], "r") as h5:
        assert "peter" in h5["events"]
        assert np.all(data == h5["events/peter"])


def test_task_compress_with_non_scalar_feature(qtbot, monkeypatch):
    path = retrieve_data("rtdc_data_hdf5_rtfdc.zip")
    path_out = path.with_name("compressed")
    path_out.mkdir()
    # Monkeypatch
    monkeypatch.setattr(QDialog, "exec",
                        lambda *args: QMessageBox.StandardButton.Ok)
    monkeypatch.setattr(QMessageBox, "exec",
                        lambda *args: QMessageBox.StandardButton.Ok)
    monkeypatch.setattr(QFileDialog, "getExistingDirectory",
                        lambda *args: str(path_out))

    # add a temporary feature to the dataset
    with h5py.File(path, "a") as h5:
        data = np.zeros((len(h5["events/deform"]), 2, 5, 3))
        data[1, 0, 3, 1] = 10
        h5["events/hans"] = data

    mw = DCKit()
    qtbot.addWidget(mw)
    mw.append_paths([path])

    # Without any registered temporary features, the "hans" feature
    # will not be available.
    paths_cmp, _, errors = mw.compress_datasets(path_out=path_out)
    assert not errors

    with h5py.File(paths_cmp[0], "r") as h5:
        assert "hans" not in h5["events"]

    # If we register the "hans" feature, then it should also be exported.
    settings = QtCore.QSettings()
    settings.setValue("included features", "hans")
    settings.setValue("feature scalar hans", "0")
    paths_cmp[0].unlink()
    register_temporary_features()
    mw.compress_datasets(path_out=path_out)

    with h5py.File(paths_cmp[0], "r") as h5:
        assert "hans" in h5["events"]
        assert np.all(data == h5["events/hans"])


def test_preferences_remove_multiple_features(qtbot):
    """Removing several selected features removes exactly those"""
    mw = DCKit()
    qtbot.addWidget(mw)
    dlg = Preferences(mw)
    qtbot.addWidget(dlg)
    lw = dlg.ui.listWidget_features
    lw.clear()
    for feat in ["peter", "paul", "mary"]:
        dlg.on_feature_add(feat=feat, scalar=True)
    for ii in range(lw.count()):
        if lw.item(ii).data(100) in ["peter", "paul"]:
            lw.item(ii).setSelected(True)
    dlg.on_feature_rm()
    assert [lw.item(ii).data(100) for ii in range(lw.count())] == ["mary"]


def test_register_temporary_feature_without_scalar_setting():
    """A missing "feature scalar" setting means non-scalar"""
    settings = QtCore.QSettings()
    settings.setValue("included features", "peter_no_scalar_key")
    settings.remove("feature scalar peter_no_scalar_key")
    register_temporary_features()
    assert dclab.dfn.feature_exists("peter_no_scalar_key")
    assert not dclab.dfn.scalar_feature_exists("peter_no_scalar_key")
