#!/usr/bin/env python3
"""Up/down IV sweep followed by a constant-current hold on the -5 V rail.

Used to separate heating/time drift from true load dependence:
  1. sweep 0 -> max current (up), then immediately max -> 0 (down)
  2. hold at --hold-current for --hold-time seconds, logging the rail voltage
If the up and down curves overlay and the hold does not drift, heating is not
the cause of the light-load slope.

Example:
    python3 updown_hold.py --source "USB-C charger" --gate-max 5.0
"""

import argparse
import csv
import datetime as dt
import re
import time
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402

import bench  # noqa: E402
from ad3 import AD3, GATE_ABS_MAX_V, GATE_MAX_V  # noqa: E402
from iv_sweep import GATE_START_V, MIN_RAIL_V, SafetyAbort, safe_measure, seek  # noqa: E402

HERE = Path(__file__).resolve().parent
COLS = ["phase", "t_s", "target_mA", "I_mA", "V_rail_V", "ripple_pp_mV", "W1_V", "hf_rms_mV", "osc"]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--source", required=True)
    ap.add_argument("--rev", default="2.2")
    ap.add_argument("--max-current", type=float, default=0.300)
    ap.add_argument("--step", type=float, default=0.010)
    ap.add_argument("--dwell", type=float, default=0.3)
    ap.add_argument("--repeats", type=int, default=5)
    ap.add_argument("--hold-current", type=float, default=0.100)
    ap.add_argument("--hold-time", type=float, default=60.0)
    ap.add_argument("--hold-interval", type=float, default=2.0)
    ap.add_argument("--osc-factor", type=float, default=3.0)
    ap.add_argument("--current-sign", type=float, default=1.0, choices=[1.0, -1.0])
    ap.add_argument("--gate-max", type=float, default=GATE_MAX_V)
    ap.add_argument("--yes", action="store_true")
    args = ap.parse_args()
    if not 0 < args.gate_max <= GATE_ABS_MAX_V:
        ap.error(f"--gate-max must be in (0, {GATE_ABS_MAX_V}] V")
    bench.confirm_checklist(args.yes)

    stamp = dt.datetime.now()
    label = re.sub(r"[^A-Za-z0-9]+", "-", args.source).strip("-") or "dut"
    out_dir = HERE / "data"
    out_dir.mkdir(exist_ok=True)
    base = out_dir / f"{stamp:%Y%m%d-%H%M%S}_{label}_updown-hold"

    rows, note = [], "complete"
    t0 = time.time()
    with AD3() as ad3:
        ad3.gate_max = args.gate_max
        ad3.supply_on(bench.SUPPLY_V)
        time.sleep(0.5)
        bench.setup_scope(ad3)
        ch2_off, v0, _ = bench.zero_current(ad3)
        _, hf0 = bench.hf_rms(ad3)
        osc_limit = args.osc_factor * hf0 + 0.001
        print(f"Zero-current: rail {v0:+.4f} V, CH2 offset {ch2_off*1e3:+.2f} mV, HF limit {osc_limit*1e3:.2f} mV")
        if not (MIN_RAIL_V <= abs(v0) <= 6.0) or v0 > 0:
            raise SystemExit("Rail voltage implausible with gate off; run check_setup.py.")

        def point(phase, target, check_hf=True):
            if target == 0:
                ad3.gate_off()
            else:
                if ad3.gate_v < GATE_START_V:
                    ad3.set_gate(GATE_START_V)
                fail = seek(ad3, args, ch2_off, target)
                if fail:
                    raise SafetyAbort(fail)
            time.sleep(args.dwell)
            m = safe_measure(ad3, args, ch2_off, args.repeats)
            hf = bench.hf_rms(ad3)[1] if check_hf else float("nan")
            osc = bool(hf > osc_limit)
            rows.append([phase, time.time() - t0, target * 1e3, m["I"] * 1e3, m["V_rail"],
                         m["ripple_pp"] * 1e3, ad3.gate_v, hf * 1e3, int(osc)])
            print(f"{phase:>4} t={time.time()-t0:6.1f}s {m['I']*1e3:7.2f} mA {m['V_rail']:+.4f} V "
                  f"ripple {m['ripple_pp']*1e3:5.1f} mV W1 {ad3.gate_v:.3f}" + ("  <-- OSC" if osc else ""))
            if osc:
                raise SafetyAbort("electronic load oscillating")

        up = np.round(np.arange(0.0, args.max_current + 1e-9, args.step), 6)
        try:
            for t in up:
                point("up", t)
            for t in up[::-1][1:]:
                point("down", t)
            print(f"Hold at {args.hold_current*1e3:.0f} mA for {args.hold_time:.0f} s")
            th = time.time()
            first = True
            while time.time() - th < args.hold_time:
                point("hold", args.hold_current, check_hf=first)
                first = False
                time.sleep(max(0.0, args.hold_interval - args.dwell))
            point("hold", args.hold_current, check_hf=True)
        except SafetyAbort as e:
            note = f"aborted: {e}"
            print("ABORT:", e)
        except KeyboardInterrupt:
            note = "aborted: Ctrl-C"
        finally:
            ad3.gate_off()

    with open(f"{base}.csv", "w", newline="") as f:
        f.write(f"# NVC2 Rev {args.rev} -5V rail up/down sweep + hold\n")
        f.write(f"# date: {stamp:%Y-%m-%d %H:%M:%S}\n# source: {args.source}\n")
        f.write(f"# no-load rail: {v0:+.4f} V, CH2 offset {ch2_off*1e3:+.2f} mV, W1 max {args.gate_max} V\n")
        f.write(f"# result: {note}\n")
        w = csv.writer(f)
        w.writerow(COLS)
        for r in rows:
            w.writerow([r[0], f"{r[1]:.2f}", f"{r[2]:.0f}", f"{r[3]:.3f}", f"{r[4]:.5f}",
                        f"{r[5]:.2f}", f"{r[6]:.4f}", f"{r[7]:.2f}", r[8]])
    print(f"Saved {base}.csv")
    if rows:
        plot(rows, f"{base}.png", args.source)
        print(f"Plot  {base}.png")


def plot(rows, out, source):
    fig, (a1, a2) = plt.subplots(1, 2, figsize=(12, 5))
    for phase, style in (("up", "o-"), ("down", "s--")):
        r = [x for x in rows if x[0] == phase]
        if r:
            a1.plot([x[3] for x in r], [x[4] for x in r], style, ms=4, lw=1, label=f"sweep {phase}")
    a1.set_xlabel("Load current (mA)")
    a1.set_ylabel("Rail voltage (V)")
    a1.set_title(f"Up/down sweep ({source})")
    a1.grid(True, alpha=0.4)
    a1.legend()
    h = [x for x in rows if x[0] == "hold"]
    if h:
        th = h[0][1]
        a2.plot([x[1] - th for x in h], [x[4] for x in h], "o-", ms=3, lw=1)
        a2.set_title(f"Hold at {h[0][2]:.0f} mA")
        a2b = a2.twinx()
        a2b.plot([x[1] - th for x in h], [x[3] for x in h], "-", color="grey", lw=0.8, alpha=0.6)
        a2b.set_ylabel("Current (mA)", color="grey")
    a2.ticklabel_format(axis="y", useOffset=False)
    a2.set_xlabel("Time (s)")
    a2.set_ylabel("Rail voltage (V)")
    a2.grid(True, alpha=0.4)
    fig.tight_layout()
    fig.savefig(out, dpi=150)
    plt.close(fig)


if __name__ == "__main__":
    main()
