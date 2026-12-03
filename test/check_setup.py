#!/usr/bin/env python3
"""Preflight check: gate off, amp powered, read rail voltage and current offset."""

import argparse
import time

import bench
from ad3 import AD3


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--yes", action="store_true", help="skip the interactive checklist prompt")
    args = ap.parse_args()

    bench.confirm_checklist(args.yes)
    with AD3() as ad3:
        ad3.supply_on(bench.SUPPLY_V)
        time.sleep(0.5)
        print(f"AD3 V+ readback: {ad3.supply_readback():.3f} V")
        s = bench.setup_scope(ad3)
        print(f"Scope: fs={s['fs']/1e6:.2f} MHz, CH1 range/offset={s['ch1']}, CH2 range/offset={s['ch2']}")

        ch2_off, v_rail, rip = bench.zero_current(ad3)
        print(f"Rail voltage (gate off): {v_rail:+.4f} V")
        print(f"Rail ripple p-p (gate off, ~0.5 MHz BW): {rip*1e3:.1f} mV")
        print(f"CH2 zero-current offset: {ch2_off*1e3:+.2f} mV  (= {ch2_off/bench.TIA_GAIN_OHM*1e3:+.2f} mA)")

        h1, h2 = bench.hf_rms(ad3)
        print(f"HF (>0.5 MHz) rms, gate off: CH1 {h1*1e3:.2f} mV, CH2 {h2*1e3:.2f} mV")

        ok = True
        if not (3.0 <= abs(v_rail) <= 6.0) or v_rail > 0:
            print("WARNING: rail voltage implausible (expected negative, |V| 3..6 V). Check CH1 wiring / DUT power.")
            ok = False
        if abs(ch2_off / bench.TIA_GAIN_OHM) > 0.005:
            print("WARNING: CH2 offset > 5 mA equivalent with gate off. Check amp power / wiring.")
            ok = False
        print("Preflight OK." if ok else "Preflight found problems.")


if __name__ == "__main__":
    main()
