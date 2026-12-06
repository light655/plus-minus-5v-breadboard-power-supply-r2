#!/usr/bin/env python3
"""Datasheet figures from the Rev 2.2 measurement data (4 units).

  fig_iv_4units.png : -5 V output voltage vs load current, U1-U4 overlaid
  fig_ripple.png    : -5 V ripple vs load current (Rigol DHO814, 20 MHz BW),
                      worst case and typical over all units and runs, with the
                      measurement noise floor

    python3 plot_datasheet.py                 # writes to ../docs/images
    python3 plot_datasheet.py -o /tmp/figs
"""

import argparse
import csv
import glob
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402

from plot_iv import load  # noqa: E402

HERE = Path(__file__).resolve().parent
DATA = HERE / "data" / "rev2.2"

# Categorical slots 1-4 (validated palette: light surface). Each unit also gets its own
# marker and a direct label, so identity never relies on colour alone.
COLORS = ["#257de0", "#f47230", "#00b894", "#f2a600"]
MARKERS = ["o", "s", "^", "D"]
INK, INK2, GRID = "#1f1f1f", "#5f5f5f", "#e3e3e3"

IV_FILES = [DATA / "20261202-201740_usb-c_iv.csv"]  # U1; U2-U4 found by glob
RIPPLE_U1 = [DATA / "20261203-161239_USB-C-charger_dho-ripple.csv"]
NOISE_FLOOR = DATA / "20261203-161801_USB-C-charger_dho-ripple-noisefloor.csv"
RATED_MA = 250
SKIP_MA = 60  # pulse-skipping below about this load


def style(ax):
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_color(INK2)
    ax.tick_params(colors=INK2, labelcolor=INK)
    ax.grid(True, color=GRID, lw=0.8)
    ax.set_axisbelow(True)


def read_dho(path):
    lines = [ln for ln in open(path) if not ln.startswith("#")]
    return list(csv.DictReader(lines))


def fig_iv(out):
    files = IV_FILES + sorted(DATA.glob("*_U?_*_iv.csv"))
    fig, ax = plt.subplots(figsize=(6.6, 3.6))
    style(ax)
    ax.axvspan(RATED_MA, 316, color="#f2f2f2", lw=0, zorder=0)
    ax.text(RATED_MA + 4, -5.05, "above rated\ncurrent", color=INK2, fontsize=8, va="bottom")
    ends = []
    for k, f in enumerate(files):
        meta, d = load(f)
        unit = meta.get("unit", f"U{k + 1}")
        i, v = d["I_mA"], d["V_rail_V"]
        ax.plot(i, v, color=COLORS[k], lw=1.6, marker=MARKERS[k], ms=3.5, mew=0, label=unit, zorder=3)
        ends.append((v[-1], unit, k))
    # direct labels at the line ends, nudged apart so they don't collide
    ends.sort()
    ys = [e[0] for e in ends]
    for j in range(1, len(ys)):
        ys[j] = max(ys[j], ys[j - 1] + 0.017)
    for (y0, unit, k), y in zip(ends, ys):
        ax.text(299, y, unit, color=INK, fontsize=8, va="center")
    ax.set_xlim(0, 316)
    ax.set_xlabel("Load current (mA)", color=INK)
    ax.set_ylabel("Output voltage (V)", color=INK)
    ax.legend(loc="lower left", frameon=False, fontsize=8, ncol=4, handlelength=1.6)
    ax.margins(y=0.08)
    fig.tight_layout()
    fig.savefig(out, dpi=300)
    plt.close(fig)


def fig_ripple(out):
    files = RIPPLE_U1 + sorted(DATA.glob("*_U?_USB-C-charger_dho-ripple.csv"))
    runs = [r for r in (read_dho(f) for f in files) if len(r) == 4]  # complete runs only
    loads = sorted({float(row["target_mA"]) for r in runs for row in r})
    worst, typ, allpts = [], [], []
    for t in loads:
        rows = [row for r in runs for row in r if float(row["target_mA"]) == t]
        worst.append(max(float(row["vpp_max_mV"]) for row in rows))
        typ.append(np.median([float(row["vpp_median_mV"]) for row in rows]))
        allpts += [(t, float(row["vpp_max_mV"])) for row in rows]
    floor = max(float(row["vpp_max_mV"]) for row in read_dho(NOISE_FLOOR))

    fig, ax = plt.subplots(figsize=(6.6, 3.4))
    style(ax)
    ax.axvspan(0, SKIP_MA, color="#f2f2f2", lw=0, zorder=0)
    ax.text(2, 124, "pulse-skipping", color=INK2, fontsize=8, va="top")
    x, y = zip(*allpts)
    ax.plot(x, y, ls="none", marker="o", ms=4, mfc="none", mec="#b5b5b5", mew=0.8, zorder=2,
            label=f"each run, max ({len(runs)} runs, 4 units)")
    # Lines only within each operating mode: the pulse-skipping -> continuous changeover
    # between 50 and 100 mA was not measured, so those points are not joined.
    for k, (vals, mk, lbl) in enumerate(((worst, "o", "worst case"), (typ, "s", "typical (median)"))):
        for seg in ([j for j, t in enumerate(loads) if t <= SKIP_MA], [j for j, t in enumerate(loads) if t > SKIP_MA]):
            ax.plot([loads[j] for j in seg], [vals[j] for j in seg], color=COLORS[k], lw=1.6, marker=mk,
                    ms=5, mew=0, zorder=3, label=lbl if seg[0] == 0 else None)
    ax.axhline(floor, color=INK2, lw=1, ls=(0, (4, 3)), zorder=1)
    ax.text(252, floor + 2, f"measurement noise floor ({floor:.0f} mV)", color=INK2, fontsize=8,
            ha="right", va="bottom")
    # direct labels on the two summary lines at 250 mA
    ax.text(256, worst[-1], "worst case", color=INK, fontsize=8, va="center")
    ax.text(256, typ[-1] - 2, "typical", color=INK, fontsize=8, va="center")
    ax.set_xlim(-5, 290)
    ax.set_ylim(0, 128)
    ax.set_xticks(loads)
    ax.set_xlabel("Load current (mA)", color=INK)
    ax.set_ylabel("Ripple ($mV_{pp}$, 20 MHz BW)", color=INK)
    ax.legend(loc="upper right", frameon=False, fontsize=8)
    fig.tight_layout()
    fig.savefig(out, dpi=300)
    plt.close(fig)
    return loads, worst, typ, floor, len(runs)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("-o", "--out-dir", default=str(HERE.parent / "docs" / "images"))
    args = ap.parse_args()
    out = Path(args.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 9})
    fig_iv(out / "fig_iv_4units.png")
    loads, worst, typ, floor, n = fig_ripple(out / "fig_ripple.png")
    print(f"Saved {out / 'fig_iv_4units.png'}")
    print(f"Saved {out / 'fig_ripple.png'}  ({n} runs; worst {dict(zip(loads, worst))}; "
          f"typical {dict(zip(loads, np.round(typ, 1)))}; noise floor {floor:.1f} mV)")


if __name__ == "__main__":
    main()
