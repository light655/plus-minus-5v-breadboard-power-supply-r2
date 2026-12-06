# Changelog

## Rev 2.2 (2025-12)

Minor revision of Rev 2.

- Added **J2** screw terminal as an alternative 5 V input (pin 1 GND, pin 2 +5 V; regulated 5 V only, unprotected).
- Added **D1** (1N5819WS) between USB VBUS and the +5 V rail, so power from J2 cannot flow back into the USB host. This is reverse-current protection, not over-voltage protection.
- Added an **LC output filter** on the -5 V rail (L2 22 µH, C6/C7 100 µF).
- **Removed the current-sense resistor** (R1, "R270"); MC34063 Ipk (pin 7) is tied to Vin. The -5 V rail has no short-circuit protection.
- Designators changed: left-rail jumper J7 → **J3**, power LED D2 → **D5**.

Measured (four units, USB-C input, room temperature): -5 V rail -5.00 to -5.06 V from 0 to 100 mA, regulation knee at about 110 mA, -4.77 to -4.81 V at 250 mA. Ripple (20 MHz BW): up to 120 mVpp below 60 mA, where the MC34063 skips pulses; ≤ 30 mVpp at 100 mA and ≤ 50 mVpp at 250 mA. See [test/data/rev2.2](test/data/rev2.2) and the [datasheet](docs/datasheet_r2-2.pdf).

## Rev 2

First version sold on Tindie. MC34063 inverting converter with a 0.27 Ω current-sense resistor.
Datasheet and schematic: [docs/archive/rev2](docs/archive/rev2). Measurements: [test/data/rev2](test/data/rev2).
