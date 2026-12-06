# -5 V rail IV test (Analog Discovery 3)

Disclaimer: this test software is written with Claude.

Python scripts that use a Digilent Analog Discovery 3 (AD3) as an electronic load to measure the -5 V rail voltage and ripple against load current.

## Requirements

- Digilent WaveForms (provides `libdwf` and `dwfconstants.py`, loaded from `/usr/share/digilent/waveforms/samples/py`; adjust the path in `ad3.py` on Windows/macOS)
- Python 3 with numpy and matplotlib (`ripple.py` also needs scipy)
- For the Rigol DHO800 scripts (`dho.py`, `dho_ripple.py`): pyvisa and pyvisa-py, which talk to the scope over USB without a vendor VISA. On this bench they live in a conda environment called `pyvisa`, so run those scripts with `~/miniconda3/envs/pyvisa/bin/python`.
- Close the WaveForms app before running: only one program can use the AD3 at a time.

## Hardware setup

Schematic of the bench: [setup/test_setup.pdf](setup/test_setup.pdf) (KiCad 9 source in [setup/](setup)).

```
DUT GND ──> current-sense amp (4 Ω transimpedance) ──> IRF740 drain
DUT -5 V ──> IRF740 source ──> AD3 GND
AD3 W1  ──> gate resistor (330 Ω, at the gate pin) ──> IRF740 gate
AD3 V+ (5 V) ──> current-sense amp supply
AD3 CH1+ ──> DUT -5 V,  CH1- ──> DUT GND       (rail voltage)
AD3 CH2± ──> current-sense amp differential output (current)
DHO CH1 10× probe: tip ──> DUT GND, ground spring ──> DUT -5 V   (at the DUT output, ripple)
```

> **Warning:** AD3 ground (and therefore the computer's ground) sits on the DUT -5 V rail. Power the DUT from an **isolated** source such as a USB-C charger or power bank, never from the same computer's USB, or the -5 V rail is shorted to GND through the shared ground. The DHO's ground is mains earth and, through its USB cable, the same computer ground, so its probe ground must also go on -5 V only.

The gate resistor is needed: without it the IRF740 and its wiring oscillated at about 5 MHz and latched. The sweep script checks for this at every point (100 MHz capture of CH2) and aborts if it detects oscillation.

## Usage

```bash
python3 check_setup.py                         # preflight: rail voltage, current offset, oscillation level
python3 iv_sweep.py --source "USB-C charger" --gate-max 5.0
python3 iv_sweep.py --source "USB-C charger" --gate-max 5.0 --unit U2   # label the board under test
python3 plot_iv.py data/rev2.2/*_iv.csv -o overlay.png
python3 plot_datasheet.py                      # datasheet figures (I-V of all units, 20 MHz ripple) -> ../docs/images
python3 ripple.py --source "USB-C charger" --gate-max 5.0                 # ripple at 0/50/100/250 mA
python3 ripple.py --source "USB-C charger" --gate-max 5.0 --probe-shorted --loads 0,250   # both CH1 probes on DUT GND
~/miniconda3/envs/pyvisa/bin/python dho_ripple.py --source "USB-C charger" --gate-max 5.0 --unit U2      # 20 MHz ripple on the DHO
~/miniconda3/envs/pyvisa/bin/python dho_ripple.py --source "USB-C charger" --gate-max 5.0 --noise-floor --loads 0,250   # probe tip on its own ground
```

`iv_sweep.py` steps the load from 0 to 300 mA in 10 mA steps (`--max-current`, `--step`), adjusting the gate in a closed loop at each point. It stops and turns the gate off on over-current, a negative current reading (wrong CH2 polarity: use `--current-sign -1`), rail collapse (|V| < 3 V), load oscillation, or if the current can't be reached within the gate limit (default 4 V, `--gate-max` up to 5 V). Results are saved as a CSV and PNG in `data/`; move the runs you keep into the folder for that board revision (`plot_datasheet.py` reads `data/rev2.2/`).

| Script | Purpose |
|---|---|
| `ad3.py` | ctypes wrapper for the WaveForms SDK (supply, W1 gate drive, scope capture, safe shutdown) |
| `bench.py` | Shared settings, pre-run checklist and measurement helpers |
| `check_setup.py` | Preflight check |
| `iv_sweep.py` | IV sweep |
| `plot_iv.py` | Plot or overlay sweep CSVs |
| `plot_datasheet.py` | Datasheet figures from the Rev 2.2 data: `fig_iv_4units.png` (output voltage vs load, U1–U4) and `fig_ripple.png` (20 MHz ripple vs load, worst case/typical over all DHO runs, with noise floor); writes to `docs/images/` (`-o` to change) |
| `updown_hold.py` | Up/down sweep then constant-current hold (separates heating from load effects) |
| `ripple.py` | -5 V ripple at defined bandwidths (LF ~0.5 MHz and HF 20 MHz) at set loads; `--probe-shorted` for the noise floor |
| `dho.py` | pyvisa wrapper for the Rigol DHO800 (ripple setup: AC coupling, 20 MHz bandwidth limit; vertical autoscale, Vpp/Vrms polling, screenshot) |
| `dho_ripple.py` | -5 V ripple on the DHO (20 MHz BW) while the AD3 sets the load (default 0/50/100/250 mA, ramped in 10 mA steps); logs median/p95/max Vpp and Vrms per load plus a scope screenshot; `--unit` labels the board, `--noise-floor` for the probe noise floor |

## Data

- [data/rev2.2](data/rev2.2): Rev 2.2, USB-C input (2026-12-02 to 2026-12-03): I-V sweeps, ripple runs and scope screenshots
- [data/rev2](data/rev2): Rev 2 measurements (`NVC2-testing.ods`), R plot script and plot
