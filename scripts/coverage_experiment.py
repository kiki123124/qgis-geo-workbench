"""Controlled two-latitude experiment with fictional points and fixed UTM layout."""
from pathlib import Path
import csv
import sys
import tempfile
from dataclasses import asdict

from qgis.core import (QgsApplication, QgsCoordinateReferenceSystem,
                       QgsCoordinateTransform, QgsFeature, QgsGeometry,
                       QgsPointXY, QgsProject, QgsVectorLayer)

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
app = QgsApplication([], False)
app.initQgis()
sys.path.append(str(Path(QgsApplication.pkgDataPath()) / "python" / "plugins"))
from processing.core.Processing import Processing
Processing.initialize()
from geo_workbench.sensitivity import coverage_study

CENTRES = [
    ("Guangzhou-like", 113.26, 23.13, "EPSG:32649"),
    ("Valencia-like", -0.33, 39.48, "EPSG:32630"),
]
WGS84 = QgsCoordinateReferenceSystem("EPSG:4326")
WEB = QgsCoordinateReferenceSystem("EPSG:3857")


def synthetic_cluster(longitude, latitude, local):
    transform = QgsCoordinateTransform(WGS84, local, QgsProject.instance())
    center = transform.transform(QgsPointXY(longitude, latitude))
    layer = QgsVectorLayer(f"Point?crs={local.authid()}", "Synthetic facilities", "memory")
    features = []
    for dx, dy in [(0, 0), (180, 0), (90, 155.8846)]:
        f = QgsFeature()
        f.setGeometry(QgsGeometry.fromPointXY(QgsPointXY(center.x()+dx, center.y()+dy)))
        features.append(f)
    assert layer.dataProvider().addFeatures(features)[0]
    layer.updateExtents()
    return layer


def main():
    results = []
    with tempfile.TemporaryDirectory() as folder:
        for place, lon, lat, epsg in CENTRES:
            local = QgsCoordinateReferenceSystem(epsg)
            points = synthetic_cluster(lon, lat, local)
            _, cases = coverage_study(points, local, WEB, [100, 250, 500], folder)
            for c in cases:
                row = asdict(c)
                row.pop("footprint_file")
                results.append({"synthetic_site": place, **row})
    path = ROOT / "studies" / "coverage_results.csv"
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=tuple(results[0]))
        writer.writeheader()
        writer.writerows(results)
    for row in results:
        if row["radius_m"] == 250:
            print(row["synthetic_site"], row["projection"],
                  round(row["overlap_share_pct"], 2), round(row["change_vs_baseline_pct"], 2))
    print(path)


if __name__ == "__main__":
    main()
