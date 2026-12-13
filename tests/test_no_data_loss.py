"""DCKit must never overwrite or delete existing files"""
import os
import pathlib
import stat

import dclab
import h5py
import pytest
from PyQt6.QtWidgets import QDialog, QFileDialog, QInputDialog, QMessageBox

from dckit import main
from dckit.dlg_compress import CompressDialog
from dckit.main import DCKit
from dckit.safe_output import (
    OutputExistsError, safe_output_directory, safe_output_file)

from helper_methods import retrieve_data


USER_DATA = b"valuable user data"


@pytest.fixture
def messages(monkeypatch):
    """Record the texts of all message boxes"""
    texts = []
    monkeypatch.setattr(QMessageBox, "exec",
                        lambda self: texts.append(self.text()))
    monkeypatch.setattr(QDialog, "exec",
                        lambda *args: QDialog.DialogCode.Accepted)
    return texts


def list_files(path):
    return sorted(pp.name for pp in pathlib.Path(path).rglob("*"))


def test_compress_does_not_overwrite_existing_file(qtbot, messages):
    path = retrieve_data("rtdc_data_hdf5_rtfdc.zip")
    path_out = path.parent / "compressed"
    path_out.mkdir()
    path_exists = path_out / path.name
    path_exists.write_bytes(USER_DATA)
    mw = DCKit()
    qtbot.addWidget(mw)
    mw.append_paths([path])
    paths, _, errors = mw.compress_datasets(path_out=path_out,
                                            name_components=None)
    assert not paths
    assert len(errors) == 1
    assert "already exists" in errors[0][1]
    assert path_exists.read_bytes() == USER_DATA
    assert list_files(path_out) == [path.name]


def test_compress_repack_does_not_touch_other_files(qtbot, messages):
    """Repacking renamed the output file to "*_original.rtdc"

    An existing file with that name was overwritten and then deleted.
    """
    path = retrieve_data("rtdc_data_hdf5_rtfdc.zip")
    path_out = path.parent / "compressed"
    path_out.mkdir()
    path_user = path_out / f"{path.stem}_original.rtdc"
    path_user.write_bytes(USER_DATA)
    mw = DCKit()
    qtbot.addWidget(mw)
    mw.append_paths([path])
    mw.ui.checkBox_repack.setChecked(True)
    paths, _, errors = mw.compress_datasets(path_out=path_out,
                                            name_components=None)
    assert not errors
    assert paths == [path_out / path.name]
    assert path_user.read_bytes() == USER_DATA
    assert list_files(path_out) == sorted([path.name, path_user.name])
    with dclab.new_dataset(paths[0]) as ds:
        assert "dckit-history" not in ds.logs  # logs were stripped


def test_compress_replace_error_keeps_original(qtbot, messages,
                                               monkeypatch):
    path = retrieve_data("rtdc_data_hdf5_rtfdc.zip")
    data_orig = path.read_bytes()
    files_orig = list_files(path.parent)

    def compress(path_in, path_out, **kwargs):
        path_out.write_text("partial")
        raise ValueError("compression failed")

    monkeypatch.setattr(main.cli, "compress", compress)
    mw = DCKit()
    qtbot.addWidget(mw)
    mw.append_paths([path])
    paths, _, errors = mw.compress_datasets(replace=True)
    assert not paths
    assert len(errors) == 1
    assert path.read_bytes() == data_orig
    # no temporary files are left
    assert list_files(path.parent) == files_orig


def test_join_keeps_existing_file_on_error(qtbot, messages, monkeypatch):
    """The user agreed to overwrite a file, but joining failed"""
    path = retrieve_data("rtdc_data_hdf5_rtfdc.zip")
    path_out = path.with_name("joined.rtdc")
    path_out.write_bytes(USER_DATA)

    def join(path_out, paths_in, metadata):
        path_out.write_text("partial")
        raise ValueError("join failed")

    monkeypatch.setattr(main.cli, "join", join)
    monkeypatch.setattr(QFileDialog, "getSaveFileName",
                        lambda *args: (str(path_out), ""))
    mw = DCKit()
    qtbot.addWidget(mw)
    mw.append_paths([path])
    _, success = mw.on_task_join()
    assert not success
    assert path_out.read_bytes() == USER_DATA
    assert sorted(path.parent.glob("joined*")) == [path_out]


def test_join_overwrites_confirmed_file(qtbot, messages, monkeypatch):
    """The file dialog asked the user whether to overwrite the file"""
    path = retrieve_data("rtdc_data_hdf5_rtfdc.zip")
    path_out = path.with_name("joined.rtdc")
    path_out.write_bytes(USER_DATA)
    monkeypatch.setattr(QFileDialog, "getSaveFileName",
                        lambda *args: (str(path_out), ""))
    mw = DCKit()
    qtbot.addWidget(mw)
    mw.append_paths([path, path])
    _, success = mw.on_task_join()
    assert success
    with dclab.new_dataset(path_out) as ds, dclab.new_dataset(path) as ds0:
        assert len(ds) == 2 * len(ds0)


def test_join_suffix_does_not_overwrite_existing_file(qtbot, messages,
                                                      monkeypatch):
    """The file dialog did not ask about "joined.rtdc" for "joined" """
    path = retrieve_data("rtdc_data_hdf5_rtfdc.zip")
    path_exists = path.with_name("joined.rtdc")
    path_exists.write_bytes(USER_DATA)
    monkeypatch.setattr(QFileDialog, "getSaveFileName",
                        lambda *args: (str(path.with_name("joined")), ""))
    mw = DCKit()
    qtbot.addWidget(mw)
    mw.append_paths([path, path])
    _, success = mw.on_task_join()
    assert not success
    assert path_exists.read_bytes() == USER_DATA


def test_join_does_not_overwrite_input_file(qtbot, messages, monkeypatch):
    path = retrieve_data("rtdc_data_hdf5_rtfdc.zip")
    data_orig = path.read_bytes()
    monkeypatch.setattr(QFileDialog, "getSaveFileName",
                        lambda *args: (str(path), ""))
    mw = DCKit()
    qtbot.addWidget(mw)
    mw.append_paths([path, path])
    _, success = mw.on_task_join()
    assert not success
    assert path.read_bytes() == data_orig


@pytest.fixture
def split_dialogs(monkeypatch):
    def setup(path_out):
        monkeypatch.setattr(QFileDialog, "getExistingDirectory",
                            lambda *args: str(path_out))
        monkeypatch.setattr(QInputDialog, "getInt",
                            lambda *args: [3, QMessageBox.StandardButton.Ok])
    return setup


def test_split_does_not_overwrite_existing_files(qtbot, messages,
                                                 split_dialogs):
    path = retrieve_data("rtdc_data_hdf5_rtfdc.zip")
    path_out = path.parent / "split"
    path_out.mkdir()
    path_exists = path_out / f"{path.stem}_0002.rtdc"
    path_exists.write_bytes(USER_DATA)
    split_dialogs(path_out)
    mw = DCKit()
    qtbot.addWidget(mw)
    mw.append_paths([path])
    paths_split, errors = mw.on_task_split()
    assert not paths_split
    assert len(errors) == 1
    assert "already exists" in errors[0][1]
    assert path_exists.read_bytes() == USER_DATA
    # no other files were created
    assert list_files(path_out) == [path_exists.name]


def test_split_same_file_names(qtbot, messages, split_dialogs):
    """Two input files with the same name must not overwrite each other"""
    path_a = retrieve_data("rtdc_data_hdf5_rtfdc.zip")
    path_b = retrieve_data("rtdc_data_hdf5_rtfdc.zip")
    assert path_a.name == path_b.name, "sanity check"
    path_out = path_a.parent / "split"
    path_out.mkdir()
    split_dialogs(path_out)
    mw = DCKit()
    qtbot.addWidget(mw)
    mw.append_paths([path_a, path_b])
    paths_split, errors = mw.on_task_split()
    assert paths_split == [path_a]
    assert len(errors) == 1
    assert errors[0][0] == path_b
    assert len(list_files(path_out)) == 3


def test_tdms2rtdc_does_not_overwrite_existing_file(qtbot, messages,
                                                    monkeypatch):
    path = retrieve_data("rtdc_data_traces_video.zip")
    path_out = path.parent / "converted"
    path_out.mkdir()
    monkeypatch.setattr(QFileDialog, "getExistingDirectory",
                        lambda *args: str(path_out))
    mw = DCKit()
    qtbot.addWidget(mw)
    mw.append_paths([path])
    paths, _, errors = mw.on_task_tdms2rtdc()
    assert len(paths) == 1
    assert not errors
    # convert again (the output file exists now)
    paths[0].write_bytes(USER_DATA)
    files = list_files(path_out)
    paths2, _, errors = mw.on_task_tdms2rtdc()
    assert not paths2
    assert len(errors) == 1
    assert "already exists" in errors[0][1]
    assert paths[0].read_bytes() == USER_DATA
    assert list_files(path_out) == files


def test_safe_output_file_error(tmp_path):
    path = tmp_path / "out.rtdc"
    with (pytest.raises(ValueError, match="task failed"),
          safe_output_file(path) as path_temp):
        assert path_temp.parent == tmp_path
        path_temp.write_text("partial")
        raise ValueError("task failed")
    assert not list(tmp_path.iterdir())


def test_safe_output_file_exists_afterwards(tmp_path):
    """A file that was created during the task is not overwritten"""
    path = tmp_path / "out.rtdc"
    with (pytest.raises(OutputExistsError),
          safe_output_file(path) as path_temp):
        path_temp.write_text("output")
        path.write_bytes(USER_DATA)
    assert path.read_bytes() == USER_DATA
    assert list_files(tmp_path) == ["out.rtdc"]


@pytest.mark.skipif(os.name == "nt", reason="POSIX file permissions")
def test_safe_output_file_overwrite_keeps_permissions(tmp_path):
    path = tmp_path / "out.rtdc"
    path.write_bytes(USER_DATA)
    path.chmod(0o640)
    with safe_output_file(path, overwrite=True) as path_temp:
        path_temp.write_text("output")
    assert path.read_text() == "output"
    assert stat.S_IMODE(path.stat().st_mode) == 0o640


def test_safe_output_directory(tmp_path):
    (tmp_path / "b.rtdc").write_bytes(USER_DATA)
    with (pytest.raises(OutputExistsError),
          safe_output_directory(tmp_path) as path_temp):
        (path_temp / "a.rtdc").write_text("output")
        (path_temp / "b.rtdc").write_text("output")
    # nothing was moved and the temporary directory was removed
    assert list_files(tmp_path) == ["b.rtdc"]
    assert (tmp_path / "b.rtdc").read_bytes() == USER_DATA


def test_compress_replace_verifies_data(qtbot, messages, monkeypatch):
    """The original file is not replaced if data are missing"""
    path = retrieve_data("rtdc_data_hdf5_rtfdc.zip")
    data_orig = path.read_bytes()
    compress_orig = main.cli.compress

    def compress_losing_events(path_in, path_out, **kwargs):
        compress_orig(path_in=path_in, path_out=path_out, **kwargs)
        # simulate a broken compression (one event less)
        with h5py.File(path_out, "a") as h5:
            for feat in list(h5["events"]):
                if isinstance(h5["events"][feat], h5py.Dataset):
                    data = h5["events"][feat][:-1]
                    del h5["events"][feat]
                    h5["events"][feat] = data
            h5.attrs["experiment:event count"] -= 1

    monkeypatch.setattr(main.cli, "compress", compress_losing_events)
    mw = DCKit()
    qtbot.addWidget(mw)
    mw.append_paths([path])
    paths, _, errors = mw.compress_datasets(replace=True)
    assert not paths
    assert len(errors) == 1
    assert "events" in errors[0][1]
    assert path.read_bytes() == data_orig


def test_verify_compressed_data(tmp_path):
    path = retrieve_data("rtdc_data_hdf5_rtfdc.zip")
    path_comp = tmp_path / "compressed.rtdc"
    main.cli.compress(path_in=path, path_out=path_comp)
    main.verify_compressed_data(path, path_comp)
    # different feature values
    with h5py.File(path_comp, "a") as h5:
        h5["events/deform"][0] += 0.1
    with pytest.raises(ValueError, match="'deform'"):
        main.verify_compressed_data(path, path_comp)
    # missing feature
    with h5py.File(path_comp, "a") as h5:
        del h5["events/deform"]
    with pytest.raises(ValueError, match=r"missing: \['deform'\]"):
        main.verify_compressed_data(path, path_comp)


def test_compress_replace_confirmation_mentions_logs(qtbot, monkeypatch):
    path = retrieve_data("rtdc_data_hdf5_rtfdc.zip")
    questions = []

    def question(parent, title, text):
        questions.append(text)
        return QMessageBox.StandardButton.No

    monkeypatch.setattr(QMessageBox, "question", question)
    monkeypatch.setattr(CompressDialog, "exec",
                        lambda self: QDialog.DialogCode.Accepted)
    monkeypatch.setattr(CompressDialog, "get_options",
                        lambda self: {"replace": True,
                                      "path_out": None,
                                      "preserve_structure": False,
                                      "name_components": None})
    mw = DCKit()
    qtbot.addWidget(mw)
    mw.append_paths([path])
    mw.on_task_compress()
    assert "logs" not in questions[0]
    mw.ui.checkBox_repack.setChecked(True)
    mw.on_task_compress()
    assert "All logs will be removed" in questions[1]
