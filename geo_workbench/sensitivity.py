"""Reproducible buffer coverage sensitivity study across projected CRS and radii.

All areas are measured on the WGS84 ellipsoid, so the compared footprints
use the same area definition. Buffers themselves are planar in each test CRS.
"""
from dataclasses import dataclass, asdict
from pathlib import Path
from datetime import datetime
import csv
import math
import tempfile

import processing
from qgis.core import (
    Qgis, QgsDistanceArea, QgsProcessingContext, QgsProcessingFeedback,
    QgsProject, QgsVectorLayer, QgsWkbTypes,
)
from .core import _geometry_issues, _write_gpkg
from .report import write_coverage_report


@dataclass(frozen=True)
class CoverageMetric:
    projection: str
    crs: str
    radius_m: float
    point_count: int
    summed_ellipsoid_area_m2: float
    unique_ellipsoid_area_m2: float
    overlap_share_pct: float
    change_vs_baseline_pct: float
    footprint_file: str


def parse_radii(value):
    """Parse a small list of unique positive metre distances."""
    radii = sorted(set(float(part.strip()) for part in value.split(",") if part.strip()))
    if not radii or len(radii) > 20 or any(not math.isfinite(x) or not 0 < x <= 100000 for x in radii):
        raise ValueError("Enter 1–20 positive distances up to 100,000 m, separated by commas.")
    return radii


def _require_metric(crs):
    if not crs.isValid() or crs.isGeographic() or crs.mapUnits() != Qgis.DistanceUnit.Meters:
        raise ValueError("Both study CRSs must be projected coordinate systems with metre units.")


def _ellipsoid_total(layer, context):
    measurement = QgsDistanceArea()
    measurement.setSourceCrs(layer.crs(), context.transformContext())
    measurement.setEllipsoid("WGS84")
    if not measurement.willUseEllipsoid():
        raise RuntimeError("WGS84 ellipsoidal measurement unavailable.")
    total = sum(abs(measurement.measureArea(f.geometry())) for f in layer.getFeatures())
    if not math.isfinite(total):
        raise RuntimeError("Non-finite footprint area.")
    return total


def coverage_study(points, baseline_crs, alternative_crs, radii, output_dir):
    """Run a controlled comparison and export a footprint for every condition.

    Baseline is a user-selected appropriate local projected CRS, not universally
    correct ground truth. Other projected CRSs can distort planar distances.
    Overlap share is (sum of individual areas - union area) / sum, not percent
    of a municipal boundary or an accessibility score.
    """
    if not isinstance(points, QgsVectorLayer) or not points.isValid() or not points.crs().isValid():
        raise ValueError("Select a valid georeferenced point layer.")
    if points.geometryType() != Qgis.GeometryType.Point or QgsWkbTypes.isMultiType(points.wkbType()):
        raise ValueError("Use a single-point feature layer, not lines/polygons or MultiPoint.")
    if points.featureCount() < 1 or _geometry_issues(points):
        raise ValueError("Input must have at least one point, without null or invalid geometry.")
    for crs in (baseline_crs, alternative_crs):
        _require_metric(crs)
    if baseline_crs == alternative_crs:
        raise ValueError("Choose two distinct CRSs.")
    radii = parse_radii(",".join(str(r) for r in radii))
    root = Path(output_dir).expanduser()
    if not root.is_dir():
        raise ValueError("Choose an existing output folder.")
    folder = Path(tempfile.mkdtemp(prefix=f"coverage_{datetime.now():%Y%m%d_%H%M%S}_", dir=root))
    context = QgsProcessingContext()
    context.setProject(QgsProject.instance())
    feedback = QgsProcessingFeedback()
    baseline = {}
    records = []
    for label, crs in (("baseline", baseline_crs), ("alternative", alternative_crs)):
        layer = processing.run(
            "native:reprojectlayer",
            {"INPUT": points, "TARGET_CRS": crs, "OUTPUT": "memory:"},
            context=context, feedback=feedback,
        )["OUTPUT"]
        if layer.featureCount() != points.featureCount() or _geometry_issues(layer):
            raise RuntimeError(f"Projection failed quality checks: {crs.authid()}")
        for index, radius in enumerate(radii, 1):
            buffered = processing.run(
                "native:buffer",
                {"INPUT": layer, "DISTANCE": radius, "SEGMENTS": 48,
                 "END_CAP_STYLE": 0, "JOIN_STYLE": 0, "MITER_LIMIT": 2,
                 "DISSOLVE": False, "OUTPUT": "memory:"},
                context=context, feedback=feedback,
            )["OUTPUT"]
            footprint = processing.run(
                "native:dissolve", {"INPUT": buffered, "OUTPUT": "memory:"},
                context=context, feedback=feedback,
            )["OUTPUT"]
            if buffered.featureCount() != points.featureCount() or _geometry_issues(buffered) or _geometry_issues(footprint):
                raise RuntimeError("Buffer failed quality checks.")
            total = _ellipsoid_total(buffered, context)
            unique = _ellipsoid_total(footprint, context)
            if total <= 0 or unique <= 0 or unique > total * 1.000001:
                raise RuntimeError("Unexpected footprint area; inspect input and projection.")
            if label == "baseline":
                baseline[radius] = unique
            change = 100 * (unique / baseline[radius] - 1)
            overlap = max(0, 100 * (total - unique) / total)
            path = folder / f"{label}_{index:02d}_footprint.gpkg"
            _write_gpkg(footprint, path, context)
            records.append(CoverageMetric(
                label, crs.authid() or crs.description(), radius, points.featureCount(),
                total, unique, overlap, change, path.name
            ))
    report = folder / "sensitivity.csv"
    with report.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=tuple(CoverageMetric.__dataclass_fields__))
        writer.writeheader()
        writer.writerows(asdict(record) for record in records)
    write_coverage_report(folder / "coverage_report.html", records, points.name())
    return report, tuple(records)
