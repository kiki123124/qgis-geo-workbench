"""QGIS desktop integration and a compact batch processing dialog."""
from pathlib import Path

from qgis.PyQt.QtCore import Qt
from qgis.PyQt.QtGui import QIcon
from qgis.PyQt.QtWidgets import (
    QAction, QCheckBox, QDialog, QDoubleSpinBox, QFileDialog,
    QFormLayout, QHBoxLayout, QLabel, QLineEdit, QListWidget,
    QListWidgetItem, QMessageBox, QProgressBar, QPushButton, QVBoxLayout,
)
from qgis.core import QgsCoordinateReferenceSystem, QgsProject, QgsVectorLayer
from qgis.gui import QgsProjectionSelectionWidget

from .core import run_batch


class WorkbenchDialog(QDialog):
    def __init__(self, iface):
        super().__init__(iface.mainWindow())
        self.iface = iface
        self.setWindowTitle("Geo Workbench | Batch vector processing")
        self.resize(620, 540)
        layout = QVBoxLayout(self)

        intro = QLabel("<b>Batch reproject &amp; buffer</b><br>"
                       "Export loaded vector layers into a new GeoPackage run folder.")
        intro.setWordWrap(True)
        layout.addWidget(intro)
        layout.addWidget(QLabel("Input layers"))
        self.layers = QListWidget()
        for layer in QgsProject.instance().mapLayers().values():
            if isinstance(layer, QgsVectorLayer) and layer.isValid() and layer.isSpatial():
                item = QListWidgetItem(f"{layer.name()}  [{layer.crs().authid() or 'No CRS'}]")
                item.setData(Qt.UserRole, layer.id())
                item.setFlags(item.flags() | Qt.ItemIsUserCheckable)
                item.setCheckState(Qt.Checked)
                self.layers.addItem(item)
        layout.addWidget(self.layers, 1)
        picks = QHBoxLayout()
        for label, checked in (("Select all", True), ("Clear", False)):
            button = QPushButton(label)
            button.clicked.connect(lambda _, value=checked: self._select(value))
            picks.addWidget(button)
        picks.addStretch()
        layout.addLayout(picks)

        form = QFormLayout()
        self.crs = QgsProjectionSelectionWidget()
        project_crs = QgsProject.instance().crs()
        self.crs.setCrs(project_crs if project_crs.isValid()
                        else QgsCoordinateReferenceSystem("EPSG:4326"))
        form.addRow("Target CRS", self.crs)
        self.buffer = QDoubleSpinBox()
        self.buffer.setRange(0, 1000000)
        self.buffer.setDecimals(2)
        self.buffer.setSuffix(" m")
        self.buffer.setSpecialValueText("Off")
        self.buffer.setToolTip("Choose a suitable projected metre CRS for buffering.")
        form.addRow("Buffer distance", self.buffer)
        self.folder = QLineEdit()
        self.folder.setPlaceholderText("Choose an existing folder…")
        browse = QPushButton("Browse…")
        browse.clicked.connect(self._browse)
        folder_row = QHBoxLayout()
        folder_row.addWidget(self.folder, 1)
        folder_row.addWidget(browse)
        form.addRow("Output folder", folder_row)
        layout.addLayout(form)
        self.repair = QCheckBox("Repair invalid geometry before reprojection")
        self.repair.setToolTip("Repair may change geometry topology; original features are not edited.")
        layout.addWidget(self.repair)
        self.coverage = QCheckBox("Export dissolved buffer coverage and area (m²)")
        self.coverage.setEnabled(False)
        self.buffer.valueChanged.connect(self._update_coverage)
        layout.addWidget(self.coverage)
        self.add_results = QCheckBox("Add exported layers to this QGIS project")
        self.add_results.setChecked(True)
        layout.addWidget(self.add_results)
        hint = QLabel("Buffering uses planar metre units. For accurate distances, select a "
                     "suitable local projected CRS (e.g. the local UTM zone). "
                     "Input layers are never overwritten.")
        hint.setWordWrap(True)
        layout.addWidget(hint)
        self.progress = QProgressBar()
        self.progress.setRange(0, max(1, self.layers.count()))
        self.progress.setValue(0)
        layout.addWidget(self.progress)
        self.status = QLabel("Ready")
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        actions = QHBoxLayout()
        actions.addStretch()
        self.run_button = QPushButton("Run")
        self.run_button.setDefault(True)
        self.run_button.clicked.connect(self._run)
        close_button = QPushButton("Close")
        close_button.clicked.connect(self.reject)
        actions.addWidget(close_button)
        actions.addWidget(self.run_button)
        layout.addLayout(actions)

    def _update_coverage(self, value):
        self.coverage.setEnabled(value > 0)
        if value <= 0:
            self.coverage.setChecked(False)

    def _select(self, checked):
        for index in range(self.layers.count()):
            self.layers.item(index).setCheckState(Qt.Checked if checked else Qt.Unchecked)

    def _browse(self):
        folder = QFileDialog.getExistingDirectory(self, "Select output folder", self.folder.text())
        if folder:
            self.folder.setText(folder)

    def selected_layers(self):
        project = QgsProject.instance()
        return [
            layer for index in range(self.layers.count())
            if self.layers.item(index).checkState() == Qt.Checked
            for layer in [project.mapLayer(self.layers.item(index).data(Qt.UserRole))]
            if layer is not None
        ]

    def _progress(self, done, total, result):
        self.progress.setRange(0, total)
        self.progress.setValue(done)
        self.status.setText(f"{done}/{total}: {result.layer} — {result.status}")
        self.progress.repaint()
        self.status.repaint()

    def _run(self):
        if not self.folder.text().strip():
            QMessageBox.warning(self, "Geo Workbench", "Choose an output folder first.")
            return
        self.run_button.setEnabled(False)
        self.progress.reset()
        try:
            result = run_batch(
                self.selected_layers(), self.crs.crs(), self.buffer.value(),
                self.folder.text().strip(), self._progress,
                repair_invalid=self.repair.isChecked(), coverage=self.coverage.isChecked(),
            )
            if self.add_results.isChecked():
                for entry in result.layers:
                    for file_name in (entry.reprojected_file, entry.buffer_file, entry.coverage_file):
                        if file_name:
                            path = result.folder / file_name
                            layer = QgsVectorLayer(str(path), Path(file_name).stem, "ogr")
                            if layer.isValid():
                                QgsProject.instance().addMapLayer(layer)
            ok = sum(row.status == "ok" for row in result.layers)
            partial = sum(row.status == "partial" for row in result.layers)
            failed = sum(row.status == "error" for row in result.layers)
            message = (f"Finished: {ok} successful, {partial} partial, {failed} failed.\n"
                       f"Report: {result.report}\nGeometry audit: {result.geometry_report}")
            self.status.setText(message)
            box = QMessageBox.warning if (partial or failed) else QMessageBox.information
            box(self, "Geo Workbench", message)
        except Exception as exc:
            self.status.setText(f"Unable to complete: {exc}")
            QMessageBox.warning(self, "Geo Workbench", str(exc))
        finally:
            self.run_button.setEnabled(True)


class GeoWorkbenchPlugin:
    def __init__(self, iface):
        self.iface = iface
        self.action = None
        self.menu = "&Geo Workbench"

    def initGui(self):
        self.action = QAction(
            QIcon(str(Path(__file__).with_name("icon.svg"))),
            "Batch reproject & buffer", self.iface.mainWindow()
        )
        self.action.triggered.connect(self.run)
        self.iface.addPluginToMenu(self.menu, self.action)
        self.iface.addToolBarIcon(self.action)

    def unload(self):
        if self.action is not None:
            self.iface.removePluginMenu(self.menu, self.action)
            self.iface.removeToolBarIcon(self.action)
            self.action.deleteLater()
            self.action = None

    def run(self):
        WorkbenchDialog(self.iface).exec_()
