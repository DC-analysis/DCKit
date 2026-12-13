"""basic tests"""
import dclab
import h5py
import numpy as np
from PyQt6.QtWidgets import QFileDialog, QDialog, QMessageBox, QInputDialog

from dckit import main
from dckit.main import DCKit


from helper_methods import retrieve_data


def test_simple(qtbot):
    """Open the main window and close it again"""
    main_window = DCKit()
    main_window.close()


def test_list_entries(qtbot):
    mw = DCKit()
    qtbot.addWidget(mw)
    path = retrieve_data("rtdc_data_hdf5_rtfdc.zip")
    mw.append_paths([path])
    meta = mw.get_metadata(0)
    assert meta["experiment"]["sample"] == "calibration_beads"


def test_task_compress(qtbot, monkeypatch):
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

    mw = DCKit()
    qtbot.addWidget(mw)
    mw.append_paths([path])
    pouts, invalid, errors = mw.compress_datasets(path_out=path_out)
    assert not errors
    assert len(pouts) == 1
    assert len(invalid) == 0
    with dclab.new_dataset(pouts[0]) as ds, dclab.new_dataset(path) as ds0:
        assert len(ds) == len(ds0)
        assert len(ds.logs) != 0
        scf = list(set(ds.features_scalar + ds0.features_scalar))
        for feat in scf:
            assert feat in ds0
            assert feat in ds
            assert np.all(ds[feat] == ds0[feat])


def test_task_compress_and_repack_strip_issue19(qtbot, monkeypatch):
    """Same test as above, only tests whether repack and strip logs works"""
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

    mw = DCKit()
    qtbot.addWidget(mw)
    mw.append_paths([path])
    mw.ui.checkBox_repack.setChecked(True)
    pouts, invalid, errors = mw.compress_datasets(path_out=path_out)
    assert not errors
    assert len(pouts) == 1
    assert len(invalid) == 0
    with dclab.new_dataset(pouts[0]) as ds, dclab.new_dataset(path) as ds0:
        assert len(ds) == len(ds0)
        assert len(ds.logs) == 0
        scf = list(set(ds.features_scalar + ds0.features_scalar))
        for feat in scf:
            assert feat in ds0
            assert feat in ds
            assert np.all(ds[feat] == ds0[feat])


def test_task_join(qtbot, monkeypatch):
    path = retrieve_data("rtdc_data_hdf5_rtfdc.zip")
    path_out = path.with_name("out.rtdc")
    # Monkeypatch
    monkeypatch.setattr(QDialog, "exec",
                        lambda *args: QDialog.DialogCode.Accepted)
    monkeypatch.setattr(QMessageBox, "exec",
                        lambda *args: QMessageBox.StandardButton.Ok)
    monkeypatch.setattr(QFileDialog, "getSaveFileName",
                        lambda *args: (str(path_out), None))

    mw = DCKit()
    qtbot.addWidget(mw)
    mw.append_paths([path, path])
    mw.on_task_join()
    with dclab.new_dataset(path_out) as ds, dclab.new_dataset(path) as ds0:
        assert len(ds) == 2*len(ds0)


def test_task_metadata_sample(qtbot, monkeypatch):
    # Monkeypatch message box to always return OK
    monkeypatch.setattr(QMessageBox, "exec",
                        lambda *args: QMessageBox.StandardButton.Ok)
    mw = DCKit()
    qtbot.addWidget(mw)
    path = retrieve_data("rtdc_data_hdf5_rtfdc.zip")
    mw.append_paths([path])
    mw.ui.tableWidget.item(0, 3).setText("Peter Pan")
    mw.on_task_metadata()
    with dclab.new_dataset(path) as ds:
        assert ds.config["experiment"]["sample"] == "Peter Pan"


def test_task_split_trace(qtbot, monkeypatch):
    path = retrieve_data("rtdc_data_hdf5_rtfdc.zip")
    path_out = path.parent / "split"
    path_out.mkdir()
    # Monkeypatch
    monkeypatch.setattr(QDialog, "exec",
                        lambda *args: QMessageBox.StandardButton.Ok)
    monkeypatch.setattr(QMessageBox, "exec",
                        lambda *args: QMessageBox.StandardButton.Ok)
    monkeypatch.setattr(QFileDialog, "getExistingDirectory",
                        lambda *args: str(path_out))
    monkeypatch.setattr(QInputDialog, "getInt",
                        lambda *args: [3, QMessageBox.StandardButton.Ok])
    # Initialize
    mw = DCKit()
    qtbot.addWidget(mw)
    mw.append_paths([path])
    paths_split, errors = mw.on_task_split()
    assert not errors
    assert len(paths_split) == 1

    paths_out = sorted(path_out.glob("*.rtdc"))
    assert len(paths_out) == 3

    for pp, size in zip(paths_out, [3, 3, 1]):
        with h5py.File(pp, mode="r") as h5:
            assert len(h5["events"]["trace"]["fl1_raw"]) == size, pp


def test_task_tdms2rtdc(qtbot, monkeypatch):
    path = retrieve_data("rtdc_data_traces_video.zip")
    path_out = path.with_name("converted")
    path_out.mkdir()
    # Monkeypatch message box to always return OK
    monkeypatch.setattr(QMessageBox, "exec",
                        lambda *args: QMessageBox.StandardButton.Ok)
    monkeypatch.setattr(QFileDialog, "getExistingDirectory",
                        lambda *args: str(path_out))
    mw = DCKit()
    qtbot.addWidget(mw)
    mw.append_paths([path])
    assert mw.ui.tableWidget.rowCount() == 1
    paths_converted, invalid, errors = mw.on_task_tdms2rtdc()
    assert len(errors) == 0
    assert len(invalid) == 0
    assert len(paths_converted) == 1
    with dclab.new_dataset(paths_converted[0]) as ds:
        assert ds.config["setup"]["module composition"] == "Cell_Flow_2, Fluor"


def test_task_tdms2rtdc_bad_online_contour_no_absdiff(qtbot, monkeypatch):
    """This tests for a regression

    The [online_contour]: "no absdiff" keyword was somehow set to
    "please select" instead of ignoring it if the user did not choose
    anything.

    ValueError: could not convert string to float: 'please select'
    """
    path = retrieve_data("rtdc_data_traces_video.zip")
    # modify the data to not have the [online_contour]: "no absdiff" keyword
    p_para = path.parent / "M1_para.ini"
    ptext = p_para.read_text().split("\n")
    # remove [online_contour]: "no absdiff"
    for ii in range(len(ptext)):
        if ptext[ii].strip() == "Diff_Method = 1":
            ptext.pop(ii)
            break
    p_para.write_text("\n".join(ptext))
    path_out = path.with_name("converted")
    path_out.mkdir()
    # Monkeypatch message box to always return OK
    monkeypatch.setattr(QMessageBox, "exec",
                        lambda *args: QMessageBox.StandardButton.Ok)
    monkeypatch.setattr(QFileDialog, "getExistingDirectory",
                        lambda *args: str(path_out))
    mw = DCKit()
    qtbot.addWidget(mw)
    mw.append_paths([path])
    assert mw.ui.tableWidget.rowCount() == 1
    paths_converted, invalid, errors = mw.on_task_tdms2rtdc()
    assert len(errors) == 0
    assert len(invalid) == 0
    assert len(paths_converted) == 1
    with dclab.new_dataset(paths_converted[0]) as ds:
        assert ds.config["setup"]["module composition"] == "Cell_Flow_2, Fluor"


def test_get_valid_filename():
    """Invalid characters must not result in invalid Windows file names"""
    name = main.get_valid_filename('sample/1: "cells" <x|y>?*\\.rtdc')
    assert name == "sample_1___cells___x_y____.rtdc"
    for ch in '<>:"/\\|?*':
        assert ch not in name


def test_task_add_folder_without_data(qtbot, monkeypatch, tmp_path):
    """Adding a folder without data shows a message (no exception)"""
    mw = DCKit()
    qtbot.addWidget(mw)
    messages = []
    monkeypatch.setattr(QFileDialog, "getExistingDirectory",
                        lambda *args: str(tmp_path))
    monkeypatch.setattr(QMessageBox, "exec",
                        lambda self: messages.append(self.text()))
    mw.on_action_add_folder()
    assert len(messages) == 1
    assert messages[0].startswith("No RT-DC data")
    assert mw.ui.tableWidget.rowCount() == 0


def test_task_join_without_data(qtbot, monkeypatch):
    """Joining without datasets shows a message (no exception)"""
    mw = DCKit()
    qtbot.addWidget(mw)
    messages = []
    monkeypatch.setattr(QDialog, "exec",
                        lambda *args: QDialog.DialogCode.Accepted)
    monkeypatch.setattr(QMessageBox, "exec",
                        lambda self: messages.append(self.text()))
    mw.on_task_join()
    assert len(messages) == 1
    assert messages[0].startswith("Nothing to join")


def test_task_split_error_keeps_other_files(qtbot, monkeypatch):
    """A failed split must only remove its own temporary files"""
    path = retrieve_data("rtdc_data_hdf5_rtfdc.zip")
    path_out = path.parent / "split"
    path_out.mkdir()
    # files in the output directory that do not belong to the failed split
    other_files = [path_out / f"{path.stem}_notes.txt",
                   path_out / f"{path.stem}_cells_0001.rtdc"]
    for pp in other_files:
        pp.write_text("user data")

    def split_error(path_in, path_out, **kwargs):
        (path_out / f"{path_in.stem}_0001.rtdc~").write_text("temporary")
        raise ValueError("split failed")

    monkeypatch.setattr(main.cli, "split", split_error)
    monkeypatch.setattr(QMessageBox, "exec",
                        lambda *args: QMessageBox.StandardButton.Ok)
    monkeypatch.setattr(QFileDialog, "getExistingDirectory",
                        lambda *args: str(path_out))
    monkeypatch.setattr(QInputDialog, "getInt",
                        lambda *args: [3, QMessageBox.StandardButton.Ok])
    mw = DCKit()
    qtbot.addWidget(mw)
    mw.append_paths([path])
    paths_split, errors = mw.on_task_split()
    assert not paths_split
    assert len(errors) == 1
    for pp in other_files:
        assert pp.exists()
    assert not (path_out / f"{path.stem}_0001.rtdc~").exists()


def test_task_compress_error_continues(qtbot, monkeypatch):
    """An error while compressing one file is reported, others are done"""
    path = retrieve_data("rtdc_data_hdf5_rtfdc.zip")
    path2 = path.with_name("second.rtdc")
    path2.write_bytes(path.read_bytes())
    path_out = path.with_name("compressed")
    path_out.mkdir()
    compress_orig = main.cli.compress

    def compress(path_in, path_out, **kwargs):
        if path_in == path:
            # create a partial output file, then fail
            path_out.write_text("partial")
            raise ValueError("compression failed")
        return compress_orig(path_in=path_in, path_out=path_out, **kwargs)

    messages = []
    monkeypatch.setattr(main.cli, "compress", compress)
    monkeypatch.setattr(QMessageBox, "exec",
                        lambda self: messages.append(self.text()))
    monkeypatch.setattr(QFileDialog, "getExistingDirectory",
                        lambda *args: str(path_out))
    mw = DCKit()
    qtbot.addWidget(mw)
    mw.append_paths([path, path2])
    pouts, invalid, errors = mw.compress_datasets(path_out=path_out)
    assert len(pouts) == 1
    assert not invalid
    assert len(errors) == 1
    assert errors[0][0] == path
    assert "compression failed" in errors[0][1]
    # the partial output file was removed
    assert sorted(path_out.glob("*.rtdc")) == pouts
    assert messages == ["1 files could not be compressed!",
                        "Successfully compressed 1 .rtdc files!"]


def test_task_join_error(qtbot, monkeypatch):
    """An error while joining is shown to the user"""
    path = retrieve_data("rtdc_data_hdf5_rtfdc.zip")
    path_out = path.with_name("joined.rtdc")

    def join(path_out, paths_in, metadata):
        path_out.write_text("partial")
        raise ValueError("join failed")

    messages = []
    monkeypatch.setattr(main.cli, "join", join)
    monkeypatch.setattr(QDialog, "exec",
                        lambda *args: QDialog.DialogCode.Accepted)
    monkeypatch.setattr(QMessageBox, "exec",
                        lambda self: messages.append(self.text()))
    monkeypatch.setattr(QFileDialog, "getSaveFileName",
                        lambda *args: (str(path_out), ""))
    mw = DCKit()
    qtbot.addWidget(mw)
    mw.append_paths([path])
    po, success = mw.on_task_join()
    assert po == path_out
    assert not success
    assert not path_out.exists()
    assert messages == ["Joining the datasets failed!"]
