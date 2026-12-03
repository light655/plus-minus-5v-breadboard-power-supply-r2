#!/usr/bin/env python3
"""-5 V rail ripple at defined bandwidths, for the datasheet.

For each load point the electronic load is set (closed loop, as in iv_sweep.py)
and CH1 (differential, at the DUT output on the breadboard) is captured twice:

  LF: one long capture at 1 MS/s with the AD3's averaging filter (~0.5 MHz
      bandwidth, record = AD3 buffer, 16 ms on a 16k buffer): shows the burst-mode ripple at light load.
  HF: many captures at 100 MS/s, low-pass filtered in software to --bw
      (default 20 MHz, 2nd-order Butterworth, like a scope's bandwidth limit).
      A single capture is short (164 us on a 16k buffer), so the captures are taken at random
      points in the switching/burst cycle and combined: the reported p-p is
      max(all) - min(all) over every capture, plus the median and 95th
      percentile of the per-capture p-p.

Noise-floor check: put BOTH CH1 probes on the same point (DUT GND on the
breadboard), keep everything else connected, and run with --probe-shorted.
Whatever CH1 then shows is pickup and noise, not ripple.

Examples:
    python3 ripple.py --source "USB-C charger" --gate-max 5.0
    python3 ripple.py --source "USB-C charger" --gate-max 5.0 --probe-shorted --loads 0,250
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
from scipy import signal  # noqa: E402

import bench  # noqa: E402
from ad3 import AD3, GATE_ABS_MAX_V, GATE_MAX_V  # noqa: E402
from iv_sweep import GATE_START_V, MIN_RAIL_V, SafetyAbort, safe_measure, seek  # noqa: E402

HERE = Path(__file__).resolve().parent
LF_FS = 1e6
HF_FS = 100e6
SETTLE_SAMPLES = 200  # dropped from the start of each filtered HF capture (filter start-up)

COLS = ["target_mA", "I_mA", "V_rail_V", "lf_pp_mV", "lf_rms_mV", "hf_pp_total_mV",
        "hf_pp_median_mV", "hf_pp_p95_mV", "hf_rms_mV", "hf_captures", "hf_capture_us", "lf_record_ms"]


def scope(ad3, fs, n, shorted):
    """CH1 window: centred on -5 V normally, on 0 V when both probes are on one point."""
    off = 0.0 if shorted else -5.0
    return ad3.setup_scope(fs, n, ch1_range=5.0, ch1_offset=off, ch2_range=5.0)


def lowpass(x, fs, bw):
    sos = signal.butter(2, bw, fs=fs, output="sos")
    return signal.sosfilt(sos, x - x[0])[SETTLE_SAMPLES:] + x[0]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--source", required=True)
    ap.add_argument("--rev", default="2.2")
    ap.add_argument("--loads", default="0,50,100,250", help="load currents in mA, comma separated")
    ap.add_argument("--captures", type=int, default=50, help="HF captures per load point")
    ap.add_argument("--bw", type=float, default=20e6, help="HF bandwidth limit, Hz (default 20 MHz)")
    ap.add_argument("--dwell", type=float, default=0.5, help="settle time after setting the load, s")
    ap.add_argument("--probe-shorted", action="store_true",
                    help="noise-floor check: both CH1 probes on the same point")
    ap.add_argument("--current-sign", type=float, default=1.0, choices=[1.0, -1.0])
    ap.add_argument("--gate-max", type=float, default=GATE_MAX_V)
    ap.add_argument("--yes", action="store_true")
    args = ap.parse_args()
    if not 0 < args.gate_max <= GATE_ABS_MAX_V:
        ap.error(f"--gate-max must be in (0, {GATE_ABS_MAX_V}] V")
    loads = sorted(float(x) / 1e3 for x in args.loads.split(","))
    ctl = SimpleNamespace(max_current=max(max(loads), 0.01), current_sign=args.current_sign)
    check_rail = not args.probe_shorted

    bench.confirm_checklist(args.yes)
    if args.probe_shorted:
        print("PROBE-SHORTED MODE: both CH1 probes must be on the same point (DUT GND).\n"
              "Rail-collapse protection is off in this mode; over-current protection stays on.\n")

    stamp = dt.datetime.now()
    label = re.sub(r"[^A-Za-z0-9]+", "-", args.source).strip("-") or "dut"
    tag = "ripple-noisefloor" if args.probe_shorted else "ripple"
    out_dir = HERE / "data"
    out_dir.mkdir(exist_ok=True)
    base = out_dir / f"{stamp:%Y%m%d-%H%M%S}_{label}_{tag}"

    rows, traces, note = [], [], "complete"
    with AD3() as ad3:
        ad3.gate_max = args.gate_max
        ad3.supply_on(bench.SUPPLY_V)
        time.sleep(0.5)
        nmax = ad3.buffer_max()
        scope(ad3, bench.FS, bench.N, args.probe_shorted)
        ch2_off, v0, _ = bench.zero_current(ad3)
        _, hf0 = bench.hf_rms(ad3)  # note: restores bench.setup_scope (CH1 centred on -5 V)
        osc_limit = 3.0 * hf0 + 0.001
        print(f"Buffer max {nmax} samples: HF capture {nmax/HF_FS*1e6:.0f} us, LF record {nmax/LF_FS*1e3:.1f} ms")
        print(f"Zero-current CH2 offset {ch2_off*1e3:+.2f} mV; rail {v0:+.4f} V"
              + (" (meaningless: probes shorted)" if args.probe_shorted else ""))
        if check_rail and (not (MIN_RAIL_V <= abs(v0) <= 6.0) or v0 > 0):
            raise SystemExit("Rail voltage implausible with gate off; run check_setup.py "
                             "(or use --probe-shorted for the noise-floor check).")

        try:
            for t in loads:
                scope(ad3, bench.FS, bench.N, args.probe_shorted)
                if t == 0:
                    ad3.gate_off()
                else:
                    if ad3.gate_v < GATE_START_V:
                        ad3.set_gate(GATE_START_V)
                    fail = seek(ad3, ctl, ch2_off, t, check_rail=check_rail)
                    if fail:
                        raise SafetyAbort(fail)
                time.sleep(args.dwell)
                _, hf = bench.hf_rms(ad3)
                if hf > osc_limit:
                    raise SafetyAbort(f"electronic load oscillating at {t*1e3:.0f} mA (CH2 HF {hf*1e3:.1f} mV)")
                scope(ad3, bench.FS, bench.N, args.probe_shorted)
                m = safe_measure(ad3, ctl, ch2_off, 5, check_rail=check_rail)

                # LF: one long averaged capture
                scope(ad3, LF_FS, nmax, args.probe_shorted)
                lf, _ = ad3.acquire()
                lf_ac = lf - lf.mean()

                # HF: many short captures, software bandwidth limit
                scope(ad3, HF_FS, nmax, args.probe_shorted)
                pps, hi, lo, sq, cnt, worst = [], -np.inf, np.inf, 0.0, 0, None
                for _ in range(args.captures):
                    c1, _ = ad3.acquire()
                    y = lowpass(c1, HF_FS, args.bw)
                    pp = float(np.ptp(y))
                    pps.append(pp)
                    hi, lo = max(hi, y.max()), min(lo, y.min())
                    sq += float(np.sum((y - lf.mean()) ** 2))
                    cnt += y.size
                    if worst is None or pp > np.ptp(worst):
                        worst = y.copy()
                    time.sleep(0.003 * np.random.rand())  # decorrelate from the burst cycle
                scope(ad3, bench.FS, bench.N, args.probe_shorted)
                m2 = safe_measure(ad3, ctl, ch2_off, 3, check_rail=check_rail)

                i_ma = 0.5 * (m["I"] + m2["I"]) * 1e3
                row = [t * 1e3, i_ma, m["V_rail"], np.ptp(lf) * 1e3, lf_ac.std() * 1e3,
                       (hi - lo) * 1e3, np.median(pps) * 1e3, np.percentile(pps, 95) * 1e3,
                       np.sqrt(sq / cnt) * 1e3, len(pps), (nmax - SETTLE_SAMPLES) / HF_FS * 1e6,
                       nmax / LF_FS * 1e3]
                rows.append(row)
                traces.append((t * 1e3, i_ma, lf_ac, worst - worst.mean()))
                print(f"{t*1e3:5.0f} mA (I {i_ma:6.1f}): LF p-p {row[3]:6.1f} mV rms {row[4]:5.1f} | "
                      f"{args.bw/1e6:g} MHz p-p total {row[5]:6.1f} mV, median {row[6]:6.1f}, "
                      f"p95 {row[7]:6.1f}, rms {row[8]:5.1f} mV")
        except SafetyAbort as e:
            note = f"aborted: {e}"
            print("ABORT:", e)
        except KeyboardInterrupt:
            note = "aborted: Ctrl-C"
        finally:
            ad3.gate_off()

    with open(f"{base}.csv", "w", newline="") as f:
        f.write(f"# NVC2 Rev {args.rev} -5V rail ripple{' NOISE FLOOR (CH1 probes shorted)' if args.probe_shorted else ''}\n")
        f.write(f"# date: {stamp:%Y-%m-%d %H:%M:%S}\n# source: {args.source}\n")
        f.write(f"# LF: {LF_FS/1e6:g} MS/s, AD3 averaging filter (~0.5 MHz BW), single {nmax/LF_FS*1e3:.1f} ms record\n")
        f.write(f"# HF: {HF_FS/1e6:g} MS/s, {args.bw/1e6:g} MHz 2nd-order Butterworth (software), "
                f"{args.captures} captures; pp_total = max(all) - min(all)\n")
        f.write("# CH1 differential at the DUT output on the breadboard\n")
        f.write(f"# result: {note}\n")
        w = csv.writer(f)
        w.writerow(COLS)
        for r in rows:
            w.writerow([f"{r[0]:.0f}", f"{r[1]:.2f}", f"{r[2]:.4f}"] + [f"{v:.2f}" for v in r[3:9]]
                       + [r[9], f"{r[10]:.1f}", f"{r[11]:.1f}"])
    print(f"Saved {base}.csv")
    if traces:
        np.savez(f"{base}_traces.npz", **{f"lf_{int(t)}mA": lf for t, _, lf, _ in traces},
                 **{f"hf_{int(t)}mA": hf for t, _, _, hf in traces})
        plot(traces, f"{base}.png", args)
        print(f"Plot  {base}.png")


def plot(traces, out, args):
    n = len(traces)
    fig, axes = plt.subplots(n, 2, figsize=(12, 2.6 * n), squeeze=False)
    title = "NOISE FLOOR (CH1 probes shorted)" if args.probe_shorted else "-5 V rail ripple"
    for k, (t, i_ma, lf, hf) in enumerate(traces):
        a, b = axes[k]
        a.plot(np.arange(lf.size) / LF_FS * 1e3, lf * 1e3, lw=0.6)
        a.set_ylabel(f"{round(i_ma) or 0} mA\nmV")
        a.grid(True, alpha=0.4)
        b.plot(np.arange(hf.size) / HF_FS * 1e6, hf * 1e3, lw=0.6, color="C1")
        b.grid(True, alpha=0.4)
        lim = max(np.abs(lf).max(), np.abs(hf).max()) * 1e3 * 1.1
        a.set_ylim(-lim, lim)
        b.set_ylim(-lim, lim)
        if k == 0:
            a.set_title("LF: ~0.5 MHz BW (1 MS/s averaged)")
            b.set_title(f"Worst HF capture: {args.bw/1e6:g} MHz BW")
    axes[-1][0].set_xlabel("Time (ms)")
    axes[-1][1].set_xlabel("Time (µs)")
    fig.suptitle(f"{title} ({args.source})", fontsize=11)
    fig.tight_layout()
    fig.savefig(out, dpi=150)
    plt.close(fig)


if __name__ == "__main__":
    main()
