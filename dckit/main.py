import hashlib
import pathlib
import signal
import sys
import traceback
from typing import cast
import warnings

import dclab
from dclab import cli
from dclab.cli import repack
from dclab.cli import common

import h5py
import hdf5plugin
import imageio
import imageio_ffmpeg
import nptdms
import numpy
from PyQt6 import QtCore, QtGui, QtWidgets

from . import dlg_icheck
from .dlg_icheck import IntegrityCheckDialog
from .dlg_join_ui import Ui_Dialog as Ui_DialogJoin
from .dlg_repack_ui import Ui_Dialog as Ui_DialogRepack
from . import history
from . import message_box
from . import meta_tool
from . import preferences
from . import update
from .main_ui import Ui_MainWindow
from .wait_cursor import show_wait_cursor, ShowWaitCursor
from ._version import version


class DCKit(QtWidgets.QMainWindow):
    def __init__(self):
        super().__init__()
        self.ui = Ui_MainWindow()
        self.ui.setupUi(self)

        self.setWindowTitle(f"DCKit {version}")
        # update check
        self._update_thread = None
        self._update_worker = None
        # Settings are stored in the .ini file format. Even though
        # `self.settings` may return integer/bool in the same session,
        # in the next session, it will reliably return strings. Lists
        # of strings (comma-separated) work nicely though.
        QtCore.QCoreApplication.setOrganizationName("DC-Analysis")
        QtCore.QCoreApplication.setOrganizationDomain("dc-cosmos.org")
        QtCore.QCoreApplication.setApplicationName("DCKit")
        QtCore.QSettings.setDefaultFormat(QtCore.QSettings.Format.IniFormat)
        #: DCKit settings
        self.settings = QtCore.QSettings()
        # reload temporary features
        preferences.register_temporary_features()
        # Disable native menubar (e.g. on Mac)
        self.ui.menubar.setNativeMenuBar(False)
        # signals
        self.ui.pushButton_integrity.clicked.connect(
            self.on_task_integrity_all)
        self.ui.pushButton_compress.clicked.connect(self.on_task_compress)
        self.ui.pushButton_metadata.clicked.connect(self.on_task_metadata)
        self.ui.pushButton_split.clicked.connect(self.on_task_split)
        self.ui.pushButton_tdms2rtdc.clicked.connect(self.on_task_tdms2rtdc)
        self.ui.pushButton_join.clicked.connect(self.on_task_join)
        self.ui.tableWidget.itemChanged.connect(self.on_table_text_changed)
        self.ui.checkBox_repack.clicked.connect(self.on_repack)
        # File menu
        self.ui.action_add.triggered.connect(
            self.on_action_add_measurements)
        self.ui.action_add_folder.triggered.connect(
            self.on_action_add_folder)
        self.ui.action_clear.triggered.connect(
            self.on_action_clear_measurements)
        # Edit menu
        self.ui.action_preferences.triggered.connect(
            self.on_action_preferences)
        # Help menu
        self.ui.actionSoftware.triggered.connect(self.on_action_software)
        self.ui.actionAbout.triggered.connect(self.on_action_about)
        #: contains all imported paths (index is DCKit-id)
        self.pathlist = []
        # contains all integrity buttons (keys are DCKit-ids)
        self.integrity_buttons = {}
        # if "--version" was specified, print the version and exit
        if "--version" in sys.argv:
            print(version)
            QtWidgets.QApplication.processEvents(
                QtCore.QEventLoop.ProcessEventsFlag.AllEvents, 300)
            sys.exit(0)
        # check update after version printing (QThread: Destroyed error)
        do_update = int(self.settings.value("check for updates", 1))
        self.on_action_check_update(do_update)
        self.show()
        self.raise_()
        self.activateWindow()
        self.setWindowState(QtCore.Qt.WindowState.WindowActive)

    @show_wait_cursor
    def append_paths(self, pathlist):
        """Append selected paths to table"""
        datas = []
        # get meta data for all paths
        for path in pathlist:
            try:  # avoid any errors
                info = {"DCKit-id": (0, len(self.pathlist)),
                        "integrity": (1, None),
                        "path": (2, path),
                        "sample": (3, meta_tool.get_sample_name(path)),
                        "run index": (4, meta_tool.get_run_index(path)),
                        "event count": (5, meta_tool.get_event_count(path)),
                        "flow rate": (6, meta_tool.get_flow_rate(path)),
                        "chip region": (None, meta_tool.get_chip_region(path)),
                        }
            except BaseException:
                warnings.warn(f"Could not append dataset {path} "
                              "(traceback follows)!\n"
                              f"{traceback.format_exc()}")
                # stop doing anything
                continue
            self.pathlist.append(pathlib.Path(path))
            datas.append(info)
        # populate table widget
        for info in datas:
            row = self.ui.tableWidget.rowCount()
            self.ui.tableWidget.insertRow(row)
            for key in info:
                col, val = info[key]
                if col is None:
                    continue
                if key == "integrity":
                    # button
                    btn = QtWidgets.QToolButton(self)
                    btn.setText("run check")
                    self.ui.tableWidget.setCellWidget(row, col, btn)
                    btn.clicked.connect(self.on_integrity_check)
                    self.integrity_buttons[info["DCKit-id"][1]] = btn
                else:
                    # text
                    item = QtWidgets.QTableWidgetItem(f"{val}")
                    if key == "sample":
                        # allow editing sample name
                        item.setFlags(QtCore.Qt.ItemFlag.ItemIsEnabled
                                      | QtCore.Qt.ItemFlag.ItemIsEditable)
                    elif key == "path":
                        item.setText(pathlib.Path(val).name)
                        item.setToolTip(str(val))
                        item.setFlags(QtCore.Qt.ItemFlag.ItemIsEnabled)
                    elif key == "flow rate":
                        if info["chip region"][1] == "channel":
                            item.setText(f"{val:.5f}")
                        else:
                            item.setText("reservoir")
                        item.setFlags(QtCore.Qt.ItemFlag.ItemIsEnabled)
                    else:
                        item.setFlags(QtCore.Qt.ItemFlag.ItemIsEnabled)
                    self.ui.tableWidget.setItem(row, col, item)
        if datas:
            # set header widths
            info = datas[-1]
            self.ui.tableWidget.setColumnWidth(info["DCKit-id"][0], 10)
            self.ui.tableWidget.setColumnWidth(info["integrity"][0], 100)
            self.ui.tableWidget.setColumnWidth(info["path"][0], 180)
            self.ui.tableWidget.setColumnWidth(info["run index"][0], 80)
            self.ui.tableWidget.setColumnWidth(info["flow rate"][0], 100)
            self.ui.tableWidget.setColumnWidth(info["event count"][0], 80)
            self.ui.tableWidget.setColumnWidth(info["sample"][0], 300)

    def dragEnterEvent(self, e):
        """Whether files are accepted"""
        if e.mimeData().hasUrls():
            e.accept()
        else:
            e.ignore()

    def dropEvent(self, e):
        """Add dropped files to view"""
        urls = e.mimeData().urls()
        pathlist = []
        for ff in urls:
            pp = pathlib.Path(ff.toLocalFile())
            if pp.is_dir():
                pathlist += meta_tool.find_data(pp)
            elif pp.suffix in [".rtdc", ".tdms"]:
                pathlist.append(pp)
        self.append_paths(pathlist)

    def get_metadata(self, row):
        path = self.get_path(row)
        metadata = IntegrityCheckDialog.metadata_from_path(path)
        # update sample name
        newname = self.get_table_text(row, 3)
        if "experiment" not in metadata:
            metadata["experiment"] = {}
        metadata["experiment"]["sample"] = newname
        return metadata

    def get_path(self, row):
        """Return dataset path from a given row

        This is necessary, because the user can sort columns
        """
        path_index = int(self.get_table_text(row, 0))
        path = self.pathlist[path_index]
        return path

    def get_table_item(self, row, column):
        """Return the table item at a given row and column"""
        item = self.ui.tableWidget.item(row, column)
        if item is None:
            raise IndexError(f"No table item at row {row}, column {column}")
        return item

    def get_table_text(self, row, column):
        """Return the text of the table item at a given row and column"""
        return self.get_table_item(row, column).text()

    @QtCore.pyqtSlot()
    def on_action_add_folder(self):
        """Search folder for RT-DC data and add to table"""
        # show a dialog for selecting folder
        path = QtWidgets.QFileDialog.getExistingDirectory(self)
        if not path:
            return
        # find RT-DC data
        pathlist = meta_tool.find_data(path)
        if not pathlist:
            message_box.nothing_todo(
                message=f"No RT-DC data (.rtdc or .tdms) found in {path}!")
            return
        # add to list
        self.append_paths(pathlist)

    @QtCore.pyqtSlot()
    def on_action_add_measurements(self):
        """Select .tdms and .rtdc files and add to table"""
        # show a dialog for adding multiple single files (.tdms and .rtdc)
        pathlist, _ = QtWidgets.QFileDialog.getOpenFileNames(
            self,
            "Select RT-DC data",
            "",
            "RT-DC data (*.tdms *.rtdc)")
        if pathlist:
            # add to list
            self.append_paths(pathlist)

    @QtCore.pyqtSlot()
    def on_action_about(self):
        about_text = "DCKit is a tool for managing RT-DC data.\n\n" \
             "Author: Paul Müller\n" \
             "Code: https://github.com/DC-analysis/DCKit\n"
        QtWidgets.QMessageBox.about(self, f"DCKit {version}", about_text)

    @QtCore.pyqtSlot(bool)
    def on_action_check_update(self, b):
        self.settings.setValue("check for updates", int(b))
        if b and self._update_thread is None:
            self._update_thread = QtCore.QThread()
            self._update_worker = update.UpdateWorker()
            self._update_worker.moveToThread(self._update_thread)
            self._update_worker.finished.connect(self._update_thread.quit)
            self._update_worker.data_ready.connect(
                self.on_action_check_update_finished)
            self._update_thread.start()

            ghrepo = "DC-analysis/DCKit"

            QtCore.QMetaObject.invokeMethod(
                self._update_worker,
                "processUpdate",
                QtCore.Qt.ConnectionType.QueuedConnection,
                QtCore.Q_ARG(str, version),
                QtCore.Q_ARG(str, ghrepo),
            )

    @QtCore.pyqtSlot(dict)
    def on_action_check_update_finished(self, mdict):
        # cleanup
        if self._update_thread is not None:
            self._update_thread.quit()
            self._update_thread.wait()
        self._update_worker = None
        self._update_thread = None
        # display message box
        ver = mdict["version"]
        web = mdict["releases url"]
        dlb = mdict["binary url"]
        msg = QtWidgets.QMessageBox()
        msg.setWindowTitle(f"DCKit {ver} available!")
        msg.setTextFormat(QtCore.Qt.TextFormat.RichText)
        text = f"You can install DCKit {ver} "
        if dlb is not None:
            text += f'from a <a href="{dlb}">direct download</a>. '
        else:
            text += "by running `pip install --upgrade dckit`. "
        text += f'Visit the <a href="{web}">official release page</a>!'
        msg.setText(text)
        msg.exec()

    @QtCore.pyqtSlot()
    def on_action_clear_measurements(self):
        """Clear the table"""
        for _ in range(len(self.pathlist)):
            self.ui.tableWidget.removeRow(0)
        self.pathlist.clear()
        self.integrity_buttons.clear()
        # clear lru_cache
        meta_tool.get_rtdc_meta.cache_clear()
        dlg_icheck.check_dataset.cache_clear()

    @QtCore.pyqtSlot()
    def on_action_preferences(self):
        """Show the preferences dialog"""
        dlg = preferences.Preferences(self)
        dlg.setWindowTitle("DCKit Preferences")
        dlg.exec()

    @QtCore.pyqtSlot()
    def on_action_software(self):
        libs = [dclab,
                h5py,
                imageio,
                imageio_ffmpeg,
                nptdms,
                numpy,
                ]
        sw_text = f"DCKit {version}\n\n"
        sw_text += f"Python {sys.version}\n\n"
        sw_text += "Modules:\n"
        sw_text += f"- hdf5plugin {hdf5plugin.version}\n"
        for lib in libs:
            sw_text += f"- {lib.__name__} {lib.__version__}\n"
        sw_text += f"- PyQt6 {QtCore.PYQT_VERSION_STR} "\
                   f"(Qt {QtCore.QT_VERSION_STR})\n"
        if hasattr(sys, "frozen"):
            sw_text += "\nThis executable has been created using PyInstaller."
        QtWidgets.QMessageBox.information(self, "Software", sw_text)

    @QtCore.pyqtSlot()
    def on_integrity_check(self, button: QtWidgets.QToolButton | None = None):
        if button is None:
            button = cast(QtWidgets.QToolButton, self.sender())
            skip_ui = False
        else:
            skip_ui = True
        # find DCKit-id
        for did in self.integrity_buttons:
            if button is self.integrity_buttons[did]:
                break
        else:
            raise ValueError(f"Could not find button {button}")
        # get path
        path = self.pathlist[did]
        with ShowWaitCursor():
            dlg = IntegrityCheckDialog(self, path)
        if skip_ui:
            dlg.done(True)
        else:
            dlg.exec()
        button.setText(dlg.state)
        colors = {"failed": "#A50000",
                  "tolerable": "#7A6500",
                  "passed": "#007A04"}
        button.setStyleSheet(f"color: {colors[dlg.state]}")

    @QtCore.pyqtSlot()
    def on_repack(self):
        """The checkbox is clicked (no repacking is performed)"""
        if self.ui.checkBox_repack.isChecked():
            # ask the user whether he knows what he is doing
            dlg = QtWidgets.QDialog()
            ui = Ui_DialogRepack()
            ui.setupUi(dlg)

            ret = dlg.exec()
            if ret == QtWidgets.QDialog.DialogCode.Rejected:
                self.ui.checkBox_repack.setChecked(False)
                self.ui.pushButton_metadata.setEnabled(True)
            else:
                self.ui.pushButton_metadata.setEnabled(False)
        else:
            self.ui.pushButton_metadata.setEnabled(True)

    @QtCore.pyqtSlot()
    def on_table_text_changed(self):
        """Reset sample name if set to empty string"""
        curit = self.ui.tableWidget.currentItem()
        if curit is not None and curit.text() == "":
            row = self.ui.tableWidget.currentRow()
            path = self.get_path(row)
            sample = meta_tool.get_sample_name(path)
            self.get_table_item(row, 3).setText(sample)

    @QtCore.pyqtSlot()
    def on_task_compress(self):
        """Compress .rtdc data losslessly"""
        # Open the target directory
        pout = QtWidgets.QFileDialog.getExistingDirectory(self)
        if not pout:
            return
        pout = pathlib.Path(pout)
        details = []
        errors = []
        invalid = []
        paths_compressed = []
        with ShowWaitCursor():
            for row in range(self.ui.tableWidget.rowCount()):
                path = self.get_path(row)
                if path.suffix != ".rtdc":
                    # do not do anything with .tdms files
                    invalid.append(path)
                    continue
                prtdc = None
                existed = False
                try:
                    metadata = self.get_metadata(row)
                    name = metadata["experiment"]["sample"]
                    prtdc = pout / get_rtdc_output_name(origin_path=path,
                                                        sample_name=name)
                    existed = prtdc.exists()
                    cli.compress(path_in=path, path_out=prtdc)
                    append_execution_log(prtdc,
                                         {"name": "compress HDF5 data"})
                    task_dict_meta = self.write_metadata(prtdc, metadata)
                    if task_dict_meta:
                        append_execution_log(prtdc, task_dict_meta)
                    # write any warnings to separate log files
                    extract_warning_logs(prtdc)
                    # repack if checked
                    # (we still did the compression in case dclab needed
                    # to fix things)
                    self.repack(prtdc)
                except Exception:
                    errors.append([path, traceback.format_exc()])
                    if prtdc is not None and not existed:
                        prtdc.unlink(missing_ok=True)
                else:
                    # update list for UI
                    details.append(f"{path} -> {prtdc}")
                    paths_compressed.append(prtdc)

        if invalid:
            message_box.ignored(
                message=f"{len(invalid)} files were ignored (no .rtdc data).",
                details="Affected files are:\n"
                        + "\n\n".join([str(p) for p in invalid]))

        if errors:
            show_task_errors(
                message=f"{len(errors)} files could not be compressed!",
                errors=errors)

        # finally, show the feedback dialog
        if len(details):
            message_box.success(
                message=f"Successfully compressed {len(details)} .rtdc files!",
                details="\n\n".join(details))
        elif not (errors or invalid):
            message_box.nothing_todo()
        return paths_compressed, invalid, errors

    @show_wait_cursor
    @QtCore.pyqtSlot()
    def on_task_integrity_all(self):
        for did in self.integrity_buttons:
            btn = self.integrity_buttons[did]
            self.on_integrity_check(button=btn)

    @QtCore.pyqtSlot()
    def on_task_join(self):
        """Join multiple RT-DC measurements"""
        if not self.ui.tableWidget.rowCount():
            message_box.nothing_todo(
                message="Nothing to join! Please add datasets first.")
            return
        # show a dialog with sample name
        dlg = QtWidgets.QDialog()
        ui = Ui_DialogJoin()
        ui.setupUi(dlg)

        ui.lineEdit.setText(self.get_metadata(0)["experiment"]["sample"])
        ret = dlg.exec()
        if ret != QtWidgets.QDialog.DialogCode.Accepted:
            return
        sample = ui.lineEdit.text()
        metadata = {"experiment": {"run index": 1,
                                   "sample": sample}}
        po, _ = QtWidgets.QFileDialog.getSaveFileName(
            self, "Output path", "", "RT-DC files (*.rtdc)")
        if not po:
            return
        po = pathlib.Path(po)
        if po.suffix != ".rtdc":
            po = po.parent / (po.name + ".rtdc")
        pi = []
        for row in range(self.ui.tableWidget.rowCount()):
            pi.append(self.get_path(row))
        existed = po.exists()
        try:
            with ShowWaitCursor():
                cli.join(path_out=po,
                         paths_in=pi,
                         metadata=metadata)
                # write any warnings to separate log files
                extract_warning_logs(po)
                # repack if checked
                self.repack(po)
        except Exception:
            if not existed:
                po.unlink(missing_ok=True)
            show_task_errors(
                message="Joining the datasets failed!",
                errors=[[po, traceback.format_exc()]])
            return po, False
        else:
            message_box.success(
                message=f"Successfully joined {len(pi)} datasets!",
                details="\n".join([str(pp) for pp in pi]))
            return po, True

    @QtCore.pyqtSlot()
    def on_task_metadata(self):
        """Update the metadata including the sample names of the datasets"""
        invalid = []
        details = []
        errors = []
        with ShowWaitCursor():
            for row in range(self.ui.tableWidget.rowCount()):
                path = self.get_path(row)
                # check whether we are allowed to do this
                if path.suffix == ".tdms":
                    # not supported for tdms files
                    invalid.append(path)
                    continue
                try:
                    metadata = self.get_metadata(row)
                    task_dict_meta = self.write_metadata(path, metadata)
                    if task_dict_meta:
                        append_execution_log(path, task_dict_meta)
                except Exception:
                    errors.append([path, traceback.format_exc()])
                else:
                    if task_dict_meta:
                        # update list for UI
                        details.append(f"{path}: update metadata")
                        # remove item from check cache
                        if path in IntegrityCheckDialog.user_metadata:
                            IntegrityCheckDialog.user_metadata.pop(path)
                dlg_icheck.check_dataset.cache_clear()
        if invalid:
            # show message regarding .tdms data
            message_box.ignored(
                message=f"{len(invalid)} files were ignored (no .rtdc data).",
                info="Changing the metadata for .tdms files is "
                     "not supported! Please convert the files to "
                     "the .rtdc file format.",
                details="Affected files are:\n"
                        + "\n\n".join([str(p) for p in invalid]))

        if errors:
            show_task_errors(
                message=f"The metadata of {len(errors)} files could not be "
                        "updated!",
                errors=errors)

        # finally, show the feedback dialog
        if len(details):
            message_box.success(
                message=f"Updated the metadata of {len(details)} files!",
                details="\n\n".join(details))
        elif not (invalid or errors):
            message_box.nothing_todo(
                message="Nothing to update! You did not edit any metadata in "
                        "the 'Sample' column or via the integrity check or "
                        "you are attempting to update .tdms data (which "
                        "is not supported - use 'Convert .tdms to .rtdc' "
                        "instead).")
        return details, invalid, errors

    @QtCore.pyqtSlot()
    def on_task_split(self):
        split_events, ok_pressed = QtWidgets.QInputDialog.getInt(
            self, "Events per output file", "Limit events to:",
            10000, 1, 1000000, 5000)
        details = []
        errors = []
        paths_split = []

        if ok_pressed:
            pout = QtWidgets.QFileDialog.getExistingDirectory(self)
            if pout:
                with ShowWaitCursor():
                    pout = pathlib.Path(pout)
                    task_dict = {
                        "name": f"split every {split_events} events",
                    }
                    for row in range(self.ui.tableWidget.rowCount()):
                        path = self.get_path(row)
                        psplit = []
                        try:
                            psplit = cli.split(
                                path_in=path,
                                path_out=pout,
                                split_events=split_events,
                                skip_initial_empty_image=True,
                                skip_final_empty_image=True,
                                ret_out_paths=True,
                                verbose=False) or []
                            for pp in psplit:
                                append_execution_log(pp, task_dict)
                                # write any warnings to separate log files
                                extract_warning_logs(pp)
                                # repack if checked
                                self.repack(pp)
                        except Exception:
                            errors.append([path, traceback.format_exc()])
                            # Remove temporary files of the failed split.
                            # dclab only creates the output files after
                            # all temporary files were written.
                            for pp in pout.glob(
                                    f"{path.stem}_[0-9][0-9][0-9][0-9].rtdc~"):
                                pp.unlink(missing_ok=True)
                            # Remove output files that were not processed.
                            for pp in psplit:
                                pp.unlink(missing_ok=True)
                        else:
                            # update list for UI
                            details += [f"created {pp}" for pp in psplit]
                            paths_split.append(path)
        if errors:
            # Show an error dialog for the files that could not be split
            show_task_errors(
                message=f"{len(errors)} files could not be split!",
                errors=errors)

        # finally, show the feedback dialog
        if len(details):
            message_box.success(
                message=f"Splitting into {len(details)} files completed.",
                details="\n\n".join(details))
        elif not errors:
            message_box.nothing_todo()
        return paths_split, errors

    @QtCore.pyqtSlot()
    def on_task_tdms2rtdc(self):
        """Convert .tdms files to .rtdc files"""
        pout = QtWidgets.QFileDialog.getExistingDirectory(self)
        details = []
        errors = []
        invalid = []
        paths_converted = []
        if pout:
            pout = pathlib.Path(pout)
            with ShowWaitCursor():
                for row in range(self.ui.tableWidget.rowCount()):
                    path = self.get_path(row)
                    if path.suffix != ".tdms":
                        # do not do anything with .rtdc files
                        invalid.append(path)
                        continue
                    prtdc = None
                    existed = False
                    try:
                        metadata = self.get_metadata(row)
                        name = metadata["experiment"]["sample"]
                        prtdc = pout / get_rtdc_output_name(
                            origin_path=path, sample_name=name)
                        existed = prtdc.exists()
                        cli.tdms2rtdc(path_tdms=path,
                                      path_rtdc=prtdc,
                                      compute_features=False,
                                      skip_initial_empty_image=True,
                                      skip_final_empty_image=True,
                                      verbose=False)
                        append_execution_log(
                            prtdc, {"name": "convert .tdms to .rtdc"})
                        task_dict_meta = self.write_metadata(prtdc,
                                                             metadata)
                        if task_dict_meta:
                            append_execution_log(prtdc, task_dict_meta)
                        # write any warnings to separate log files
                        extract_warning_logs(prtdc)
                        # repack if checked
                        self.repack(prtdc)
                    except Exception:
                        errors.append([path, traceback.format_exc()])
                        if prtdc is not None and not existed:
                            prtdc.unlink(missing_ok=True)
                    else:
                        # update list for UI
                        details.append(f"{path} -> {prtdc}")
                        paths_converted.append(prtdc)
        if invalid:
            # Show an error dialog for the tdms files
            message_box.ignored(
                message="Only .tdms files supported as input, got "
                        f"{len(invalid)} other files!",
                details="Affected files are:\n\n"
                        + "\n\n".join([str(p) for p in invalid]))

        if errors:
            show_task_errors(
                message=f"{len(errors)} files could not be converted!",
                errors=errors)

        # finally, show the feedback dialog
        if len(details):
            message_box.success(
                message=f"Converted {len(details)} files to .rtdc.",
                details="\n\n".join(details))
        elif not (errors or invalid):
            message_box.nothing_todo()
        return paths_converted, invalid, errors

    @show_wait_cursor
    def repack(self, path):
        """repack and strip logs if the checkbox is checked"""
        if not self.ui.checkBox_repack.isChecked():
            return

        path = pathlib.Path(path)
        # rename the original file
        path_orig = path.with_name(path.stem + "_original.rtdc")
        path.rename(path_orig)
        try:
            repack(path_in=path_orig, path_out=path, strip_logs=True)
        except BaseException:
            path_orig.unlink()
            if path.exists():
                path.unlink()
            raise
        else:
            path_orig.unlink()

    @show_wait_cursor
    def write_metadata(self, path, metadata):
        """Write metadata to an HDF5 file

        Returns
        -------
        `task_dict` if anything changed or None
        """
        # entry for the log
        task_dict = {
            "name": "update metadata",
            "old": {},
            "new": {},
        }
        # update in-place
        with h5py.File(path, "a") as h5:
            for sec in metadata:
                for key in metadata[sec]:
                    h5key = f"{sec}:{key}"
                    value = metadata[sec][key]
                    value_old = h5.attrs.get(h5key, None)
                    if isinstance(value_old, bytes):
                        value_old = value_old.decode("utf-8")
                    if isinstance(value, bytes):
                        value = value.decode("utf-8")
                    if value != value_old:
                        task_dict["new"][h5key] = value
                        task_dict["old"][h5key] = value_old
                        if isinstance(value, str):  # (after task_dict)
                            value = numpy.bytes_(value.encode("utf-8"))
                        h5.attrs[h5key] = value
        if task_dict["new"]:
            return task_dict
        else:
            return None


def append_execution_log(path, task_dict):
    info = common.get_job_info()
    info["libraries"]["dckit"] = version
    info["task"] = task_dict
    history.append_history(path, info)


def excepthook(etype, value, trace):
    """
    Handler for all unhandled exceptions.

    :param `etype`: the exception type (`SyntaxError`,
        `ZeroDivisionError`, etc...);
    :type `etype`: `Exception`
    :param string `value`: the exception error message;
    :param string `trace`: the traceback header, if any (otherwise, it
        prints the standard Python header: ``Traceback (most recent
        call last)``.
    """
    vinfo = f"Unhandled exception in DCKit version {version}:\n"
    tmp = traceback.format_exception(etype, value, trace)
    exception = "".join([vinfo]+tmp)

    errorbox = QtWidgets.QMessageBox()
    errorbox.addButton(QtWidgets.QPushButton("Close"),
                       QtWidgets.QMessageBox.ButtonRole.YesRole)
    btn_copy = QtWidgets.QPushButton("Copy text && Close")
    errorbox.addButton(btn_copy, QtWidgets.QMessageBox.ButtonRole.NoRole)
    errorbox.setText(exception)
    errorbox.exec()
    if errorbox.clickedButton() is btn_copy:
        cb = QtWidgets.QApplication.clipboard()
        if cb is not None:
            cb.clear(mode=QtGui.QClipboard.Mode.Clipboard)
            cb.setText(exception)


def extract_warning_logs(path):
    path = pathlib.Path(path)
    logs = meta_tool.get_rtdc_logs(path)
    for lname in logs:
        if lname.count("warnings"):
            plog = path.with_name(path.stem + "_" + lname + ".log")
            plog.write_text("\r\n".join(logs[lname]))


def get_rtdc_output_name(origin_path, sample_name):

    if meta_tool.get_chip_region(origin_path) == "channel":
        fl_or_res = f"{meta_tool.get_flow_rate(origin_path):.4f}uls"
    else:
        fl_or_res = "reservoir"

    date = meta_tool.get_date(origin_path)
    run_index = meta_tool.get_run_index(origin_path)
    sha = sha256(origin_path)[:8]
    name = f"{date}_M{run_index}_{fl_or_res}_{sample_name}_{sha}.rtdc"
    return get_valid_filename(name)


def get_valid_filename(value):
    """
    Return the given string converted to a string that can be used
    for a clean filename.
    """
    ret = ""

    valid = "abcdefghijklmnopqrstuvwxyz" \
            "ABCDEFGHIJKLMNOPQRSTUVWXYZ" \
            "0123456789" \
            "._-()"
    replace = {
        " ": "_",
        "[": "(",
        "]": ")",
        "µ": "u",
    }

    for ch in value:
        if ch in valid:
            ret += ch
        elif ch in replace:
            ret += replace[ch]
        else:
            ret += "_"

    ret = ret.strip(".")
    return ret


def show_task_errors(message, errors):
    """Show an error dialog for files for which a task failed

    Parameters
    ----------
    message: str
        Message shown in the dialog
    errors: list of [path, traceback]
        Affected files and the corresponding error tracebacks
    """
    message_box.error(
        message=message,
        details="Affected files are:\n\n"
                + "\n\n".join([f"{path}:\n{tb}" for path, tb in errors]))


def sha256(path):
    return dclab.util.hashfile(path, constructor=hashlib.sha256)


# Make Ctr+C close the app
signal.signal(signal.SIGINT, signal.SIG_DFL)
# Display exception hook in separate dialog instead of crashing
sys.excepthook = excepthook
