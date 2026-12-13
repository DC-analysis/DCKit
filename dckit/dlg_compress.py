"""Dialog for the options of the compression task (#26)"""
import pathlib

from PyQt6 import QtCore, QtWidgets

from . import message_box
from .dlg_compress_ui import Ui_Dialog


#: Mapping of file name components to checkbox names in the dialog
#: (the order is the order of the components in the file names)
COMPONENT_CHECKBOXES = {
    "date": "checkBox_date",
    "run index": "checkBox_run_index",
    "flow rate": "checkBox_flow_rate",
    "chip region": "checkBox_chip_region",
    "sample": "checkBox_sample",
    "file name": "checkBox_file_name",
    "hash": "checkBox_hash",
}

#: Default components of output file names
NAME_COMPONENTS_DEFAULT = ["date", "run index", "flow rate", "sample", "hash"]


class CompressDialog(QtWidgets.QDialog):
    """Select the output location and the file names for compression

    The options are remembered in the QSettings.
    """

    def __init__(self, parent, example_name_function=None):
        """
        Parameters
        ----------
        parent: QtWidgets.QWidget
            Parent widget
        example_name_function: callable
            Function that returns an example file name for a list of
            file name components (or None for the original file name);
            used for displaying an example file name in the dialog
        """
        super().__init__(parent)
        self.ui = Ui_Dialog()
        self.ui.setupUi(self)
        self.settings = QtCore.QSettings()
        self.example_name_function = example_name_function

        self.load_settings()

        # signals
        self.ui.radioButton_replace.toggled.connect(self.on_mode)
        self.ui.toolButton_directory.clicked.connect(self.on_select_directory)
        self.ui.groupBox_name.toggled.connect(self.update_example)
        for name in COMPONENT_CHECKBOXES.values():
            getattr(self.ui, name).toggled.connect(self.update_example)
        self.ui.buttonBox.accepted.connect(self.on_accept)

        self.on_mode()
        self.update_example()

    def get_options(self):
        """Return the compression options as a dictionary

        The keys are the keyword arguments of
        :func:`dckit.main.DCKit.compress_datasets`.
        """
        replace = self.ui.radioButton_replace.isChecked()
        if replace:
            path_out = None
            preserve_structure = False
            name_components = None
        else:
            text = self.ui.lineEdit_directory.text().strip()
            path_out = pathlib.Path(text).expanduser() if text else None
            preserve_structure = self.ui.checkBox_structure.isChecked()
            if self.ui.groupBox_name.isChecked():
                name_components = [
                    comp for comp, name in COMPONENT_CHECKBOXES.items()
                    if getattr(self.ui, name).isChecked()]
            else:
                name_components = None
        return {"replace": replace,
                "path_out": path_out,
                "preserve_structure": preserve_structure,
                "name_components": name_components,
                }

    def load_settings(self):
        """Set the widgets according to the QSettings"""
        st = self.settings
        replace = bool(int(st.value("compress/replace", "0")))
        self.ui.radioButton_replace.setChecked(replace)
        self.ui.radioButton_directory.setChecked(not replace)
        self.ui.lineEdit_directory.setText(
            str(st.value("compress/output directory", "")))
        self.ui.checkBox_structure.setChecked(
            bool(int(st.value("compress/preserve structure", "0"))))
        self.ui.groupBox_name.setChecked(
            bool(int(st.value("compress/custom name", "1"))))
        components = str(st.value(
            "compress/name components",
            ",".join(NAME_COMPONENTS_DEFAULT))).split(",")
        for comp, name in COMPONENT_CHECKBOXES.items():
            getattr(self.ui, name).setChecked(comp in components)

    def save_settings(self):
        """Store the current options in the QSettings"""
        st = self.settings
        st.setValue("compress/replace",
                    str(int(self.ui.radioButton_replace.isChecked())))
        st.setValue("compress/output directory",
                    self.ui.lineEdit_directory.text().strip())
        st.setValue("compress/preserve structure",
                    str(int(self.ui.checkBox_structure.isChecked())))
        st.setValue("compress/custom name",
                    str(int(self.ui.groupBox_name.isChecked())))
        st.setValue("compress/name components",
                    ",".join(comp for comp, name
                             in COMPONENT_CHECKBOXES.items()
                             if getattr(self.ui, name).isChecked()))

    @QtCore.pyqtSlot()
    def on_accept(self):
        options = self.get_options()
        if not options["replace"]:
            path_out = options["path_out"]
            if path_out is None:
                message = "Please select an output directory!"
            elif not path_out.is_absolute():
                # A relative path would be relative to the current working
                # directory of DCKit, which users cannot know.
                message = (f"The output directory '{path_out}' is not an "
                           "absolute path! Please select an output "
                           "directory.")
            elif path_out.exists() and not path_out.is_dir():
                message = (f"The output directory '{path_out}' is not a "
                           "directory! Please select an output directory.")
            else:
                message = None
            if message is not None:
                message_box.nothing_todo(message=message)
                return
        self.save_settings()
        self.accept()

    @QtCore.pyqtSlot()
    def on_mode(self):
        """Enable/disable widgets depending on the output location"""
        directory = not self.ui.radioButton_replace.isChecked()
        self.ui.widget_directory.setEnabled(directory)
        self.ui.groupBox_name.setEnabled(directory)
        self.update_example()

    @QtCore.pyqtSlot()
    def on_select_directory(self):
        path = QtWidgets.QFileDialog.getExistingDirectory(
            self, "Output directory", self.ui.lineEdit_directory.text())
        if path:
            self.ui.lineEdit_directory.setText(path)

    @QtCore.pyqtSlot()
    def update_example(self):
        """Show an example file name for the current options"""
        if self.example_name_function is None:
            self.ui.label_example.setVisible(False)
            return
        options = self.get_options()
        if options["replace"]:
            text = "The original file names are kept."
        else:
            try:
                name = self.example_name_function(options["name_components"])
            except Exception as exc:
                text = f"Example: (not available: {exc})"
            else:
                text = f"Example: {name}"
        self.ui.label_example.setText(text)
