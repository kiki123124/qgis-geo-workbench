"""Batch vector processing with explicit CRS and output isolation."""
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
import csv
import math
import re
import tempfile

import processing
from qgis.core import (
    Qgis, QgsProcessingContext, QgsProcessingFeedback, QgsProject,
    QgsVectorFileWriter, QgsVectorLayer,
)


@dataclass(frozen=True)
class LayerResult:
    layer: str
    source_crs: str
    target_crs: str
    input_features: int
    reprojected_file: str = ""
    reprojected_features: int = 0
    buffer_file: str = ""
    buffer_features: int = 0
    input_missing_geometry: int = 0
    input_invalid_geometry: int = 0
    repair_attempted: bool = False
    coverage_file: str = ""
    coverage_area_m2: float = 0.0
    status: str = "ok"
    message: str = ""


@dataclass(frozen=True)
class BatchResult:
    folder: Path
    report: Path
    geometry_report: Path
    layers: tuple


def safe_name(name):
    """ASCII-only filesystem stem; ordinal prefixes prevent collisions."""
    stem = re.sub(r"[^A-Za-z0-9_-]+", "_", name).strip("_-")
    return stem[:48] or "layer"


def validate_options(layers, target_crs, buffer_m, output_dir):
    if not layers:
        raise ValueError("Select at least one spatial vector layer.")
    if not target_crs.isValid():
        raise ValueError("Select a valid target CRS.")
    if not math.isfinite(buffer_m) or buffer_m < 0:
        raise ValueError("Buffer distance must be a finite non-negative number.")
    if buffer_m > 0 and (target_crs.isGeographic() or
                         target_crs.mapUnits() != Qgis.DistanceUnit.Meters):
        raise ValueError("Metric buffering requires a projected CRS with metre units.")
    folder = Path(output_dir).expanduser()
    if not folder.is_dir():
        raise ValueError("Choose an existing output folder.")
    return folder


def _write_gpkg(layer, path, context):
    options = QgsVectorFileWriter.SaveVectorOptions()
    options.driverName = "GPKG"
    options.fileEncoding = "UTF-8"
    options.layerName = path.stem
    result = QgsVectorFileWriter.writeAsVectorFormatV3(
        layer, str(path), context.transformContext(), options
    )
    if result[0] != QgsVectorFileWriter.NoError:
        path.unlink(missing_ok=True)
        raise RuntimeError(f"GeoPackage export failed: {result}")
    check = QgsVectorLayer(str(path), path.stem, "ogr")
    if not check.isValid():
        path.unlink(missing_ok=True)
        raise RuntimeError(f"Cannot reopen output: {path.name}")
    return check.featureCount()


def _geometry_issues(layer):
    """Return feature IDs and quality problems without changing the input."""
    issues = []
    for feature in layer.getFeatures():
        geom = feature.geometry()
        if geom.isNull() or geom.isEmpty():
            issues.append((feature.id(), "missing_or_empty"))
        elif not geom.isGeosValid():
            issues.append((feature.id(), "invalid_geometry"))
    return issues


def run_batch(layers, target_crs, buffer_m, output_dir, on_progress=None,
              *, repair_invalid=False, coverage=False):
    """Audit, optionally repair, reproject, buffer and measure unique coverage.

    Each run writes GeoPackages, a per-layer execution report and a per-feature
    geometry audit. Source data is never edited. Missing geometry is reported
    instead of being silently dropped. Repair may change geometry topology.
    """
    layers = list(layers)
    root = validate_options(layers, target_crs, buffer_m, output_dir)
    if coverage and buffer_m <= 0:
        raise ValueError("Coverage requires a positive buffer distance.")
    folder = Path(tempfile.mkdtemp(
        prefix=f"geo_{datetime.now():%Y%m%d_%H%M%S}_", dir=str(root)
    ))
    context = QgsProcessingContext()
    context.setProject(QgsProject.instance())
    feedback = QgsProcessingFeedback()
    results, issues_log = [], []
    for index, source in enumerate(layers, 1):
        name = source.name()
        source_crs = source.crs().authid()
        target_id = target_crs.authid() or target_crs.description()
        input_count = source.featureCount()
        reproj_file = buffer_file = coverage_file = ""
        reproj_count = buffer_count = invalid_count = missing_count = 0
        area = 0.0
        repaired = False
        status, message = "ok", ""
        stem = f"{index:03d}_{safe_name(name)}"
        try:
            if not isinstance(source, QgsVectorLayer) or not source.isValid():
                raise ValueError("Not a valid vector layer.")
            if not source.isSpatial() or not source.crs().isValid():
                raise ValueError("Layer must contain geometry and have a valid source CRS.")
            issues = _geometry_issues(source)
            missing_count = sum(kind == "missing_or_empty" for _, kind in issues)
            invalid_count = sum(kind == "invalid_geometry" for _, kind in issues)
            issues_log.extend((index, name, fid, kind, "input") for fid, kind in issues)
            if missing_count:
                raise ValueError(f"{missing_count} features have missing/empty geometry; see audit.")
            working = source
            if invalid_count:
                if not repair_invalid:
                    raise ValueError(f"{invalid_count} invalid geometries; enable repair or correct input.")
                repaired = True
                working = processing.run(
                    "native:fixgeometries",
                    {"INPUT": source, "OUTPUT": "memory:"},
                    context=context, feedback=feedback,
                )["OUTPUT"]
                remaining = _geometry_issues(working)
                issues_log.extend((index, name, fid, kind, "after_repair") for fid, kind in remaining)
                if remaining or working.featureCount() != input_count:
                    raise RuntimeError("Repair left geometry issues or changed feature count; inspect data.")
            projected = processing.run(
                "native:reprojectlayer",
                {"INPUT": working, "TARGET_CRS": target_crs, "OUTPUT": "memory:"},
                context=context, feedback=feedback,
            )["OUTPUT"]
            projected_issues = _geometry_issues(projected)
            issues_log.extend((index, name, fid, kind, "after_reprojection")
                              for fid, kind in projected_issues)
            if projected_issues or projected.featureCount() != input_count:
                raise RuntimeError("Reprojection left geometry issues or changed feature count.")
            path = folder / f"{stem}_reprojected.gpkg"
            reproj_count = _write_gpkg(projected, path, context)
            reproj_file = path.name
            if buffer_m > 0:
                buffered = processing.run(
                    "native:buffer",
                    {"INPUT": projected, "DISTANCE": buffer_m, "SEGMENTS": 24,
                     "END_CAP_STYLE": 0, "JOIN_STYLE": 0, "MITER_LIMIT": 2,
                     "DISSOLVE": False, "OUTPUT": "memory:"},
                    context=context, feedback=feedback,
                )["OUTPUT"]
                path = folder / f"{stem}_buffer.gpkg"
                buffer_count = _write_gpkg(buffered, path, context)
                buffer_file = path.name
                if coverage:
                    dissolved = processing.run(
                        "native:dissolve",
                        {"INPUT": buffered, "OUTPUT": "memory:"},
                        context=context, feedback=feedback,
                    )["OUTPUT"]
                    area = sum(feature.geometry().area() for feature in dissolved.getFeatures())
                    path = folder / f"{stem}_coverage.gpkg"
                    _write_gpkg(dissolved, path, context)
                    coverage_file = path.name
        except Exception as exc:
            status = "partial" if reproj_file else "error"
            message = str(exc)
        results.append(LayerResult(
            layer=name, source_crs=source_crs, target_crs=target_id, input_features=input_count,
            reprojected_file=reproj_file, reprojected_features=reproj_count,
            buffer_file=buffer_file, buffer_features=buffer_count,
            input_missing_geometry=missing_count, input_invalid_geometry=invalid_count,
            repair_attempted=repaired, coverage_file=coverage_file, coverage_area_m2=area,
            status=status, message=message,
        ))
        if on_progress is not None:
            on_progress(index, len(layers), results[-1])
    report = folder / "run_report.csv"
    fields = tuple(LayerResult.__dataclass_fields__)
    with report.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields + ("buffer_metres",))
        writer.writeheader()
        for row in results:
            values = {field: getattr(row, field) for field in fields}
            values["buffer_metres"] = buffer_m
            writer.writerow(values)
    audit = folder / "geometry_issues.csv"
    with audit.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(("layer_index", "layer", "feature_id", "issue", "stage"))
        writer.writerows(issues_log)
    return BatchResult(folder, report, audit, tuple(results))
