#!/usr/bin/env python3
"""Plot one or more IV sweep CSVs (from iv_sweep.py).

    python3 plot_iv.py data/run1.csv [data/run2.csv ...] [-o out.png]
"""

import argparse
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402


def load(path):
    meta, lines = {}, []
    for line in Path(path).read_text().splitlines():
        if line.startswith("#"):
            k, _, v = line[1:].partition(":")
            meta[k.strip()] = v.strip()
        elif line.strip():
            lines.append(line)
    data = np.genfromtxt(lines, delimiter=",", names=True)
    return meta, np.atleast_1d(data)


def plot_files(paths, out):
    fig, (ax, ax2) = plt.subplots(2, 1, figsize=(8, 7), sharex=True,
                                  gridspec_kw={"height_ratios": [3, 1.3]})
    xmax = 300
    for p in paths:
        meta, d = load(p)
        lbl = meta.get("source", Path(p).stem)
        if meta.get("unit"):
            lbl = f"{meta['unit']}, {lbl}"
        ax.plot(d["I_mA"], d["V_rail_V"], "o-", ms=4, lw=1, label=lbl)
        ax2.plot(d["I_mA"], d["ripple_pp_mV"], "o-", ms=3, lw=1, label=lbl)
        if "osc" in d.dtype.names and np.any(d["osc"] > 0):
            bad = d["osc"] > 0
            ax.plot(d["I_mA"][bad], d["V_rail_V"][bad], "x", color="red", ms=9,
                    label=f"{lbl}: load oscillating (invalid)")
        xmax = max(xmax, float(np.nanmax(d["I_mA"])) + 10)
    ax.set_title("NVC2 -5 V rail: voltage vs load current")
    ax.set_ylabel("Rail voltage (V)")
    ax.grid(True, alpha=0.4)
    ax.legend()
    ax2.set_ylabel("Ripple p-p (mV)\n(1 MS/s averaged, ~0.5 MHz BW)")
    ax2.set_xlabel("Load current (mA)")
    ax2.set_xlim(0, xmax)
    ax2.set_ylim(bottom=0)
    ax2.grid(True, alpha=0.4)
    fig.tight_layout()
    fig.savefig(out, dpi=150)
    plt.close(fig)
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("csv", nargs="+")
    ap.add_argument("-o", "--out")
    args = ap.parse_args()
    out = args.out or str(Path(args.csv[0]).with_suffix(".png"))
    print(plot_files(args.csv, out))


if __name__ == "__main__":
    main()
