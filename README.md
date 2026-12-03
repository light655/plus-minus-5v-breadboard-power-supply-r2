# ±5 V Breadboard Power Supply from USB-C

Power op-amp and analog circuits on a solderless breadboard: +5 V and -5 V from one USB-C cable, no bench supply needed.

Current hardware: **Rev 2.2**. See [CHANGELOG.md](CHANGELOG.md) for revision history.

![-5 V rail voltage vs load current, Rev 2.2](test/data/rev2.2/20261202-201740_usb-c_iv.png)

## Key features

- +5 V and -5 V rails from a USB Type-C charger (5.1 kΩ CC pull-downs) or a regulated 5 V supply on the J2 screw terminal
- -5 V rail: regulated to -5.0 V up to 100 mA, 250 mA max
- MC34063 inverting converter with an LC output filter
- Left breadboard rail selectable between +5 V and -5 V (J3); right rail fixed at +5 V
- Indicator LEDs for power and the left-rail selection

## Specifications (Rev 2.2, USB-C input, 4 units measured)

| Parameter | Condition | Value |
|---|---|---|
| -5 V output voltage | 0–100 mA | -5.01 V typ (-5.00 to -5.06 V) |
| | 250 mA | -4.79 V typ (-4.77 to -4.81 V) |
| Maximum continuous current, -5 V rail | | 250 mA |
| Regulation limit (knee) | | 110 mA |
| -5 V ripple, 20 MHz BW | below 60 mA (pulse-skipping) | ≤ 120 mVpp |
| | 100 mA | 25 mVpp typ, ≤ 30 mVpp |
| | 250 mA | 40 mVpp typ, ≤ 50 mVpp |
| Short-circuit protection, -5 V rail | | None |

Measured at room temperature at the breadboard rail, powered from a USB-C charger through J1. Typical values are the mean of four units; ranges are the measured spread, not guaranteed limits. Ripple measured with a 10× probe and ground spring, 20 MHz bandwidth limit. The +5 V rail and the J2 input are not yet characterised.

## Connectors

| Ref | Function |
|---|---|
| J1 | USB Type-C power input |
| J2 | Alternative 5 V input, screw terminal (pin 1 GND, pin 2 +5 V). Regulated 5 V only |
| J3 | Left-rail selector jumper (+5 V / -5 V) |
| J4, J5 | Left breadboard rail (selected voltage, GND) |
| J6, J7 | Right breadboard rail (+5 V, GND) |
| TP1 | -5 V before the output filter |
| D5 (green) | Power on |
| D3 (red) / D4 (green) | Left rail = -5 V / +5 V |

## Protection and warnings

- D1 blocks reverse current from J2 into the USB host. There is **no over-voltage, over-current or short-circuit protection**.
- J2 has no reverse-polarity protection. Use a regulated 5 V supply only.
- Avoid shorts and loads above 250 mA on the -5 V rail. A current-limited source or a resettable short-circuit protector is recommended.

## Repository layout

| Folder | Contents |
|---|---|
| [hardware/](hardware) | KiCad 9 project (schematic, PCB, custom footprints) and fabrication outputs (BOM, positions, Gerbers) |
| [docs/](docs) | Datasheet, schematic PDF, images; Rev 2 documents in [docs/archive/rev2](docs/archive/rev2) |
| [test/](test) | Analog Discovery 3 scripts for measuring the -5 V rail IV curve, and measurement data |

## License

| Part | License |
|---|---|
| Hardware design files ([hardware/](hardware)) | [CERN-OHL-S v2](LICENSE) (strongly reciprocal) |
| Test scripts ([test/](test)) | [MIT](test/LICENSE) |
| Documentation and images ([docs/](docs)) | [CC BY 4.0](docs/LICENSE) |

Copyright © 2024–2026 Chen, Liang-Yu.

Under CERN-OHL-S v2 you may make, modify and sell boards based on this design. If you distribute a modified design or products made from it, you must publish the modified design files under the same licence.
