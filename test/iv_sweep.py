#!/usr/bin/env python3
"""IV sweep of the NVC2 -5 V rail using an Analog Discovery 3 as an electronic load.

The IRF740 (source on the -5 V rail = AD3 GND) is driven from W1 (= Vgs, max 4 V).
For each target current the gate is raised in a closed loop until the measured
current reaches the target, then the rail voltage, current and ripple are logged.

Example:
    python3 iv_sweep.py --source "isolated 5V bench supply"
    python3 iv_sweep.py --source "USB-C charger" --max-current 0.05   # short trial
"""

import argparse
import csv
import datetime as dt
import re
import time
from pathlib import Path

import numpy as np

import bench
from ad3 import AD3, GATE_ABS_MAX_V, GATE_MAX_V
from plot_iv import plot_files

HERE = Path(__file__).resolve().parent
GATE_START_V = 1.5  # IRF740 Vth is 2..4 V, so no current flows below this
MIN_RAIL_V = 3.0  # |V_rail| below this = collapse -> abort


class SafetyAbort(RuntimeError):
    pass


def safe_measure(ad3, args, ch2_off, repeats=1, check_rail=True):
    ms = [bench.measure(ad3, ch2_off, args.current_sign) for _ in range(repeats)]
    m = {k: float(np.mean([x[k] for x in ms])) for k in ms[0]}
    if abs(m["I"]) > 1.1 * args.max_current:
        raise SafetyAbort(f"Over-current: {m['I']*1e3:.1f} mA")
    if m["I"] < -0.005:
        raise SafetyAbort(
            f"Current reads negative ({m['I']*1e3:.1f} mA) while loading. "
            "Rerun with --current-sign -1 (or check CH2 polarity)."
        )
    if check_rail and abs(m["V_rail"]) < MIN_RAIL_V:
        raise SafetyAbort(f"Rail collapsed: {m['V_rail']:.3f} V at {m['I']*1e3:.1f} mA")
    return m


def seek(ad3, args, ch2_off, target, check_rail=True):
    """Raise/lower the gate until I is within tolerance of target.

    Returns None on success, otherwise a string describing why it failed.
    """
    tol = max(0.001, 0.02 * target)
    for _ in range(600):
        m = safe_measure(ad3, args, ch2_off, check_rail=check_rail)
        err = target - m["I"]
        if abs(err) <= tol:
            return None
        if err > 0:
            step = 0.020 if m["I"] < 0.001 else min(0.010, max(0.0005, 0.1 * err))
            nv = ad3.gate_v + step
            if nv > ad3.gate_max:
                return f"dropout: could not reach {target*1e3:.0f} mA with W1 <= {ad3.gate_max} V"
        else:
            nv = max(0.0, ad3.gate_v - min(0.005, max(0.0005, 0.1 * -err)))
        ad3.set_gate(nv)
        time.sleep(0.01)
    _, hf = bench.hf_rms(ad3)
    return (f"could not settle at {target*1e3:.0f} mA (current jumps/latches; last "
            f"{m['I']*1e3:.1f} mA, CH2 HF rms {hf*1e3:.1f} mV) - electronic load unstable")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--source", required=True, help='DUT input, e.g. "USB-C charger" or "J2 5.0V"')
    ap.add_argument("--rev", default="2.2")
    ap.add_argument("--unit", default="", help='board ID, e.g. "U2" (goes into the file name, CSV header and legend)')
    ap.add_argument("--max-current", type=float, default=0.300, help="A (default 0.300)")
    ap.add_argument("--step", type=float, default=0.010, help="A (default 0.010)")
    ap.add_argument("--dwell", type=float, default=0.3, help="settle time per point, s")
    ap.add_argument("--repeats", type=int, default=5, help="acquisitions averaged per point")
    ap.add_argument("--cool", type=float, default=0.0, help="gate-off pause between points, s")
    ap.add_argument("--osc-factor", type=float, default=3.0,
                    help="flag oscillation if CH2 HF rms > factor x gate-off value + 1 mV")
    ap.add_argument("--allow-osc", action="store_true", help="log oscillating points instead of aborting")
    ap.add_argument("--current-sign", type=float, default=1.0, choices=[1.0, -1.0])
    ap.add_argument("--gate-max", type=float, default=GATE_MAX_V,
                    help=f"W1 (gate) limit, V (default {GATE_MAX_V}, absolute max {GATE_ABS_MAX_V})")
    ap.add_argument("--yes", action="store_true", help="skip the interactive checklist prompt")
    args = ap.parse_args()

    if not 0 < args.gate_max <= GATE_ABS_MAX_V:
        ap.error(f"--gate-max must be in (0, {GATE_ABS_MAX_V}] V")
    bench.confirm_checklist(args.yes)

    stamp = dt.datetime.now()
    label = re.sub(r"[^A-Za-z0-9]+", "-", args.source).strip("-") or "dut"
    if args.unit:
        label = re.sub(r"[^A-Za-z0-9]+", "-", args.unit).strip("-") + "_" + label
    out_dir = HERE / "data"
    out_dir.mkdir(exist_ok=True)
    csv_path = out_dir / f"{stamp:%Y%m%d-%H%M%S}_{label}_iv.csv"

    rows, note = [], "complete"
    with AD3() as ad3:
        ad3.gate_max = args.gate_max
        ad3.supply_on(bench.SUPPLY_V)
        time.sleep(0.5)
        bench.setup_scope(ad3)
        ch2_off, v0, rip0 = bench.zero_current(ad3)
        print(f"Zero-current: rail {v0:+.4f} V, CH2 offset {ch2_off*1e3:+.2f} mV")
        _, hf0 = bench.hf_rms(ad3)
        osc_limit = args.osc_factor * hf0 + 0.001
        print(f"Oscillation check: CH2 HF rms {hf0*1e3:.2f} mV at 0 A, limit {osc_limit*1e3:.2f} mV")
        if not (MIN_RAIL_V <= abs(v0) <= 6.0) or v0 > 0:
            raise SystemExit("Rail voltage implausible with gate off; run check_setup.py.")

        targets = np.round(np.arange(0.0, args.max_current + 1e-9, args.step), 6)
        print(f"{'target':>8} {'I (mA)':>8} {'V (V)':>9} {'ripple':>9} {'W1 (V)':>7} {'HF rms':>9}")
        try:
            for t in targets:
                if t == 0:
                    ad3.gate_off()
                elif ad3.gate_v < GATE_START_V:
                    ad3.set_gate(GATE_START_V)
                fail = seek(ad3, args, ch2_off, t) if t > 0 else None
                if fail:
                    note = fail
                    print(note)
                    break
                time.sleep(args.dwell)
                m = safe_measure(ad3, args, ch2_off, args.repeats)
                _, hf = bench.hf_rms(ad3)
                osc = hf > osc_limit
                rows.append([t * 1e3, m["I"] * 1e3, m["V_rail"], m["ripple_pp"] * 1e3,
                             m["ripple_rms"] * 1e3, ad3.gate_v, hf * 1e3, int(osc)])
                print(f"{t*1e3:8.0f} {m['I']*1e3:8.2f} {m['V_rail']:+9.4f} "
                      f"{m['ripple_pp']*1e3:6.1f} mV {ad3.gate_v:7.3f} {hf*1e3:6.2f} mV"
                      + ("  <-- LOAD OSCILLATING" if osc else ""))
                if osc and not args.allow_osc:
                    raise SafetyAbort("electronic load oscillating (HF on CH2); readings invalid. "
                                      "Add gate resistor / damping, or use --allow-osc")
                if args.cool > 0:
                    g = ad3.gate_v
                    ad3.gate_off()
                    time.sleep(args.cool)
                    ad3.set_gate(max(0.0, g - 0.05))
        except SafetyAbort as e:
            ad3.gate_off()
            note = f"aborted: {e}"
            print("SAFETY ABORT:", e)
        except KeyboardInterrupt:
            ad3.gate_off()
            note = "aborted: Ctrl-C"
            print("Interrupted.")
        finally:
            ad3.gate_off()

    with open(csv_path, "w", newline="") as f:
        f.write(f"# NVC2 Rev {args.rev} -5V rail IV sweep\n")
        f.write(f"# date: {stamp:%Y-%m-%d %H:%M:%S}\n")
        if args.unit:
            f.write(f"# unit: {args.unit}\n")
        f.write(f"# source: {args.source}\n")
        f.write(f"# no-load rail: {v0:+.4f} V, CH2 offset {ch2_off*1e3:+.2f} mV, "
                f"TIA {bench.TIA_GAIN_OHM} ohm, W1 max {args.gate_max} V, fs {bench.FS/1e6:g} MHz x {bench.N}\n")
        f.write(f"# result: {note}\n")
        w = csv.writer(f)
        w.writerow(["target_mA", "I_mA", "V_rail_V", "ripple_pp_mV", "ripple_rms_mV", "W1_V", "hf_rms_mV", "osc"])
        for r in rows:
            w.writerow([f"{r[0]:.0f}", f"{r[1]:.3f}", f"{r[2]:.5f}", f"{r[3]:.2f}", f"{r[4]:.3f}", f"{r[5]:.4f}",
                        f"{r[6]:.2f}", r[7]])
    print(f"Saved {csv_path}")
    if rows:
        png = plot_files([csv_path], csv_path.with_suffix(".png"))
        print(f"Plot  {png}")


if __name__ == "__main__":
    main()
