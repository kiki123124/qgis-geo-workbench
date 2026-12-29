"""Build an installable QGIS plugin ZIP (no third-party dependencies)."""
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED

root = Path(__file__).resolve().parents[1]
target = root / "dist" / "geo_workbench.zip"
target.parent.mkdir(exist_ok=True)
with ZipFile(target, "w", ZIP_DEFLATED) as archive:
    for file in sorted((root / "geo_workbench").iterdir()):
        if file.is_file() and file.suffix in {".py", ".txt", ".svg"}:
            archive.write(file, file.relative_to(root))
print(target)
