# -5 V rail IV test (Analog Discovery 3)

Disclaimer: this test software is written with Claude.

Python scripts that use a Digilent Analog Discovery 3 (AD3) as an electronic load to measure the -5 V rail voltage and ripple against load current.

## Requirements

- Digilent WaveForms (provides `libdwf` and `dwfconstants.py`, loaded from `/usr/share/digilent/waveforms/samples/py`; adjust the path in `ad3.py` on Windows/macOS)
- Python 3 with numpy and matplotlib
- Close the WaveForms app before running: only one program can use the AD3 at a time.

## Hardware setup

```
DUT GND ──> current-sense amp (4 Ω transimpedance) ──> IRF740 drain
DUT -5 V ──> IRF740 source ──> AD3 GND
AD3 W1  ──> gate resistor (100–470 Ω, at the gate pin) ──> IRF740 gate
AD3 V+ (5 V) ──> current-sense amp supply
AD3 CH1+ ──> DUT -5 V,  CH1- ──> DUT GND       (rail voltage)
AD3 CH2± ──> current-sense amp differential output (current)
```

> **Warning:** AD3 ground (and therefore the computer's ground) sits on the DUT -5 V rail. Power the DUT from an **isolated** source such as a USB-C charger or power bank, never from the same computer's USB, or the -5 V rail is shorted to GND through the shared ground.

The gate resistor is needed: without it the IRF740 and its wiring oscillated at about 5 MHz and latched. The sweep script checks for this at every point (100 MHz capture of CH2) and aborts if it detects oscillation.

## Usage

```bash
python3 check_setup.py                         # preflight: rail voltage, current offset, oscillation level
python3 iv_sweep.py --source "USB-C charger" --gate-max 5.0
python3 plot_iv.py data/rev2.2/*.csv -o overlay.png
```

`iv_sweep.py` steps the load from 0 to 300 mA in 10 mA steps (`--max-current`, `--step`), adjusting the gate in a closed loop at each point. It stops and turns the gate off on over-current, a negative current reading (wrong CH2 polarity: use `--current-sign -1`), rail collapse (|V| < 3 V), load oscillation, or if the current can't be reached within the gate limit (default 4 V, `--gate-max` up to 5 V). Results are saved as a CSV and PNG in `data/`.

| Script | Purpose |
|---|---|
| `ad3.py` | ctypes wrapper for the WaveForms SDK (supply, W1 gate drive, scope capture, safe shutdown) |
| `bench.py` | Shared settings, pre-run checklist and measurement helpers |
| `check_setup.py` | Preflight check |
| `iv_sweep.py` | IV sweep |
| `plot_iv.py` | Plot or overlay sweep CSVs |

## Data

- [data/rev2.2](data/rev2.2): Rev 2.2, USB-C input (2026-12-02)
- [data/rev2](data/rev2): Rev 2 measurements (`NVC2-testing.ods`), R plot script and plot
