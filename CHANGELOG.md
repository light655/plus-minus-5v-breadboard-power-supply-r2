# Changelog

## Rev 2.2 (2025-12)

Minor revision of Rev 2.

- Added **J2** screw terminal as an alternative 5 V input (pin 1 GND, pin 2 +5 V; regulated 5 V only, unprotected).
- Added **D1** (1N5819WS) between USB VBUS and the +5 V rail, so power from J2 cannot flow back into the USB host. This is reverse-current protection, not over-voltage protection.
- Added an **LC output filter** on the -5 V rail (L2 22 µH, C6/C7 100 µF).
- **Removed the current-sense resistor** (R1, "R270"); MC34063 Ipk (pin 7) is tied to Vin. The -5 V rail has no short-circuit protection.
- Designators changed: left-rail jumper J7 → **J3**, power LED D2 → **D5**.

Measured (one unit, USB-C input): -5 V rail -5.00 V at no load, regulated within 1 % up to about 100 mA, -4.77 V at 250 mA. See [test/data/rev2.2](test/data/rev2.2).

## Rev 2

First version sold on Tindie. MC34063 inverting converter with a 0.27 Ω current-sense resistor.
Datasheet and schematic: [docs/archive/rev2](docs/archive/rev2). Measurements: [test/data/rev2](test/data/rev2).
