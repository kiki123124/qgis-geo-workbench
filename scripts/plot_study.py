"""Plot the measured sensitivity results (optional matplotlib)."""
from pathlib import Path
import csv
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.ticker import PercentFormatter

root = Path(__file__).resolve().parents[1]
with (root / "studies/coverage_results.csv").open() as handle:
    rows = list(csv.DictReader(handle))
fig, axes = plt.subplots(1, 2, figsize=(11.7, 4.4), constrained_layout=True)
colors = {"Guangzhou-like": "#16877b", "Valencia-like": "#394c9a"}
for site, color in colors.items():
    local = [r for r in rows if r["synthetic_site"] == site and r["projection"] == "baseline"]
    alternative = [r for r in rows if r["synthetic_site"] == site and r["projection"] == "alternative"]
    xs = [float(r["radius_m"]) for r in local]
    if site == "Guangzhou-like":
        axes[0].plot(xs, [float(r["overlap_share_pct"]) for r in local], "o-", lw=2.2,
                     color="#394c9a", label="Both sites (nearly identical)")
    axes[1].plot(xs, [float(r["change_vs_baseline_pct"]) for r in alternative], "o-",
                 lw=2.2, color=color, label=site)
axes[0].set_title("Overlap ignored by summing buffers", loc="left", fontweight="bold")
axes[1].set_title("Web Mercator coverage vs local UTM", loc="left", fontweight="bold")
axes[0].set_ylabel("Share of summed buffer area")
axes[1].set_ylabel("Change in unique ellipsoidal area")
axes[1].axhline(0, color="#88939c", lw=1)
axes[0].set_ylim(0, 65)
axes[1].set_ylim(-48, 3)
for axis in axes:
    axis.set_xlabel("Nominal buffer radius (m)")
    axis.set_xticks([100, 250, 500])
    axis.yaxis.set_major_formatter(PercentFormatter(xmax=100))
    axis.grid(axis="y", alpha=.22)
    axis.legend(loc="best", frameon=False)
    axis.spines["top"].set_visible(False)
    axis.spines["right"].set_visible(False)
fig.suptitle("Controlled three-point experiment · fictional facilities", fontsize=14, fontweight="bold")
fig.savefig(root / "studies/coverage_sensitivity.png", dpi=160, facecolor="white")
