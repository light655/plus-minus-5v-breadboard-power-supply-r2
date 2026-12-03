"""Shared bench settings and helpers for the NVC2 -5 V rail IV test."""

import sys
import time

import numpy as np

TIA_GAIN_OHM = 4.0  # current-sense amp: V_out = 4 ohm * I
SUPPLY_V = 5.0  # AD3 V+ powering the current-sense amp
FS = 1e6  # scope sample rate
N = 16384  # samples per acquisition (~16 ms, many converter cycles)

CHECKLIST = """\
Pre-run checklist (NVC2 IV test)
  [ ] DUT powered from an ISOLATED 5 V source (charger / power bank / J2),
      NOT from this computer's USB. AD3 ground sits on the DUT -5 V rail, so a
      shared ground would short the -5 V rail to GND.
  [ ] AD3 GND -> DUT -5 V rail and IRF740 source
  [ ] DUT GND -> current-sense amp input -> IRF740 drain
  [ ] W1 -> IRF740 gate (W1 limited to 4 V by default, --gate-max up to 5 V)
  [ ] CH1+ -> DUT -5 V, CH1- -> DUT GND
  [ ] CH2 +/- -> current-sense amp differential output; amp powered from V+
  [ ] IRF740 has a heatsink or the sweep is kept short (up to ~1.5 W)
"""


def confirm_checklist(assume_yes=False):
    print(CHECKLIST)
    if assume_yes:
        print("(--yes given: checklist confirmed on the command line)\n")
        return
    ans = input("All items checked? [y/N] ").strip().lower()
    if ans not in ("y", "yes"):
        sys.exit("Aborted by user.")


def setup_scope(ad3):
    """Prefer CH1 on the small range centred on -5 V; fall back to the large range."""
    s = ad3.setup_scope(FS, N, ch1_range=5.0, ch1_offset=-5.0, ch2_range=5.0)
    r1, o1 = s["ch1"]
    if r1 > 10 or abs(o1 + 5.0) > 0.2:
        s = ad3.setup_scope(FS, N, ch1_range=50.0, ch1_offset=0.0, ch2_range=5.0)
    return s


def measure(ad3, i_offset_v=0.0, i_sign=1.0):
    """Return dict with rail voltage, current and ripple from one acquisition."""
    ch1, ch2 = ad3.acquire()
    return {
        "V_rail": float(np.mean(ch1)),
        "ripple_pp": float(np.ptp(ch1)),
        "ripple_rms": float(np.std(ch1)),
        "ch2_mean": float(np.mean(ch2)),
        "I": i_sign * (float(np.mean(ch2)) - i_offset_v) / TIA_GAIN_OHM,
    }


HF_FS = 100e6  # sample rate for the oscillation check
HF_CUTOFF = 500e3  # content above this is treated as load-loop oscillation


def hf_rms(ad3, n=8192):
    """RMS (V) of CH1/CH2 content above HF_CUTOFF, sampled at 100 MHz.

    Used to detect the electronic load (IRF740 + sense amp) oscillating, which
    was seen at ~5 MHz and invalidates the DC readings. Restores the normal
    scope setup afterwards.
    """
    ad3.setup_scope(HF_FS, n, ch1_range=5.0, ch1_offset=-5.0, ch2_range=5.0)
    ch1, ch2 = ad3.acquire()
    n = ch1.size
    f = np.fft.rfftfreq(n, 1 / HF_FS)
    out = []
    for c in (ch1, ch2):
        X = np.fft.rfft(c - c.mean())
        X[f < HF_CUTOFF] = 0
        out.append(float(np.std(np.fft.irfft(X, n))))
    setup_scope(ad3)
    return out[0], out[1]


def zero_current(ad3, repeats=5):
    """With the gate off, average CH2 to get the amplifier's zero-current offset."""
    ad3.gate_off()
    time.sleep(0.3)
    vals = [measure(ad3) for _ in range(repeats)]
    return (
        float(np.mean([v["ch2_mean"] for v in vals])),
        float(np.mean([v["V_rail"] for v in vals])),
        float(np.mean([v["ripple_pp"] for v in vals])),
    )
