#!/usr/bin/env python3
"""-5 V rail ripple measured with a Rigol DHO800 scope, load set by the Analog Discovery 3.

The AD3 runs the electronic load and measures current (CH2) and rail voltage (CH1,
differential) exactly as in iv_sweep.py. The DHO measures the ripple at the DUT
output: 10x probe, ground spring on -5 V, tip on DUT GND, AC coupling, 20 MHz
hardware bandwidth limit. At each load the scope's Vpp and Vrms are polled
--polls times; median and max Vpp and mean Vrms are logged, plus a screenshot.

Noise floor: touch the probe tip to its own ground spring point at the DUT
output and run with --noise-floor (results are labelled as such).

Run in the 'pyvisa' conda environment (pyvisa + pyvisa-py, numpy, matplotlib):
    ~/miniconda3/envs/pyvisa/bin/python dho_ripple.py --source "USB-C charger" --gate-max 5.0
    ~/miniconda3/envs/pyvisa/bin/python dho_ripple.py --source "USB-C charger" --gate-max 5.0 --noise-floor --loads 0,250

Grounding: the DHO's ground is earth and, through USB, the laptop and AD3 ground,
which sit on the DUT -5 V rail. Every DHO probe ground must go on -5 V only.
"""

import argparse
import csv
import datetime as dt
import re
import time
from pathlib import Path
from types import SimpleNamespace

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402

import bench  # noqa: E402
from ad3 import AD3, GATE_ABS_MAX_V, GATE_MAX_V  # noqa: E402
from dho import DHO  # noqa: E402
from iv_sweep import GATE_START_V, MIN_RAIL_V, SafetyAbort, safe_measure, seek  # noqa: E402

HERE = Path(__file__).resolve().parent
RAMP_STEP = 0.010  # A, load ramp increment between measurement points
COLS = ["target_mA", "I_mA", "V_rail_V", "vpp_median_mV", "vpp_p95_mV", "vpp_max_mV",
        "vrms_mean_mV", "polls", "scope_V_per_div"]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--source", required=True)
    ap.add_argument("--rev", default="2.2")
    ap.add_argument("--unit", default="", help='board ID, e.g. "U2" (file name, CSV header, plot title)')
    ap.add_argument("--loads", default="0,50,100,250", help="load currents in mA, comma separated")
    ap.add_argument("--polls", type=int, default=50, help="scope measurement polls per load")
    ap.add_argument("--channel", type=int, default=1, help="DHO channel with the probe")
    ap.add_argument("--probe", type=int, default=10, help="probe attenuation (must match the probe switch)")
    ap.add_argument("--timebase", type=float, default=1e-3, help="s/div (1 ms/div shows ~10 bursts)")
    ap.add_argument("--mdepth", default="10M", help="scope memory depth (10M -> 625 MS/s at 1 ms/div)")
    ap.add_argument("--dwell", type=float, default=1.0, help="settle time after setting the load, s")
    ap.add_argument("--noise-floor", action="store_true", help="probe tip on its own ground point")
    ap.add_argument("--current-sign", type=float, default=1.0, choices=[1.0, -1.0])
    ap.add_argument("--gate-max", type=float, default=GATE_MAX_V)
    ap.add_argument("--yes", action="store_true")
    args = ap.parse_args()
    if not 0 < args.gate_max <= GATE_ABS_MAX_V:
        ap.error(f"--gate-max must be in (0, {GATE_ABS_MAX_V}] V")
    loads = sorted(float(x) / 1e3 for x in args.loads.split(","))
    # trip at 1.1 x (max load + 50 mA): the gate loop overshoots by tens of mA near 250 mA,
    # so a trip right at 1.1 x 250 mA aborts on overshoot. 330 mA = the iv_sweep.py limit.
    ctl = SimpleNamespace(max_current=max(loads) + 0.05, current_sign=args.current_sign)

    bench.confirm_checklist(args.yes)
    print("DHO probe ground must be on -5 V only (scope ground = earth = laptop/AD3 ground = -5 V rail).")
    if args.noise_floor:
        print("NOISE-FLOOR MODE: probe tip must touch its own ground point at the DUT output.\n")

    stamp = dt.datetime.now()
    label = re.sub(r"[^A-Za-z0-9]+", "-", args.source).strip("-") or "dut"
    if args.unit:
        label = re.sub(r"[^A-Za-z0-9]+", "-", args.unit).strip("-") + "_" + label
    tag = "dho-ripple-noisefloor" if args.noise_floor else "dho-ripple"
    out_dir = HERE / "data"
    out_dir.mkdir(exist_ok=True)
    base = out_dir / f"{stamp:%Y%m%d-%H%M%S}_{label}_{tag}"

    dho = DHO()
    print(f"Scope: {dho.idn.split(',')[1]} fw {dho.idn.split(',')[-1]}")
    cfg = dho.setup_ripple(ch=args.channel, probe=args.probe, timebase=args.timebase, mdepth=args.mdepth)
    print(f"Scope setup: {cfg}")

    rows, note = [], "complete"
    try:
        with AD3() as ad3:
            ad3.gate_max = args.gate_max
            ad3.supply_on(bench.SUPPLY_V)
            time.sleep(0.5)
            bench.setup_scope(ad3)
            ch2_off, v0, _ = bench.zero_current(ad3)
            _, hf0 = bench.hf_rms(ad3)
            osc_limit = 3.0 * hf0 + 0.001
            print(f"AD3: rail {v0:+.4f} V, CH2 offset {ch2_off*1e3:+.2f} mV")
            if not (MIN_RAIL_V <= abs(v0) <= 6.0) or v0 > 0:
                raise SystemExit("Rail voltage implausible with gate off; run check_setup.py.")
            try:
                for t in loads:
                    if t == 0:
                        ad3.gate_off()
                    else:
                        if ad3.gate_v < GATE_START_V:
                            ad3.set_gate(GATE_START_V)
                        # ramp in RAMP_STEP increments as iv_sweep.py does: one big seek
                        # overshoots (100 -> 250 mA tripped the over-current limit at 312 mA)
                        i_now = safe_measure(ad3, ctl, ch2_off)["I"]
                        # intermediate steps only limit the jump (over-current is still checked
                        # on every reading inside seek); only the final target must settle
                        for tt in np.arange(i_now + RAMP_STEP, t, RAMP_STEP):
                            seek(ad3, ctl, ch2_off, tt)
                        fail = seek(ad3, ctl, ch2_off, t)
                        if fail:
                            raise SafetyAbort(fail)
                    time.sleep(args.dwell)
                    _, hf = bench.hf_rms(ad3)
                    if hf > osc_limit:
                        raise SafetyAbort(f"electronic load oscillating at {t*1e3:.0f} mA")
                    m1 = safe_measure(ad3, ctl, ch2_off, 3)

                    sc = dho.autoscale_vertical(args.channel)
                    vpp, vrms = dho.collect(args.polls, args.channel)
                    shot = f"{base}_{int(round(t*1e3))}mA.png"
                    dho.screenshot(shot)
                    if t > 0:  # the current drifts slowly with MOSFET temperature: re-trim
                        seek(ad3, ctl, ch2_off, t)
                    m2 = safe_measure(ad3, ctl, ch2_off, 3)
                    if not vpp:
                        raise SafetyAbort(f"no valid scope readings at {t*1e3:.0f} mA (check probe/scale)")

                    i_ma = 0.5 * (m1["I"] + m2["I"]) * 1e3
                    row = [t * 1e3, i_ma, m1["V_rail"], np.median(vpp) * 1e3, np.percentile(vpp, 95) * 1e3,
                           max(vpp) * 1e3, np.mean(vrms) * 1e3, len(vpp), sc]
                    rows.append(row)
                    print(f"{t*1e3:5.0f} mA (I {i_ma:6.1f}, rail {m1['V_rail']:+.4f} V): "
                          f"Vpp median {row[3]:6.2f} p95 {row[4]:6.2f} max {row[5]:6.2f} mV, "
                          f"Vrms {row[6]:5.2f} mV  [{sc*1e3:g} mV/div]")
            except SafetyAbort as e:
                note = f"aborted: {e}"
                print("ABORT:", e)
            except KeyboardInterrupt:
                note = "aborted: Ctrl-C"
            finally:
                ad3.gate_off()
    finally:
        dho.close()

    with open(f"{base}.csv", "w", newline="") as f:
        f.write(f"# NVC2 Rev {args.rev} -5V rail ripple, Rigol DHO"
                + (" NOISE FLOOR (probe tip on its own ground)" if args.noise_floor else "") + "\n")
        if args.unit:
            f.write(f"# unit: {args.unit}\n")
        f.write(f"# date: {stamp:%Y-%m-%d %H:%M:%S}\n# source: {args.source}\n")
        f.write(f"# scope: {cfg}\n")
        f.write(f"# {args.probe}x probe with ground spring at the DUT output (spring on -5 V, tip on DUT GND); "
                f"AC coupling, 20 MHz hardware BW limit; {args.polls} polls of Vpp/Vrms per load\n")
        f.write(f"# result: {note}\n")
        w = csv.writer(f)
        w.writerow(COLS)
        for r in rows:
            w.writerow([f"{r[0]:.0f}", f"{r[1]:.2f}", f"{r[2]:.4f}"] + [f"{v:.2f}" for v in r[3:7]]
                       + [r[7], f"{r[8]:g}"])
    print(f"Saved {base}.csv (+ one screenshot per load)")
    if rows:
        plot(rows, f"{base}.png", args)
        print(f"Plot  {base}.png")


def plot(rows, out, args):
    i = [r[1] for r in rows]
    fig, ax = plt.subplots(figsize=(7, 4))
    ax.plot(i, [r[3] for r in rows], "o-", label="Vpp median")
    ax.plot(i, [r[5] for r in rows], "^--", label="Vpp max")
    ax.plot(i, [r[6] for r in rows], "s-", label="Vrms mean")
    ax.set_xlabel("Load current (mA)")
    ax.set_ylabel("Ripple (mV)")
    ttl = "Noise floor (probe tip on its ground)" if args.noise_floor else "-5 V rail ripple"
    ax.set_title(f"{ttl}, 20 MHz BW ({(args.unit + ', ') if args.unit else ''}{args.source})", fontsize=10)
    ax.set_ylim(bottom=0)
    ax.grid(True, alpha=0.4)
    ax.legend()
    fig.tight_layout()
    fig.savefig(out, dpi=150)
    plt.close(fig)


if __name__ == "__main__":
    main()
