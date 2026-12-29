"""Run against real PyQGIS with QGIS's native processing algorithms."""
import csv
import math
from pathlib import Path
import sys
import tempfile
import unittest

from qgis.core import (
    Qgis, QgsApplication, QgsCoordinateReferenceSystem, QgsProject, QgsVectorLayer,
    QgsFeature, QgsGeometry,
)

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
app = QgsApplication([], True)
app.initQgis()
plugins = Path(QgsApplication.pkgDataPath()) / "python" / "plugins"
sys.path.append(str(plugins))
from processing.core.Processing import Processing
Processing.initialize()

from geo_workbench.core import run_batch, safe_name, validate_options


class GeoWorkbenchTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.layer = QgsVectorLayer(str(ROOT / "examples" / "sample_points.geojson"),
                                    "Demo points", "ogr")
        self.target = QgsCoordinateReferenceSystem("EPSG:32630")
        self.assertTrue(self.layer.isValid())
        self.assertEqual(self.layer.featureCount(), 3)

    def tearDown(self):
        QgsProject.instance().clear()
        self.tmp.cleanup()

    def test_reprojection_and_buffer(self):
        result = run_batch([self.layer], self.target, 100, self.tmp.name, coverage=True)
        entry = result.layers[0]
        self.assertEqual(entry.status, "ok", entry.message)
        self.assertEqual(entry.input_features, 3)
        self.assertEqual(entry.reprojected_features, 3)
        self.assertEqual(entry.buffer_features, 3)
        points = QgsVectorLayer(str(result.folder / entry.reprojected_file), "points", "ogr")
        buffers = QgsVectorLayer(str(result.folder / entry.buffer_file), "buffers", "ogr")
        self.assertTrue(points.isValid())
        self.assertTrue(buffers.isValid())
        self.assertEqual(points.crs().authid(), "EPSG:32630")
        self.assertEqual(buffers.crs().authid(), "EPSG:32630")
        self.assertEqual(self.layer.crs().authid(), "EPSG:4326")
        self.assertIn("point_id", points.fields().names())
        self.assertIn("point_id", buffers.fields().names())
        for feature in buffers.getFeatures():
            self.assertAlmostEqual(feature.geometry().area() / (math.pi * 100**2), 1, delta=.01)
        self.assertTrue((result.folder / entry.coverage_file).is_file())
        self.assertGreater(entry.coverage_area_m2, math.pi * 100**2)
        self.assertLess(entry.coverage_area_m2, 3 * math.pi * 100**2)
        with result.report.open(encoding="utf-8-sig") as handle:
            report = list(csv.DictReader(handle))
        self.assertEqual(report[0]["buffer_metres"], "100")
        self.assertEqual(report[0]["status"], "ok")

    def test_unique_outputs_and_duplicate_layer_names(self):
        result = run_batch([self.layer, self.layer], self.target, 0, self.tmp.name)
        second = run_batch([self.layer], self.target, 0, self.tmp.name)
        self.assertNotEqual(result.folder, second.folder)
        self.assertNotEqual(result.layers[0].reprojected_file, result.layers[1].reprojected_file)
        self.assertTrue(all(row.status == "ok" and not row.buffer_file for row in result.layers))

    def test_reject_geographic_crs_for_metric_buffer(self):
        with self.assertRaisesRegex(ValueError, "projected CRS"):
            validate_options([self.layer], QgsCoordinateReferenceSystem("EPSG:4326"), 50,
                             self.tmp.name)

    def test_invalid_input(self):
        for distance in [-1, float("nan"), float("inf")]:
            with self.assertRaises(ValueError):
                validate_options([self.layer], self.target, distance, self.tmp.name)
        with self.assertRaises(ValueError):
            validate_options([], self.target, 0, self.tmp.name)
        self.assertEqual(safe_name("../../测量点"), "layer")

    def test_dialog_and_entrypoint(self):
        from geo_workbench import classFactory
        from geo_workbench.plugin import WorkbenchDialog
        class TestIface:
            def mainWindow(self):
                return None
        QgsProject.instance().addMapLayer(self.layer)
        interface = TestIface()
        plugin = classFactory(interface)
        self.assertEqual(plugin.menu, "&Geo Workbench")
        dialog = WorkbenchDialog(interface)
        self.assertEqual(len(dialog.selected_layers()), 1)
        dialog._select(False)
        self.assertEqual(len(dialog.selected_layers()), 0)
        dialog._select(True)
        self.assertEqual(len(dialog.selected_layers()), 1)
        dialog.close()

    def test_geometry_audit_and_optional_repair(self):
        polygon = QgsVectorLayer("Polygon?crs=EPSG:32630", "Bowtie", "memory")
        feature = QgsFeature()
        feature.setGeometry(QgsGeometry.fromWkt(
            "POLYGON ((730000 4370000,730020 4370020,730020 4370000,730000 4370020,730000 4370000))"))
        polygon.dataProvider().addFeatures([feature])
        rejected = run_batch([polygon], self.target, 0, self.tmp.name)
        self.assertEqual(rejected.layers[0].status, "error")
        self.assertEqual(rejected.layers[0].input_invalid_geometry, 1)
        with rejected.geometry_report.open(encoding="utf-8-sig") as handle:
            self.assertEqual(list(csv.DictReader(handle))[0]["issue"], "invalid_geometry")
        repaired = run_batch([polygon], self.target, 0, self.tmp.name, repair_invalid=True)
        entry = repaired.layers[0]
        self.assertEqual(entry.status, "ok", entry.message)
        self.assertTrue(entry.repair_attempted)
        self.assertEqual(entry.reprojected_features, 1)
        self.assertFalse(next(polygon.getFeatures()).geometry().isGeosValid())
        validated = QgsVectorLayer(str(repaired.folder / entry.reprojected_file), "fixed", "ogr")
        self.assertTrue(next(validated.getFeatures()).geometry().isGeosValid())

    def test_empty_geometry_reported(self):
        layer = QgsVectorLayer("Point?crs=EPSG:32630", "No geometry", "memory")
        layer.dataProvider().addFeatures([QgsFeature()])
        run = run_batch([layer, self.layer], self.target, 0, self.tmp.name)
        self.assertEqual(run.layers[0].status, "error")
        self.assertEqual(run.layers[0].input_missing_geometry, 1)
        self.assertEqual(run.layers[1].status, "ok")

    def test_coverage_sensitivity(self):
        from geo_workbench.sensitivity import coverage_study
        report, results = coverage_study(
            self.layer, self.target, QgsCoordinateReferenceSystem("EPSG:3857"),
            [100, 250], self.tmp.name)
        self.assertEqual(len(results), 4)
        baseline, alternative = results[:2], results[2:]
        self.assertGreater(baseline[1].unique_ellipsoid_area_m2,
                           baseline[0].unique_ellipsoid_area_m2)
        self.assertGreater(baseline[1].overlap_share_pct, baseline[0].overlap_share_pct)
        self.assertTrue(all(x.change_vs_baseline_pct < -10 for x in alternative))
        self.assertEqual(baseline[0].change_vs_baseline_pct, 0)
        with report.open(encoding="utf-8-sig") as handle:
            self.assertEqual(len(list(csv.DictReader(handle))), 4)
        html = (report.parent / "coverage_report.html").read_text(encoding="utf-8")
        self.assertIn("Coverage sensitivity report", html)
        self.assertIn("Overlap share", html)
        self.assertIn("sensitivity.csv", html)
        for record in results:
            self.assertIn(record.footprint_file, html)
            layer = QgsVectorLayer(str(report.parent / record.footprint_file), "footprint", "ogr")
            self.assertTrue(layer.isValid())
            self.assertTrue(0 < record.unique_ellipsoid_area_m2 <= record.summed_ellipsoid_area_m2 * 1.000001)

    def test_sensitivity_options_and_dialog(self):
        from geo_workbench.sensitivity import parse_radii, coverage_study
        from geo_workbench.plugin import SensitivityDialog
        self.assertEqual(parse_radii("500,100,250,100"), [100, 250, 500])
        for invalid in ["", "0", "-100", "nan", "200000"]:
            with self.assertRaises(ValueError):
                parse_radii(invalid)
        with self.assertRaises(ValueError):
            coverage_study(self.layer, self.target, self.target, [100], self.tmp.name)
        class Interface:
            def mainWindow(self):
                return None
        QgsProject.instance().addMapLayer(self.layer)
        dialog = SensitivityDialog(Interface())
        self.assertEqual(dialog.points.count(), 1)
        self.assertEqual(dialog.alternative.crs().authid(), "EPSG:3857")
        self.assertFalse(dialog.report_button.isEnabled())
        dialog.close()

    def test_html_report_escapes_input_and_compares_areas(self):
        from geo_workbench.report import write_coverage_report
        from geo_workbench.sensitivity import CoverageMetric
        records = [
            CoverageMetric("baseline", "EPSG:32630", 100, 3, 300, 250, 16.67, 0, "base.gpkg"),
            CoverageMetric("alternative", "EPSG:3857", 100, 3, 200, 150, 25, -40, "alt.gpkg"),
        ]
        path = write_coverage_report(Path(self.tmp.name) / "report.html", records, "<script>alert(1)</script>")
        html = path.read_text(encoding="utf-8")
        self.assertNotIn("<script>", html)
        self.assertIn("&lt;script&gt;", html)
        self.assertIn("-40.00%", html)
        self.assertIn("base.gpkg", html)
        self.assertIn("alt.gpkg", html)

    def test_failed_layer_does_not_stop_other_layers(self):
        invalid_crs = QgsVectorLayer("Point", "Invalid CRS", "memory")
        invalid_crs.setCrs(QgsCoordinateReferenceSystem())
        result = run_batch([invalid_crs, self.layer], self.target, 0, self.tmp.name)
        self.assertEqual(result.layers[0].status, "error")
        self.assertEqual(result.layers[1].status, "ok")


if __name__ == "__main__":
    unittest.main(verbosity=2)
