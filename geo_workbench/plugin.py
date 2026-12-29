"""QGIS desktop integration and a compact batch processing dialog."""
from pathlib import Path

from qgis.PyQt.QtCore import Qt, QUrl
from qgis.PyQt.QtGui import QIcon, QDesktopServices
from qgis.PyQt.QtWidgets import (
    QAction, QCheckBox, QComboBox, QDialog, QDoubleSpinBox, QFileDialog,
    QFormLayout, QHBoxLayout, QLabel, QLineEdit, QListWidget,
    QListWidgetItem, QMessageBox, QProgressBar, QPushButton, QVBoxLayout,
)
from qgis.core import Qgis, QgsCoordinateReferenceSystem, QgsProject, QgsVectorLayer, QgsWkbTypes
from qgis.gui import QgsProjectionSelectionWidget

from .core import run_batch
from .sensitivity import coverage_study, parse_radii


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


class SensitivityDialog(QDialog):
    """A separate study form, leaving the ordinary batch dialog unchanged."""
    def __init__(self, iface):
        super().__init__(iface.mainWindow())
        self.setWindowTitle("Geo Workbench | Coverage sensitivity")
        self.resize(600, 330)
        layout = QVBoxLayout(self)
        intro = QLabel("<b>Compare coverage methods</b><br>"
                       "Vary buffer distance and projection; measure all output areas on WGS84.")
        intro.setWordWrap(True)
        layout.addWidget(intro)
        form = QFormLayout()
        self.points = QComboBox()
        for layer in QgsProject.instance().mapLayers().values():
            if (isinstance(layer, QgsVectorLayer) and layer.isValid()
                    and layer.geometryType() == Qgis.GeometryType.Point
                    and not QgsWkbTypes.isMultiType(layer.wkbType())):
                self.points.addItem(layer.name(), layer.id())
        form.addRow("Point layer", self.points)
        self.baseline = QgsProjectionSelectionWidget()
        self.baseline.setCrs(QgsProject.instance().crs())
        form.addRow("Baseline local CRS", self.baseline)
        self.alternative = QgsProjectionSelectionWidget()
        self.alternative.setCrs(QgsCoordinateReferenceSystem("EPSG:3857"))
        form.addRow("Comparison CRS", self.alternative)
        self.radii = QLineEdit("100, 250, 500")
        form.addRow("Buffer distances (m)", self.radii)
        self.folder = QLineEdit()
        browse = QPushButton("Browse…")
        browse.clicked.connect(self._browse)
        row = QHBoxLayout()
        row.addWidget(self.folder, 1)
        row.addWidget(browse)
        form.addRow("Output folder", row)
        layout.addLayout(form)
        hint = QLabel("Use a suitable local projected baseline CRS; comparison CRS is a "
                      "sensitivity test, not a recommended analysis CRS. This is Euclidean "
                      "buffer coverage, not actual travel accessibility.")
        hint.setWordWrap(True)
        layout.addWidget(hint)
        self.status = QLabel("Ready")
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        buttons = QHBoxLayout()
        self.report_path = None
        self.report_button = QPushButton("Open HTML report")
        self.report_button.setEnabled(False)
        self.report_button.clicked.connect(self._open_report)
        buttons.addWidget(self.report_button)
        buttons.addStretch()
        close = QPushButton("Close")
        close.clicked.connect(self.reject)
        self.run_button = QPushButton("Run study")
        self.run_button.clicked.connect(self._run)
        buttons.addWidget(close)
        buttons.addWidget(self.run_button)
        layout.addLayout(buttons)

    def _browse(self):
        selected = QFileDialog.getExistingDirectory(self, "Select output folder", self.folder.text())
        if selected:
            self.folder.setText(selected)

    def _open_report(self):
        if self.report_path is not None:
            if not QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.report_path))):
                QMessageBox.warning(self, "Coverage sensitivity", f"Open manually: {self.report_path}")

    def _run(self):
        self.run_button.setEnabled(False)
        self.report_button.setEnabled(False)
        self.report_path = None
        try:
            if not self.folder.text().strip():
                raise ValueError("Choose an output folder.")
            report, records = coverage_study(
                QgsProject.instance().mapLayer(self.points.currentData()),
                self.baseline.crs(), self.alternative.crs(), parse_radii(self.radii.text()),
                self.folder.text().strip(),
            )
            self.report_path = report.parent / "coverage_report.html"
            self.report_button.setEnabled(self.report_path.is_file())
            self.status.setText(f"{len(records)} conditions tested. CSV: {report}\nOpen HTML report to compare results.")
            QMessageBox.information(self, "Coverage sensitivity", self.status.text())
        except Exception as exc:
            self.status.setText(str(exc))
            QMessageBox.warning(self, "Coverage sensitivity", str(exc))
        finally:
            self.run_button.setEnabled(True)


class GeoWorkbenchPlugin:
    def __init__(self, iface):
        self.iface = iface
        self.action = None
        self.study_action = None
        self.menu = "&Geo Workbench"

    def initGui(self):
        self.action = QAction(
            QIcon(str(Path(__file__).with_name("icon.svg"))),
            "Batch reproject & buffer", self.iface.mainWindow()
        )
        self.action.triggered.connect(self.run)
        self.iface.addPluginToMenu(self.menu, self.action)
        self.iface.addToolBarIcon(self.action)
        self.study_action = QAction("Coverage sensitivity study", self.iface.mainWindow())
        self.study_action.triggered.connect(self.run_study)
        self.iface.addPluginToMenu(self.menu, self.study_action)

    def unload(self):
        if self.action is not None:
            self.iface.removePluginMenu(self.menu, self.action)
            self.iface.removeToolBarIcon(self.action)
            self.action.deleteLater()
            self.action = None
        if self.study_action is not None:
            self.iface.removePluginMenu(self.menu, self.study_action)
            self.study_action.deleteLater()
            self.study_action = None

    def run(self):
        WorkbenchDialog(self.iface).exec_()

    def run_study(self):
        SensitivityDialog(self.iface).exec_()
