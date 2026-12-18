"""Checks of a board run with commands over its USB2 hat (firmware 35+), with no serial port.

usage: python hat_checks.py [SERIALPORT] [nevents] [--boards=N]

The library is given no serial port: it finds the hat as the GUI does (an FT232H whose description says "Haasoscope",
not a HaasoscopePro's), and the board answers there. SERIALPORT, the board's CH340 if it has its cable too, is held
open meanwhile (so the library can't use it), and nothing may come back over it. Fast USB2 (the hat's sync 245 FIFO,
if its EEPROM is set for it and a driver is there) and then slow USB2 (its serial port): the init, the settings
readback (157), the board's unique ID (142), the clock check (156), the slow ADC (119, the temperature), and events
with the ADCs' test pattern (a ramp, with averaging off: every step that isn't the ramp's is a bad sample), with and
without downsampling and the logic analyzer, and normal data, with the events per second. Fast then slow also checks
that the hat goes back to its EEPROM's mode when fast USB2 ends. The ADCs are turned off at the end (the cleanup).
With --boards=N, N chained boards, each with its hat: every board's answers (through its own hat), and every event
read from every board, each board's samples checked; their unique IDs must differ. And a burst of 64 commands (128
bytes) in one write: every board must act on the last (board 0 passes them on through an 8-byte FIFO, at 1.5 Mbaud:
with firmware 35-37 the library paces the bytes to its hat, else the later boards lose most of them; 38+ takes them
from its hat only as fast as it passes them on, and the library sends them at once).
"""
import os, sys, time, io, contextlib
import numpy as np
from serial import Serial
sw = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, sw); os.chdir(sw)
import libs.HaasoscopeLibQt as H
from libs import hatlink

args = [a for a in sys.argv[1:] if not a.startswith('--')]
opts = dict((a[2:].split('=', 1) + ['1'])[:2] for a in sys.argv[1:] if a.startswith('--'))
serport = args[0] if args and not args[0].isdigit() else None
nev = int(args[-1]) if args and args[-1].isdigit() else 300
nb = H.num_board = int(opts.get('boards', 1))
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

def event(d, f): # one event from each board, asked for as the GUI does: f(d) of each board's, or None if it sent none
    if d.dousb and d.dousbparallel: d.ser.write(bytes([100, 51, 255])) # (fast USB2: prime, then every board sends)
    else: d.ser.write(bytes([100])); time.sleep(0.01)
    out = []
    for b in range(nb):
        d.timedout = False; d.getdata(b)
        out.append(None if d.timedout else f(d))
    return out

def ramps(d, label, n):
    touts = bad = badev = 0; t0 = time.perf_counter()
    for i in range(n):
        for b, r in enumerate(event(d, badsteps)):
            if r is None: touts += 1; continue
            bad += sum(r); badev += any(r)
            if any(r) and badev <= 3: print(f'    event {i}, board {b}: bad steps per channel {r}', flush=True)
    dt = time.perf_counter() - t0
    boards = f' from each of {nb} boards' if nb > 1 else ''
    check(touts == 0 and bad == 0, f'{label}: {n} events{boards}, {n / dt:.1f}/s, timed out {touts}, '
                                   f'events with bad samples {badev} ({bad} bad steps)')

def answer(d, cmd, n, b=0): # a command's answer from board b, over its hat
    d.ser.write(bytes([53, b])); d.ser.write(bytes(cmd)); return d.ser.read(n)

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
        d.ser.write(bytes([120, 0, 16])); time.sleep(0.01) # (16 slow ADC samples)
        ids = []
        for b in range(nb):
            on = f'board {b}: ' if nb > 1 else ''
            r = answer(d, [157], 26, b)
            check(len(r) == 26 and (sum(r[:24]) & 0xffff) == r[24] | (r[25] << 8) and r[0] == b, f'{on}157: the settings and their sum ({len(r)} bytes, ID {r[0] if r else None})')
            r = answer(d, [142], 8, b); ids.append(r)
            check(len(r) == 8 and any(r), f'{on}142: the unique ID {r.hex()}')
            r = answer(d, [156], 6, b)
            check(len(r) == 6 and (sum(r[:5]) & 255) == r[5], f'{on}156: the clock check ({len(r)} bytes)')
            r = answer(d, [119], 32, b)
            temps = [(r[2*i] | (r[2*i + 1] << 8)) for i in range(len(r) // 2)]
            check(len(r) == 32 and all(0 < t < 4096 for t in temps), f'{on}119: 16 samples of the temperature sensor, codes {min(temps, default=0)}-{max(temps, default=0)}')
        if nb > 1:
            check(len(set(ids)) == nb, f'the {nb} boards have different unique IDs')
            base = answer(d, [157], 26, 0)[1]
            for x in (201, 202):
                t0 = time.perf_counter(); d.ser.write(bytes(sum(([127, 170 + k % 20] for k in range(63)), []) + [127, x])); dt = time.perf_counter() - t0
                got = [answer(d, [157], 26, b)[1:2] for b in range(nb)]
                check(all(g == bytes([x]) for g in got), f'a burst of 64 commands (128 bytes, written in {1000 * dt:.0f} ms): each board\'s threshold {[g[0] if g else None for g in got]}, {x} sent last')
            d.ser.write(bytes([127, base]))
        d.ser.write(bytes([53, nb - 1])) # (the last board selected again, as the library leaves it)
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
        touts = flat = odd0 = 0; t0 = time.perf_counter()
        def noramp(d): # (no ramp from sample 1 on; and whether sample 0 is far from the rest, in any channel)
            xs = [np.asarray(d.ydata[c]).view(np.uint8).astype(int) for c in range(4)]
            return int(np.ptp(xs[0][1:])) < 64, any(abs(x[0] - np.median(x[1:])) > 20 for x in xs)
        for i in range(nev):
            for r in event(d, noramp):
                if r is None: touts += 1
                else: flat += r[0]; odd0 += r[1]
        check(touts == 0 and flat == nev * nb, f'normal data: {nev} events{" from each board" if nb > 1 else ""}, {nev / (time.perf_counter() - t0):.1f}/s, timed out {touts}, without the test pattern {flat}')
        # (before firmware 37, with averaging on, the first sample written after the trigger is primed could be a
        # partial sum, 1/2^downsample of the rest: the event's sample 0 when the trigger came at once, as at a high rate)
        if d.minfirmwareversion >= 37: check(odd0 == 0, f'sample 0 like the rest in every event ({odd0} not; averaging {"on" if d.dohighres else "off"}, downsample {d.downsample})')
        elif odd0: print(f'  NOTE  sample 0 far from the rest (averaging on, downsample {d.downsample}) in {odd0} of {nev * nb - touts} events: a partial sum, fixed in firmware 37', flush=True)
        quiet(d.toggledousb) # USB2 readout off (the GUI's USB2 box): events come back as 153's answers, over the hat
        d.ser.write(bytes([131, 6, 0x50])); time.sleep(0.02)
        if highres: d.ser.write(bytes([143])); time.sleep(0.02)
        ramps(d, 'USB2 readout off: events as answers over the hat, with their checksum', nev // 3)
        if highres: d.ser.write(bytes([143])); time.sleep(0.02)
        d.ser.write(bytes([131, 6, 0x10])); time.sleep(0.02)
        quiet(d.toggledousb)
        check(d.dousb, 'and USB2 readout on again')
        for b in range(nb): check(quiet(d.getfirmwareversion, b) >= 35, f'and 147 again: {"board %d" % b if nb > 1 else "the"} version')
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
