"""Minimal pyvisa wrapper for a Rigol DHO800-series oscilloscope (tested on a DHO814).

Needs pyvisa + pyvisa-py (the 'pyvisa' conda environment on this machine).
Measurements use the scope's own hardware bandwidth limit and measurement engine.
"""

import time

import pyvisa

INVALID = 9.0e37  # the scope returns 9.9E37 for "no valid measurement" (e.g. clipped)


class DHO:
    def __init__(self, resource=None, timeout_ms=10000):
        self.rm = pyvisa.ResourceManager("@py")
        if resource is None:
            found = [r for r in self.rm.list_resources() if r.startswith("USB") and "DHO8" in r]
            if not found:
                raise RuntimeError("No Rigol DHO800 found on USB")
            resource = found[0]
        self.s = self.rm.open_resource(resource, timeout=timeout_ms)
        self.s.read_termination = "\n"
        self.s.write_termination = "\n"
        self.idn = self.query("*IDN?")

    def write(self, cmd):
        self.s.write(cmd)
        time.sleep(0.05)

    def query(self, cmd):
        return self.s.query(cmd).strip()

    def check_error(self):
        err = self.query(":SYSTem:ERRor?")
        if not err.startswith("0,"):
            raise RuntimeError(f"Scope error: {err}")

    def setup_ripple(self, ch=1, probe=10, scale=0.02, timebase=1e-3, mdepth="1M"):
        """AC coupling, 20 MHz bandwidth limit, centred trace, free-running acquisition."""
        c = f":CHANnel{ch}"
        for cmd in (f"{c}:DISPlay ON", f"{c}:PROBe {probe}", f"{c}:COUPling AC", f"{c}:BWLimit 20M",
                    f"{c}:SCALe {scale}", f"{c}:OFFSet 0", ":ACQuire:TYPE NORMal",
                    f":ACQuire:MDEPth {mdepth}", f":TIMebase:MAIN:SCALe {timebase}",
                    ":TIMebase:MAIN:OFFSet 0", ":TRIGger:MODE EDGE", f":TRIGger:EDGE:SOURce CHANnel{ch}",
                    ":TRIGger:SWEep AUTO", ":RUN"):
            self.write(cmd)
        self.check_error()
        return self.settings(ch)

    def settings(self, ch=1):
        c = f":CHANnel{ch}"
        out = {k: self.query(f"{c}:{k}?") for k in ("PROBe", "COUPling", "BWLimit", "SCALe", "OFFSet")}
        out["TIMebase"] = self.query(":TIMebase:MAIN:SCALe?")
        out["SRATe"] = self.query(":ACQuire:SRATe?")
        out["MDEPth"] = self.query(":ACQuire:MDEPth?")
        return out

    def item(self, name, ch=1):
        return float(self.query(f":MEASure:ITEM? {name},CHANnel{ch}"))

    def set_scale(self, scale, ch=1):
        self.write(f":CHANnel{ch}:SCALe {scale}")

    def autoscale_vertical(self, ch=1, scales=(0.005, 0.01, 0.02, 0.05, 0.1, 0.2), settle=0.6):
        """Pick the smallest V/div where the signal p-p fits in ~6 of the 8 divisions."""
        for sc in scales:
            self.set_scale(sc, ch)
            time.sleep(settle)
            vpp = max(self.item("VPP", ch) for _ in range(3))
            if vpp < INVALID and vpp < 6 * sc:
                return sc
        return scales[-1]

    def collect(self, n=50, ch=1, interval=0.3):
        """Poll VPP and VRMS n times (each poll reads the latest acquisition).

        At 10 Mpts the DHO814 updates its measurements ~4 times/s, so polls closer
        than ~0.25 s would read the same acquisition twice.
        """
        vpp, vrms = [], []
        for _ in range(n):
            time.sleep(interval)
            a, b = self.item("VPP", ch), self.item("VRMS", ch)
            if a < INVALID:
                vpp.append(a)
            if b < INVALID:
                vrms.append(b)
        return vpp, vrms

    def screenshot(self, path):
        """Save the scope screen as PNG."""
        data = self.s.query_binary_values(":DISPlay:DATA? PNG", datatype="B", container=bytes)
        with open(path, "wb") as f:
            f.write(data)

    def close(self):
        try:
            self.s.close()
        finally:
            self.rm.close()
