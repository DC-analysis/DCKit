import hashlib
import os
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
from dclab.rtdc_dataset.copier import ByteBookKeeper

import h5py
import hdf5plugin
import imageio
import imageio_ffmpeg
import nptdms
import numpy
from PyQt6 import QtCore, QtGui, QtWidgets

from . import dlg_icheck
from .dlg_compress import (
    COMPONENT_CHECKBOXES, CompressDialog, NAME_COMPONENTS_DEFAULT)
from .dlg_icheck import IntegrityCheckDialog
from .dlg_join_ui import Ui_Dialog as Ui_DialogJoin
from .dlg_repack_ui import Ui_Dialog as Ui_DialogRepack
from . import history
from . import message_box
from . import meta_tool
from . import preferences
from .progress import TaskProgress
from .safe_output import (
    check_output_path, safe_output_directory, safe_output_file)
from . import update
from .main_ui import Ui_MainWindow
from .wait_cursor import show_wait_cursor, ShowWaitCursor
from ._version import version


#: Components that can be used in output file names (in this order)
NAME_COMPONENTS = list(COMPONENT_CHECKBOXES)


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
        #: URLs of the current drag-and-drop operation
        self._drag_urls = []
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

    def add_dropped_paths(self, paths):
        """Add dropped files and the data in dropped folders to the table"""
        pathlist = []
        for pp in paths:
            if pp.is_dir():
                pathlist += meta_tool.find_data(pp)
            elif pp.suffix in [".rtdc", ".tdms"]:
                pathlist.append(pp)
        if pathlist:
            self.append_paths(pathlist)
        else:
            message_box.nothing_todo(
                message="No RT-DC data (.rtdc or .tdms) found in the "
                        "dropped files or folders!")

    def append_paths(self, pathlist):
        """Append selected paths to table"""
        with TaskProgress(self, "Loading datasets",
                          count=len(pathlist)) as prog:
            datas = self._append_paths(pathlist, prog)
        return datas

    def _append_paths(self, pathlist, prog):
        datas = []
        # get meta data for all paths
        for path in pathlist:
            prog.next_item(path)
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
        return datas

    @QtCore.pyqtSlot(QtGui.QDragEnterEvent)
    def dragEnterEvent(self, a0: QtGui.QDragEnterEvent | None):
        """Whether files are accepted"""
        self._drag_urls = []
        if a0 is not None:
            mime_data = a0.mimeData()
            if mime_data is not None and mime_data.hasUrls():
                # Store the URLs here, because accessing the mime data
                # in `dropEvent` caused a segmentation fault on Linux/KDE.
                self._drag_urls = mime_data.urls()
                a0.accept()
            else:
                a0.ignore()

    @QtCore.pyqtSlot(QtGui.QDropEvent)
    def dropEvent(self, a0: QtGui.QDropEvent | None):
        """Add dropped files and folders to the table"""
        urls = self._drag_urls
        self._drag_urls = []
        paths = [pathlib.Path(url.toLocalFile())
                 for url in urls if url.isLocalFile()]
        if paths:
            # Return from the drop event before searching and loading
            # the data, so the file manager is not blocked.
            QtCore.QTimer.singleShot(0, lambda: self.add_dropped_paths(paths))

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

    def compress_datasets(self, path_out=None, replace=False,
                          preserve_structure=False,
                          name_components=NAME_COMPONENTS_DEFAULT):
        """Compress the .rtdc datasets in the table losslessly

        Parameters
        ----------
        path_out: pathlib.Path
            Output directory (ignored if `replace` is set)
        replace: bool
            Replace the original files with the compressed files. The
            original file is only replaced after the compressed file
            was written successfully.
        preserve_structure: bool
            Create the subdirectories of the input files (relative to
            their common parent directory) in `path_out`
        name_components: list of str or None
            Components of the output file names (see
            :func:`get_rtdc_output_name`); if None, the original file
            names are used

        Returns
        -------
        paths_compressed: list of pathlib.Path
            Paths of the compressed files
        invalid: list of pathlib.Path
            Input files that were ignored (no .rtdc files)
        errors: list of [pathlib.Path, str]
            Input files that could not be compressed and the
            corresponding tracebacks
        """
        if not replace and path_out is None:
            raise ValueError("`path_out` must be set if `replace` is False!")
        path_out = pathlib.Path(path_out or ".")
        details = []
        errors = []
        invalid = []
        paths_compressed = []
        rows = [(row, self.get_path(row))
                for row in range(self.ui.tableWidget.rowCount())]
        paths_rtdc = [path for _, path in rows if path.suffix == ".rtdc"]
        if preserve_structure and paths_rtdc:
            base_dir = pathlib.Path(os.path.commonpath(
                [path.resolve().parent for path in paths_rtdc]))
        else:
            base_dir = None
        paths_used = set()
        with TaskProgress(self, "Compressing .rtdc files",
                          count=len(paths_rtdc)) as prog:
            for row, path in rows:
                if path.suffix != ".rtdc":
                    # do not do anything with .tdms files
                    invalid.append(path)
                    continue
                prog.next_item(path)
                try:
                    metadata = self.get_metadata(row)
                    name = metadata["experiment"]["sample"]
                    if replace:
                        pfinal = path
                    else:
                        pdir = path_out
                        if base_dir is not None:
                            pdir = path_out / path.resolve(
                                ).parent.relative_to(base_dir)
                        if name_components is None:
                            fname = path.name
                        else:
                            fname = prog.run(
                                get_rtdc_output_name,
                                origin_path=path,
                                sample_name=name,
                                components=name_components,
                                step="determining the output file name")
                        pfinal = pdir / fname
                        if pfinal.resolve() in paths_used:
                            raise ValueError(
                                f"The output file name '{pfinal}' is not "
                                "unique! Please choose different file name "
                                "components or preserve the folder "
                                "structure.")
                        check_output_path(pfinal, paths_in=[path])
                        pdir.mkdir(parents=True, exist_ok=True)
                    # The original file is only replaced (or the output
                    # file is only created) if everything succeeded.
                    with safe_output_file(pfinal, overwrite=replace) as prtdc:
                        bbk = ByteBookKeeper()
                        prog.run(cli.compress,
                                 path_in=path,
                                 path_out=prtdc,
                                 byte_book_keeper=bbk,
                                 step="compressing",
                                 progress=bbk.get_progress)
                        append_execution_log(prtdc,
                                             {"name": "compress HDF5 data"})
                        task_dict_meta = self.write_metadata(prtdc, metadata)
                        if task_dict_meta:
                            append_execution_log(prtdc, task_dict_meta)
                        # repack if checked
                        # (we still did the compression in case dclab needed
                        # to fix things)
                        self.repack(prtdc, prog)
                        if replace:
                            # make sure that no data are lost
                            prog.run(verify_compressed_data,
                                     path_orig=path,
                                     path_compressed=prtdc,
                                     step="verifying the compressed file")
                    if replace:
                        # the metadata are now stored in the file
                        IntegrityCheckDialog.user_metadata.pop(path, None)
                        meta_tool.get_rtdc_meta.cache_clear()
                        dlg_icheck.check_dataset.cache_clear()
                    # write any warnings to separate log files
                    extract_warning_logs(pfinal)
                except Exception:
                    errors.append([path, traceback.format_exc()])
                else:
                    paths_used.add(pfinal.resolve())
                    # update list for UI
                    if replace:
                        details.append(f"{path} (replaced)")
                    else:
                        details.append(f"{path} -> {pfinal}")
                    paths_compressed.append(pfinal)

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

    def get_example_output_name(self, components):
        """Return an example output file name for the first .rtdc file

        Used by the compression dialog. A placeholder is used for
        the file hash, because computing it can take long.
        """
        for row in range(self.ui.tableWidget.rowCount()):
            path = self.get_path(row)
            if path.suffix == ".rtdc":
                break
        else:
            return "(no .rtdc files)"
        if components is None:
            return path.name
        sample = self.get_metadata(row)["experiment"]["sample"]
        return get_rtdc_output_name(origin_path=path,
                                    sample_name=sample,
                                    components=components,
                                    file_hash="xxxxxxxx")

    @QtCore.pyqtSlot()
    def on_task_compress(self):
        """Compress .rtdc data losslessly"""
        dlg = CompressDialog(
            self, example_name_function=self.get_example_output_name)
        if dlg.exec() != QtWidgets.QDialog.DialogCode.Accepted:
            return
        options = dlg.get_options()
        if options["replace"]:
            num = len([row for row in range(self.ui.tableWidget.rowCount())
                       if self.get_path(row).suffix == ".rtdc"])
            text = (f"The {num} original .rtdc files will be replaced with "
                    "the compressed files. This cannot be undone.")
            if self.ui.checkBox_repack.isChecked():
                text += (" All logs will be removed from the files, "
                         "because 'repack and strip logs' is checked.")
            reply = QtWidgets.QMessageBox.question(
                self, "Replace original files?", f"{text} Continue?")
            if reply != QtWidgets.QMessageBox.StandardButton.Yes:
                return
        return self.compress_datasets(**options)

    @QtCore.pyqtSlot()
    def on_task_integrity_all(self):
        with TaskProgress(self, "Running integrity checks",
                          count=len(self.integrity_buttons)) as prog:
            for did in self.integrity_buttons:
                prog.next_item(self.pathlist[did])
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
        # The file dialog asked the user whether to overwrite an existing
        # file. If we append the suffix, we must not overwrite anything.
        overwrite = True
        if po.suffix != ".rtdc":
            po = po.parent / (po.name + ".rtdc")
            overwrite = False
        pi = []
        for row in range(self.ui.tableWidget.rowCount()):
            pi.append(self.get_path(row))
        try:
            # never overwrite an input file
            for pp in pi:
                if po.exists() and po.samefile(pp):
                    check_output_path(po, paths_in=[pp])
            with TaskProgress(self, "Joining measurements") as prog:
                prog.next_item(po)
                # An existing file is only replaced if joining succeeded.
                with safe_output_file(po, overwrite=overwrite) as ptemp:
                    prog.run(cli.join,
                             path_out=ptemp,
                             paths_in=pi,
                             metadata=metadata,
                             step=f"joining {len(pi)} measurements")
                    # repack if checked
                    self.repack(ptemp, prog)
                # write any warnings to separate log files
                extract_warning_logs(po)
        except Exception:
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
        num_rows = self.ui.tableWidget.rowCount()
        with TaskProgress(self, "Updating metadata", count=num_rows) as prog:
            for row in range(num_rows):
                path = self.get_path(row)
                prog.next_item(path)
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
            # the metadata on disk changed
            meta_tool.get_rtdc_meta.cache_clear()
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
                num_rows = self.ui.tableWidget.rowCount()
                with TaskProgress(self, "Splitting measurements",
                                  count=num_rows) as prog:
                    pout = pathlib.Path(pout)
                    task_dict = {
                        "name": f"split every {split_events} events",
                    }
                    for row in range(num_rows):
                        path = self.get_path(row)
                        prog.next_item(path)
                        psplit = []
                        try:
                            # The files are split into a temporary
                            # directory and only moved to the output
                            # directory if everything succeeded and if
                            # no existing file would be overwritten.
                            with safe_output_directory(pout) as ptemp:
                                ptemps = prog.run(
                                    cli.split,
                                    step="splitting",
                                    path_in=path,
                                    path_out=ptemp,
                                    split_events=split_events,
                                    skip_initial_empty_image=True,
                                    skip_final_empty_image=True,
                                    ret_out_paths=True,
                                    verbose=False) or []
                                for pp in ptemps:
                                    append_execution_log(pp, task_dict)
                                    # repack if checked
                                    self.repack(pp, prog)
                            psplit = [pout / pp.name for pp in ptemps]
                            for pp in psplit:
                                # write any warnings to separate log files
                                extract_warning_logs(pp)
                        except Exception:
                            errors.append([path, traceback.format_exc()])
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
            rows = [(row, self.get_path(row))
                    for row in range(self.ui.tableWidget.rowCount())]
            num_tdms = len([path for _, path in rows
                            if path.suffix == ".tdms"])
            with TaskProgress(self, "Converting .tdms to .rtdc",
                              count=num_tdms) as prog:
                for row, path in rows:
                    if path.suffix != ".tdms":
                        # do not do anything with .rtdc files
                        invalid.append(path)
                        continue
                    prog.next_item(path)
                    prtdc = None
                    try:
                        metadata = self.get_metadata(row)
                        name = metadata["experiment"]["sample"]
                        prtdc = pout / prog.run(
                            get_rtdc_output_name,
                            origin_path=path,
                            sample_name=name,
                            step="determining the output file name")
                        with safe_output_file(prtdc) as ptemp:
                            prog.run(cli.tdms2rtdc,
                                     path_tdms=path,
                                     path_rtdc=ptemp,
                                     compute_features=False,
                                     skip_initial_empty_image=True,
                                     skip_final_empty_image=True,
                                     verbose=False,
                                     step="converting")
                            append_execution_log(
                                ptemp, {"name": "convert .tdms to .rtdc"})
                            task_dict_meta = self.write_metadata(ptemp,
                                                                 metadata)
                            if task_dict_meta:
                                append_execution_log(ptemp, task_dict_meta)
                            # repack if checked
                            self.repack(ptemp, prog)
                        # write any warnings to separate log files
                        extract_warning_logs(prtdc)
                    except Exception:
                        errors.append([path, traceback.format_exc()])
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
    def repack(self, path, prog=None):
        """repack and strip logs if the checkbox is checked

        Parameters
        ----------
        path: pathlib.Path
            Path to the .rtdc file
        prog: TaskProgress
            Progress dialog in which the repacking is performed
        """
        if not self.ui.checkBox_repack.isChecked():
            return

        path = pathlib.Path(path)
        # `path` is only replaced if repacking succeeded
        with safe_output_file(path, overwrite=True) as path_temp:
            if prog is not None:
                prog.run(repack, path_in=path, path_out=path_temp,
                         strip_logs=True, step="repacking and stripping logs")
            else:
                repack(path_in=path, path_out=path_temp, strip_logs=True)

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


def get_rtdc_output_name(origin_path, sample_name, components=None,
                         file_hash=None):
    """Return the name of an output .rtdc file

    Parameters
    ----------
    origin_path: pathlib.Path
        Path to the original .rtdc or .tdms file
    sample_name: str
        Sample name of the dataset
    components: list of str
        Components of the file name, see :const:`NAME_COMPONENTS`
        (defaults to :const:`NAME_COMPONENTS_DEFAULT`). The components
        are joined with underscores in the order of
        :const:`NAME_COMPONENTS`. If empty, the name of the original
        file is used.
    file_hash: str
        Hash used for the "hash" component (computed from the original
        file if not given)
    """
    origin_path = pathlib.Path(origin_path)
    if components is None:
        components = NAME_COMPONENTS_DEFAULT
    unknown = set(components) - set(NAME_COMPONENTS)
    if unknown:
        raise ValueError(f"Unknown file name components: {sorted(unknown)}")

    parts = []
    for comp in NAME_COMPONENTS:
        if comp not in components:
            continue
        if comp == "date":
            parts.append(meta_tool.get_date(origin_path))
        elif comp == "run index":
            parts.append(f"M{meta_tool.get_run_index(origin_path)}")
        elif comp == "flow rate":
            if meta_tool.get_chip_region(origin_path) == "channel":
                parts.append(f"{meta_tool.get_flow_rate(origin_path):.4f}uls")
            elif "chip region" not in components:
                parts.append("reservoir")
        elif comp == "chip region":
            parts.append(meta_tool.get_chip_region(origin_path))
        elif comp == "sample":
            parts.append(sample_name)
        elif comp == "file name":
            parts.append(origin_path.stem)
        elif comp == "hash":
            parts.append(file_hash or sha256(origin_path)[:8])
    if not parts:
        parts.append(origin_path.stem)
    return get_valid_filename("_".join(str(pp) for pp in parts) + ".rtdc")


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


def verify_compressed_data(path_orig, path_compressed):
    """Make sure that a compressed file contains the original data

    The number of events, the names of the innate features, and the
    values of all innate scalar features must be identical.

    Raises
    ------
    ValueError
        if the data differ
    """
    with (dclab.new_dataset(path_orig) as ds_orig,
          dclab.new_dataset(path_compressed) as ds_comp):
        if len(ds_orig) != len(ds_comp):
            raise ValueError(
                f"The compressed file '{path_compressed}' contains "
                f"{len(ds_comp)} instead of {len(ds_orig)} events!")
        feats_orig = set(ds_orig.features_innate)
        feats_comp = set(ds_comp.features_innate)
        if feats_orig != feats_comp:
            raise ValueError(
                f"The features of the compressed file '{path_compressed}' "
                "differ from the original features (missing: "
                f"{sorted(feats_orig - feats_comp)}, additional: "
                f"{sorted(feats_comp - feats_orig)})!")
        for feat in sorted(feats_orig):
            if (dclab.dfn.scalar_feature_exists(feat)
                    and not numpy.array_equal(ds_orig[feat][:],
                                              ds_comp[feat][:],
                                              equal_nan=True)):
                raise ValueError(
                    f"The values of the feature '{feat}' in the compressed "
                    f"file '{path_compressed}' differ from the original!")


# Make Ctr+C close the app
signal.signal(signal.SIGINT, signal.SIG_DFL)
# Display exception hook in separate dialog instead of crashing
sys.excepthook = excepthook
