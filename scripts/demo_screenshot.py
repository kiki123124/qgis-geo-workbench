"""Capture the actual plugin dialog with the included synthetic demonstration data."""
from pathlib import Path
import sys
import tempfile

from qgis.core import QgsApplication, QgsCoordinateReferenceSystem, QgsProject, QgsVectorLayer
from qgis.PyQt.QtWidgets import QApplication

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root))
app = QgsApplication([], True)
app.initQgis()
sys.path.append(str(Path(QgsApplication.pkgDataPath()) / "python" / "plugins"))
from processing.core.Processing import Processing
Processing.initialize()
from geo_workbench.plugin import WorkbenchDialog

class DemoInterface:
    def mainWindow(self):
        return None

layer = QgsVectorLayer(str(root / "examples" / "sample_points.geojson"), "Demo survey points", "ogr")
assert layer.isValid()
QgsProject.instance().addMapLayer(layer)
dialog = WorkbenchDialog(DemoInterface())
dialog.crs.setCrs(QgsCoordinateReferenceSystem("EPSG:32630"))
dialog.buffer.setValue(100)
dialog.coverage.setChecked(True)
dialog.repair.setChecked(True)
dialog.folder.setText("/tmp/geo-workbench-demo")
dialog.show()
QApplication.processEvents()
dialog.grab().save(str(root / "docs" / "dialog.png"))
dialog.close()
