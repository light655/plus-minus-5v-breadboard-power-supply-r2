"""Minimal ctypes wrapper around the Digilent WaveForms SDK for the NVC2 IV test.

Hardware (see README section in iv_sweep.py):
  AD3 GND  = DUT -5 V rail = IRF740 source  -> W1 voltage is Vgs directly
  CH1+ = DUT -5 V, CH1- = DUT GND           -> CH1 reads the rail voltage (negative)
  CH2  = differential output of the 4 ohm transimpedance current-sense amp
  V+   = 5 V supply for the current-sense amp
"""

import sys
import time
from ctypes import byref, c_double, c_int, c_ubyte, cdll, create_string_buffer

import numpy as np

sys.path.append("/usr/share/digilent/waveforms/samples/py")
from dwfconstants import (  # noqa: E402
    AnalogOutNodeCarrier,
    DwfParamOnClose,
    DwfStateDone,
    acqmodeSingle,
    filterAverage,
    funcDC,
    hdwfNone,
)

GATE_MAX_V = 4.0  # default gate limit (user request); raise with --gate-max
GATE_ABS_MAX_V = 5.0  # AD3 W1 output ceiling; --gate-max cannot exceed this


class AD3Error(RuntimeError):
    pass


class AD3:
    def __init__(self):
        self.dwf = cdll.LoadLibrary("libdwf.so")
        self.hdwf = c_int()
        self.gate_v = 0.0
        self.gate_max = GATE_MAX_V

    # ---------------------------------------------------------------- basics
    def _err(self, what):
        msg = create_string_buffer(512)
        self.dwf.FDwfGetLastErrorMsg(msg)
        raise AD3Error(f"{what}: {msg.value.decode(errors='replace').strip()}")

    def open(self):
        # On close: stop all instruments (W1 and supplies return to off/0 V).
        self.dwf.FDwfParamSet(DwfParamOnClose, c_int(1))
        self.dwf.FDwfDeviceOpen(c_int(-1), byref(self.hdwf))
        if self.hdwf.value == hdwfNone.value:
            self._err("Failed to open Analog Discovery")
        self.dwf.FDwfDeviceAutoConfigureSet(self.hdwf, c_int(0))
        # Make sure the gate is at 0 V before anything else.
        self._config_w1(0.0)
        return self

    def __enter__(self):
        return self.open()

    def __exit__(self, *exc):
        self.shutdown()
        return False

    # ---------------------------------------------------------------- supply
    def supply_on(self, volts=5.0):
        d, h = self.dwf, self.hdwf
        d.FDwfAnalogIOChannelNodeSet(h, c_int(0), c_int(0), c_double(1))  # V+ enable
        d.FDwfAnalogIOChannelNodeSet(h, c_int(0), c_int(1), c_double(volts))  # V+ level
        d.FDwfAnalogIOEnableSet(h, c_int(1))  # master enable
        d.FDwfAnalogIOConfigure(h)

    def supply_readback(self):
        v = c_double()
        self.dwf.FDwfAnalogIOStatus(self.hdwf)
        self.dwf.FDwfAnalogIOChannelNodeStatus(self.hdwf, c_int(0), c_int(1), byref(v))
        return v.value

    def supply_off(self):
        self.dwf.FDwfAnalogIOEnableSet(self.hdwf, c_int(0))
        self.dwf.FDwfAnalogIOConfigure(self.hdwf)

    # ---------------------------------------------------------------- gate (W1)
    def _config_w1(self, volts):
        d, h = self.dwf, self.hdwf
        ch = c_int(0)
        d.FDwfAnalogOutNodeEnableSet(h, ch, AnalogOutNodeCarrier, c_int(1))
        d.FDwfAnalogOutNodeFunctionSet(h, ch, AnalogOutNodeCarrier, funcDC)
        d.FDwfAnalogOutNodeOffsetSet(h, ch, AnalogOutNodeCarrier, c_double(volts))
        d.FDwfAnalogOutConfigure(h, ch, c_int(1))
        self.gate_v = volts

    def set_gate(self, volts):
        if not (0.0 <= volts <= min(self.gate_max, GATE_ABS_MAX_V)):
            raise AD3Error(f"Refusing gate voltage {volts:.3f} V (allowed 0..{self.gate_max} V)")
        self._config_w1(volts)

    def gate_off(self):
        self._config_w1(0.0)

    # ---------------------------------------------------------------- scope
    def setup_scope(self, fs=1e6, n=16384, ch1_range=50.0, ch1_offset=0.0,
                    ch2_range=5.0, ch2_offset=0.0):
        d, h = self.dwf, self.hdwf
        self.n = n
        d.FDwfAnalogInChannelEnableSet(h, c_int(-1), c_int(1))
        d.FDwfAnalogInChannelFilterSet(h, c_int(-1), filterAverage)
        d.FDwfAnalogInChannelRangeSet(h, c_int(0), c_double(ch1_range))
        d.FDwfAnalogInChannelOffsetSet(h, c_int(0), c_double(ch1_offset))
        d.FDwfAnalogInChannelRangeSet(h, c_int(1), c_double(ch2_range))
        d.FDwfAnalogInChannelOffsetSet(h, c_int(1), c_double(ch2_offset))
        d.FDwfAnalogInAcquisitionModeSet(h, acqmodeSingle)
        d.FDwfAnalogInFrequencySet(h, c_double(fs))
        d.FDwfAnalogInBufferSizeSet(h, c_int(n))
        d.FDwfAnalogInConfigure(h, c_int(1), c_int(0))
        # The device caps the size at its buffer limit; the readback is only valid after Configure.
        actual = c_int()
        d.FDwfAnalogInBufferSizeGet(h, byref(actual))
        if actual.value > 0:
            self.n = actual.value
        time.sleep(0.2)
        return self.scope_settings()

    def buffer_max(self):
        """Largest single-acquisition buffer (samples per channel)."""
        lo, hi = c_int(), c_int()
        self.dwf.FDwfAnalogInBufferSizeInfo(self.hdwf, byref(lo), byref(hi))
        return hi.value

    def scope_settings(self):
        out = {}
        for ch in (0, 1):
            r, o = c_double(), c_double()
            self.dwf.FDwfAnalogInChannelRangeGet(self.hdwf, c_int(ch), byref(r))
            self.dwf.FDwfAnalogInChannelOffsetGet(self.hdwf, c_int(ch), byref(o))
            out[f"ch{ch + 1}"] = (r.value, o.value)
        fs = c_double()
        self.dwf.FDwfAnalogInFrequencyGet(self.hdwf, byref(fs))
        out["fs"] = fs.value
        return out

    def acquire(self, timeout=5.0):
        """Single-shot acquisition. Returns (ch1, ch2) numpy arrays in volts."""
        d, h = self.dwf, self.hdwf
        d.FDwfAnalogInConfigure(h, c_int(0), c_int(1))
        sts = c_ubyte()
        t0 = time.time()
        while True:
            if d.FDwfAnalogInStatus(h, c_int(1), byref(sts)) == 0:
                self._err("AnalogIn status failed")
            if sts.value == DwfStateDone.value:
                break
            if time.time() - t0 > timeout:
                raise AD3Error("Acquisition timeout")
            time.sleep(0.005)
        buf = (c_double * self.n)()
        d.FDwfAnalogInStatusData(h, c_int(0), buf, c_int(self.n))
        ch1 = np.frombuffer(buf, dtype=float).copy()
        d.FDwfAnalogInStatusData(h, c_int(1), buf, c_int(self.n))
        ch2 = np.frombuffer(buf, dtype=float).copy()
        return ch1, ch2

    # ---------------------------------------------------------------- shutdown
    def shutdown(self):
        if self.hdwf.value == hdwfNone.value:
            return
        try:
            self.gate_off()
            self.dwf.FDwfAnalogOutReset(self.hdwf, c_int(0))
            self.supply_off()
        finally:
            self.dwf.FDwfDeviceClose(self.hdwf)
            self.hdwf = c_int(hdwfNone.value)
