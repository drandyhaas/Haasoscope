"""Checks of a board run with commands over its USB2 hat (firmware 35+), with no serial port.

usage: python hat_checks.py [SERIALPORT] [nevents]

The library is given no serial port: it finds the hat as the GUI does (an FT232H whose description says "Haasoscope",
not a HaasoscopePro's), and the board answers there. SERIALPORT, the board's CH340 if it has its cable too, is held
open meanwhile (so the library can't use it), and nothing may come back over it. Fast USB2 (the hat's sync 245 FIFO,
if its EEPROM is set for it and a driver is there) and then slow USB2 (its serial port): the init, the settings
readback (157), the board's unique ID (142), the clock check (156), the slow ADC (119, the temperature), and events
with the ADCs' test pattern (a ramp, with averaging off: every step that isn't the ramp's is a bad sample), with and
without downsampling and the logic analyzer, and normal data, with the events per second. Fast then slow also checks
that the hat goes back to its EEPROM's mode when fast USB2 ends. The ADCs are turned off at the end (the cleanup).
"""
import os, sys, time, io, contextlib
import numpy as np
from serial import Serial
sw = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, sw); os.chdir(sw)
import libs.HaasoscopeLibQt as H
from libs import hatlink

args = [a for a in sys.argv[1:] if not a.startswith('--')]
serport = args[0] if args and not args[0].isdigit() else None
nev = int(args[-1]) if args and args[-1].isdigit() else 300
nfail = 0
def check(ok, text):
    global nfail
    nfail += not ok
    print(('  OK    ' if ok else '  FAIL  ') + text, flush=True)
def quiet(f, *a):
    with contextlib.redirect_stdout(io.StringIO()): return f(*a)

def badsteps(d): # bad steps of the test-pattern ramp in each channel of the event just read
    out = []
    for c in range(4):
        x = np.asarray(d.ydata[c]).view(np.uint8).astype(int); s = np.diff(x)
        rises = s[s > -64]; v, k = np.unique(rises, return_counts=True); step = v[np.argmax(k)]
        out.append(int(np.sum((s != step) & (s != step - 256))))
    return out

def event(d): # one event, asked for as the GUI does
    d.timedout = False
    if d.dousb and d.dousbparallel: d.ser.write(bytes([100, 51, 255])) # (fast USB2: prime, then every board sends)
    else: d.ser.write(bytes([100])); time.sleep(0.01)
    d.getdata(0)
    return not d.timedout

def ramps(d, label, n):
    touts = bad = badev = 0; t0 = time.perf_counter()
    for i in range(n):
        if not event(d): touts += 1; continue
        r = badsteps(d); bad += sum(r); badev += any(r)
        if any(r) and badev <= 3: print(f'    event {i}: bad steps per channel {r}', flush=True)
    dt = time.perf_counter() - t0
    check(touts == 0 and bad == 0, f'{label}: {n} events, {n / dt:.1f}/s, timed out {touts}, '
                                   f'events with bad samples {badev} ({bad} bad steps)')

def answer(d, cmd, n): # a command's answer over the hat
    d.ser.write(bytes(cmd)); return d.ser.read(n)

def section(fast, ser):
    print('fast USB2:' if fast else 'slow USB2:')
    d = H.Haasoscope() # (no serial port given)
    if not fast: d.autofastusb = False # (slow USB2 on the hat's serial port)
    try:
        with contextlib.redirect_stdout(io.StringIO()): ok = d.setup_connections() and d.init()
        if not ok: check(False, 'the library init failed (is the hat on the board, with firmware 35+?)'); return
        check(d.hatlink and isinstance(d.ser, hatlink.HatLink), f'init with commands over the hat, firmware {d.minfirmwareversion}')
        if not d.dousb or d.dofastusb != fast:
            check(False, f'not in {"fast" if fast else "slow"} USB2: USB2 readout {d.dousb}, fast {d.dofastusb}'); return
        r = answer(d, [157], 26)
        check(len(r) == 26 and (sum(r[:24]) & 0xffff) == r[24] | (r[25] << 8), f'157: the settings and their sum ({len(r)} bytes)')
        r = answer(d, [142], 8)
        check(len(r) == 8 and any(r), f'142: the unique ID {r.hex()}')
        r = answer(d, [156], 6)
        check(len(r) == 6 and (sum(r[:5]) & 255) == r[5], f'156: the clock check ({len(r)} bytes)')
        d.ser.write(bytes([120, 0, 16])); time.sleep(0.01) # (16 slow ADC samples)
        r = answer(d, [119], 32)
        temps = [(r[2*i] | (r[2*i + 1] << 8)) for i in range(len(r) // 2)]
        check(len(r) == 32 and all(0 < t < 4096 for t in temps), f'119: 16 samples of the temperature sensor, codes {min(temps, default=0)}-{max(temps, default=0)}')
        quiet(d.tellsamplesmax10adc)
        d.ser.write(bytes([131, 6, 0x50])); time.sleep(0.02) # the test pattern
        highres = d.dohighres
        if highres: d.ser.write(bytes([143])); time.sleep(0.02) # averaging off: it smears the ramp's wraps
        ds = d.downsample
        ramps(d, f'test pattern, downsample {ds}', nev)
        quiet(d.telldownsample, 0); time.sleep(0.02)
        ramps(d, 'test pattern, no downsampling', nev)
        quiet(d.togglelogicanalyzer); ramps(d, 'with the logic analyzer', nev // 2); quiet(d.togglelogicanalyzer)
        quiet(d.telldownsample, ds); time.sleep(0.02)
        if highres: d.ser.write(bytes([143])); time.sleep(0.02)
        d.ser.write(bytes([131, 6, 0x10])); time.sleep(0.02) # test pattern off
        touts = flat = 0; t0 = time.perf_counter()
        for i in range(nev):
            if not event(d): touts += 1; continue
            x = np.asarray(d.ydata[0]).view(np.uint8).astype(int); flat += int(x.max() - x.min()) < 64 # (no ramp)
        check(touts == 0 and flat == nev, f'normal data: {nev} events, {nev / (time.perf_counter() - t0):.1f}/s, timed out {touts}, without the test pattern {flat}')
        quiet(d.toggledousb) # USB2 readout off (the GUI's USB2 box): events come back as 153's answers, over the hat
        d.ser.write(bytes([131, 6, 0x50])); time.sleep(0.02)
        if highres: d.ser.write(bytes([143])); time.sleep(0.02)
        ramps(d, 'USB2 readout off: events as answers over the hat, with their checksum', nev // 3)
        if highres: d.ser.write(bytes([143])); time.sleep(0.02)
        d.ser.write(bytes([131, 6, 0x10])); time.sleep(0.02)
        quiet(d.toggledousb)
        check(d.dousb, 'and USB2 readout on again')
        check(d.getfirmwareversion(0) >= 35, 'and 147 again: the version')
    finally:
        with contextlib.redirect_stdout(io.StringIO()): d.cleanup()
        if ser is not None:
            time.sleep(0.05); n = ser.in_waiting
            check(n == 0, f'nothing came back over the serial port ({n} bytes)')
            ser.reset_input_buffer()

ser = Serial(serport, 1500000, timeout=0.1, stopbits=2) if serport else None
try:
    section(True, ser)
    section(False, ser)
finally:
    if ser is not None: ser.close()
print('all checks OK' if nfail == 0 else f'{nfail} checks FAILED')
sys.exit(1 if nfail else 0)
