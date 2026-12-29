"""Self-contained, offline coverage comparison report."""
from html import escape
from pathlib import Path
from urllib.parse import quote


def write_coverage_report(path, records, layer_name):
    """Report areas, overlap and baseline differences; paths are run-relative."""
    records = tuple(records)
    path = Path(path)
    worst = max(records, key=lambda r: abs(r.change_vs_baseline_pct))
    rows = []
    max_change = max(abs(r.change_vs_baseline_pct) for r in records) or 1
    for record in records:
        crs = escape(record.crs)
        role = escape(record.projection.title())
        delta = record.change_vs_baseline_pct
        width = min(100, abs(delta) / max_change * 100)
        chart = (
            f'<div class="bar" aria-hidden="true"><span style="width:{width:.2f}%"></span></div>'
        )
        rows.append(
            f'<tr><th scope="row">{role}<small>{crs}</small></th>'
            f'<td>{record.radius_m:,.2f}</td><td>{record.point_count:,}</td>'
            f'<td>{record.summed_ellipsoid_area_m2:,.2f}</td>'
            f'<td>{record.unique_ellipsoid_area_m2:,.2f}</td>'
            f'<td>{record.overlap_share_pct:.2f}%</td>'
            f'<td>{delta:+.2f}%{chart}</td>'
            f'<td><a href="{quote(record.footprint_file)}">GPKG</a></td></tr>'
        )
    page = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Geo Workbench | Coverage sensitivity report</title>
<style>
*{{box-sizing:border-box}} body{{margin:0;background:#f4f7f8;color:#17343d;
font:16px/1.55 system-ui,sans-serif}} main{{max-width:1260px;margin:auto;padding:36px 24px}}
h1{{font-size:clamp(25px,4vw,36px);margin:0}} p{{margin:8px 0 18px}}
.kicker{{font-size:14px;font-weight:700;color:#137787}}
.cards{{display:flex;gap:12px;flex-wrap:wrap;margin:24px 0}}
.card{{background:#fff;border:1px solid #d4e2e4;padding:14px 18px;border-radius:10px;flex:1;min-width:180px}}
.card b{{display:block;font-size:26px;color:#145968}} small{{display:block;color:#536c74;font-size:12px}}
.panel{{background:#fff;border:1px solid #d4e2e4;border-radius:12px;padding:20px;margin-bottom:18px}}
.scroller{{overflow:auto}} table{{border-collapse:collapse;width:100%;min-width:880px;font-variant-numeric:tabular-nums}}
th,td{{padding:12px 8px;border-bottom:1px solid #dce6e8;text-align:right}}
th:first-child,td:first-child{{text-align:left}} thead th{{background:#e9f2f3;font-size:13px}}
.bar{{height:5px;background:#e7edf0;border-radius:3px;margin-top:4px}}
.bar span{{display:block;height:100%;background:#22899a;border-radius:3px}}
a{{color:#006c7a}} h2{{font-size:20px;margin:0 0 12px}} footer{{color:#536c74;font-size:13px}}
@media print{{body{{background:white}} main{{padding:0}} table{{min-width:0;font-size:10px}}}}
</style></head><body><main>
<div class="kicker">GEO WORKBENCH / QGIS</div><h1>Coverage sensitivity report</h1>
<p>Input point layer: <strong>{escape(layer_name)}</strong></p>
<div class="cards">
<div class="card">Conditions evaluated<b>{len(records)}</b></div>
<div class="card">Input points<b>{records[0].point_count:,}</b></div>
<div class="card">Largest absolute area difference<b>{abs(worst.change_vs_baseline_pct):.2f}%</b>
<small>{escape(worst.crs)} · {worst.radius_m:g} m</small></div>
</div><section class="panel"><h2>Coverage comparison</h2>
<p>Area values use the WGS84 ellipsoid. Differences use the selected baseline at the same radius.</p>
<div class="scroller"><table><thead><tr><th>Projection</th><th>Radius (m)</th>
<th>Points</th><th>Summed area (m²)</th><th>Unique area (m²)</th>
<th>Overlap share</th><th>Change vs baseline</th><th>Footprint</th></tr></thead>
<tbody>{"".join(rows)}</tbody></table></div>
<p><a href="sensitivity.csv">Download complete CSV</a> · Footprint links open exported GeoPackage files.</p></section>
<section class="panel"><h2>How to interpret the results</h2>
<ul><li><b>Unique area</b> is the dissolved buffer footprint; overlaps are counted once.</li>
<li><b>Overlap share</b> is (summed area − unique area) / summed area × 100.</li>
<li><b>Change vs baseline</b> is (alternative unique area / baseline unique area − 1) × 100.
The bars compare absolute magnitude, not the sign or a statistical confidence interval.</li></ul>
<p>The buffer is planar in each selected CRS. The WGS84 ellipsoidal area definition makes
footprints comparable, but the selected baseline is not ground truth. This is not a
travel-time or population-coverage model.</p></section>
<footer>Generated locally by Geo Workbench. No network services required.</footer>
</main></body></html>"""
    path.write_text(page, encoding="utf-8")
    return path
