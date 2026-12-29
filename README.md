# Geo Workbench

A lightweight **QGIS + Python** plugin for vector geometry quality assurance, batch reprojection, metric buffer and coverage analysis, and GeoPackage export. Built for repeatable GIS data preparation and introductory surveying workflows.

![Geo Workbench plugin dialog, with synthetic demo points and a local UTM CRS](docs/dialog.png)

## Research-oriented example: coverage sensitivity

The new coverage study mode addresses two practical GIS pitfalls: counting overlapping buffer area more than once, and assuming projected metre units imply equally accurate ground distances. It runs a reproducible comparison across two user-selected projected CRSs and multiple buffer radii, measuring every polygon on the WGS84 ellipsoid and exporting each dissolved footprint and a comparison CSV. The accompanying offline HTML report presents rounded metrics, projection differences, overlap and direct links to each exported footprint. Open it directly from the plugin with **Open HTML report**.

See the [mini study and methods](studies/coverage_method.md), [measured results](studies/coverage_results.csv), and the experiment below. Both synthetic sites use an identical three-point arrangement, and the 12 conditions isolate the effect of projection, overlap, and radius. The data is fictional; the results are calculated, not invented field observations.

![Coverage sensitivity experiment](studies/coverage_sensitivity.png)

## What it does

- Select one or more vector layers already open in QGIS.
- Audit every feature for missing/empty or invalid GEOS geometry; write a per-feature issue CSV, optionally repair invalid geometry with QGIS Fix Geometries, and reject remaining issues instead of silently dropping features.
- Reproject layers to a target coordinate reference system (CRS), with another geometry and feature-count check after transformation.
- Optionally create a planar, per-feature buffer in metres (no dissolving). Buffering requires a projected CRS whose units are metres.
- Optionally dissolve buffers per input layer to obtain unique coverage polygons and planar area in m² without double-counting overlapping buffers.
- Export each resulting vector layer to its own GeoPackage. The original layers are not overwritten.
- Write a CSV report recording source and target CRS, feature counts, geometry issues, repair status, buffer distance, coverage area, output filenames, and processing status.
- Create a new output folder for every run to avoid overwriting earlier results; optionally load successful outputs back into QGIS.

The implementation uses PyQGIS, Qt widgets, and the native QGIS Processing algorithms. There are no external Python package dependencies beyond a standard QGIS installation.

## Install & run

1. Install QGIS 3.40 or later. The initial release was tested using QGIS 3.40.6 on Linux.
2. Download [the installable ZIP](downloads/geo_workbench.zip).
3. In QGIS, open **Plugins → Manage and Install Plugins → Install from ZIP**, choose the ZIP, then enable **Geo Workbench**.
4. Add your vector layers to the project. Open **Plugins → Geo Workbench → Batch reproject & buffer**, or use the toolbar icon.
5. Check your input layers, select a suitable target CRS, set a buffer distance (0 = disabled), optionally enable geometry repair and dissolved coverage, and select an existing destination folder. Click **Run**.

### Try the included sample

The three points in [examples/sample_points.geojson](examples/sample_points.geojson) are synthetic demonstration coordinates near Valencia, not actual survey observations.

| Parameter | Example |
| --- | --- |
| Input | sample_points.geojson (EPSG:4326) |
| Target CRS | EPSG:32630 (WGS 84 / UTM zone 30N) |
| Buffer distance | 100 m |
| Dissolved coverage | Enabled |
| Expected outputs | 3 reprojected points, 3 undissolved buffer polygons, coverage layer with unique area, run_report.csv, geometry_issues.csv |

Use a projected CRS suitable for the actual area. EPSG:32630 is appropriate for this sample, not every geographic region. Results are planar buffers, not geodesic distances. The plugin does not assign an unknown input CRS, guarantee that geometry repair preserves topology, or replace survey-quality accuracy assessment. The repair option works only on copies and reports failures; empty geometries require manual cleanup.

## Build and validate

Build the installable ZIP from the source using Python:

```sh
python scripts/package_plugin.py
```

The resulting file is `dist/geo_workbench.zip`. The repository also contains a ready-to-install copy in `downloads/`.

Run the integration tests with a Python interpreter that can import the installed QGIS libraries. For a standard Debian/Ubuntu QGIS installation:

```sh
QT_QPA_PLATFORM=offscreen /usr/bin/python3 tests/test_integration.py
```

**Validation (v0.4.0):** eleven integration tests passed on QGIS 3.40.6, including real native reprojection/buffering, GeoPackage round-trip, approximate planar buffer area, attribute preservation, invalid inputs, output isolation, per-feature geometry auditing, optional invalid-polygon repair, unduplicated buffer coverage, failure handling, coverage sensitivity, creation of both plugin dialogs, and HTML report output and escaping. The GUI was exercised offscreen; additional interactive checks on other operating systems are welcome.

在插件菜单中选择 **Coverage sensitivity study** 进行覆盖范围敏感性分析，完成后点击 **Open HTML report** 即可打开离线对比报告，查看净覆盖面积、重叠比例及相对基准投影的面积差异，并获取对应图层。

## 中文说明

**Geo Workbench（地理空间批处理工具）**是一款基于 QGIS、Python 与 PyQGIS 的轻量级插件，面向 GIS 数据预处理与测绘工程学习场景。

主要功能：逐要素几何质量检查（空几何/无效几何）、可选修复、批量坐标系转换、按米生成缓冲区、融合重叠缓冲面并计算净覆盖面积、导出 GeoPackage 和 CSV 质量审计报告。每次处理创建独立成果目录，不覆盖原始数据，支持将成果重新加载到 QGIS。

示例：将自带的三个虚构测点从 WGS 84（EPSG:4326）转换到 UTM 30N（EPSG:32630），并生成各测点 100 米的缓冲区；输出点图层、缓冲面图层、融合覆盖面与两份 CSV 报告。

## License

GPL-3.0-or-later. See [LICENSE](LICENSE).
