# Mini study: How much does buffer methodology change a coverage estimate?

## Question

Facilities often have overlapping nominal service radii. A quick area calculation may sum each buffer without removing overlaps, or create a buffer in a convenient display projection rather than a local metric CRS. How much can those two choices alter the estimated coverage?

## Controlled design

We use **fictional points**, not real facilities or observed survey data. Two sites at representative Guangzhou-like and Valencia-like latitudes are generated from the same local UTM offsets: three points approximately 180 m apart in an equilateral triangle. The local projected CRS is EPSG:32649 and EPSG:32630 respectively; EPSG:3857 is a comparison projection, not a recommendation. The study varies the nominal planar radius (100, 250, 500 m).

Every resulting buffer polygon is measured on **the same WGS84 ellipsoid**. For each condition:

- Individual summed area: sum of the individually measured buffer areas.
- Unique area: ellipsoidal area of the dissolved footprint.
- Overlap share: (summed area − unique area) / summed area × 100%.
- Projection sensitivity: (comparison unique area / local UTM unique area − 1) × 100%.

These definitions separate the effect of overlap from that of generating a planar footprint in a different projection.

![Computed results](coverage_sensitivity.png)

## Measured results

| Fictional site | Nominal radius | Overlap share (local UTM) | Web Mercator unique area vs UTM |
|---|---:|---:|---:|
| Guangzhou-like | 100 m | 3.73% | −12.79% |
| Guangzhou-like | 250 m | 41.87% | −12.37% |
| Guangzhou-like | 500 m | 54.67% | −13.70% |
| Valencia-like | 100 m | 3.73% | −38.16% |
| Valencia-like | 250 m | 41.87% | −32.49% |
| Valencia-like | 500 m | 54.67% | −35.58% |

At a 250 m nominal radius, approximately 42% of the individual-area sum is overlap in the local UTM example. The unique footprint from the Web Mercator planar buffer is around 12% smaller in the Guangzhou-like example and 32% smaller in the Valencia-like example, even though the nominal buffer parameter is the same. This is a useful methodological warning, not a universal error rate.

## Limitations and reproducibility

The experiment uses synthetic points, not field measurements. The local UTM footprint is an appropriate comparison baseline, not absolute ground truth. The percentages depend on location, spatial arrangement, radius, projection and discretization. A straight-line buffer is not a road-network travel catchment. For actual accessibility studies one must also represent barriers, connectivity and impedance. Use a suitable local CRS for a real analysis. No claim is made about actual service coverage in either city.

Reproduce the experiment using QGIS 3.40+:

```sh
QT_QPA_PLATFORM=offscreen /usr/bin/python3 scripts/coverage_experiment.py
/usr/bin/python3 scripts/plot_study.py
```

The CSV contains all 12 measured conditions, and the plugin's **Coverage sensitivity study** menu supports user-provided point layers and exports the corresponding footprint GeoPackages and comparison CSV.

## Implementation reference

QGIS 3.40 [QgsDistanceArea API header](https://api.qgis.org/api/3.40/qgsdistancearea_8h_source.html) provides the ellipsoidal measurement functions used by the study.
