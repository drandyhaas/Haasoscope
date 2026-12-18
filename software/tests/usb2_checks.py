"""Checks of event readout over USB2 through the library (HaasoscopeLibQt), on a lone board with a USB2 hat.

usage: python usb2_checks.py PORT [nevents] [--long N] [--boards=N]

The library finds the hat as the GUI does (an FT232H whose description says "Haasoscope", not a HaasoscopePro's).
USB2 events have no checksum, so each is checked with the ADCs' test pattern on (a ramp, with averaging off): every
step of the ramp that isn't the ramp's step is a bad sample. For fast USB2 (sync 245 FIFO, if the hat's EEPROM is set
for it and a driver is there) and then slow USB2 (the hat's serial port), with and without downsampling, with the
logic analyzer, and with normal data; it prints the events per second. Fast then slow in one run also checks that the
hat is put back in its EEPROM's mode when fast USB2 ends: left in sync FIFO, slow USB2 gets each byte 2-5 times.
--long N: also read N events over fast USB2 (about 1000 a second), e.g. with the board warmed up.
The ADCs are turned off at the end (the library's cleanup). With --boards=N, a chain of N boards, each with its hat,
commands over the first board's serial port: every event read from every board, each board's checked.
"""
import os, sys, time, io, contextlib
import numpy as np
sw = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, sw); os.chdir(sw)
import libs.HaasoscopeLibQt as H

args = [a for a in sys.argv[1:] if not a.startswith('--')]
port = args[0]; nev = int(args[1]) if len(args) > 1 else 300
nlong = int(sys.argv[sys.argv.index('--long') + 1]) if '--long' in sys.argv else 0
if '--long' in sys.argv: args.remove(sys.argv[sys.argv.index('--long') + 1]); port = args[0]; nev = int(args[1]) if len(args) > 1 else 300
opts = dict((a[2:].split('=', 1) + ['1'])[:2] for a in sys.argv[1:] if a.startswith('--'))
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

def event(d, f=lambda d: True): # one event from each board, asked for as the GUI does: f(d) of each, None if none came
    if d.dousbparallel: d.ser.write(bytes([100, 51, 255])) # (fast USB2: prime, then every board sends)
    else: d.ser.write(bytes([100])); time.sleep(0.01)
    out = []
    for b in range(nb):
        d.timedout = False; d.getdata(b); out.append(None if d.timedout else f(d))
    return out

def ramps(d, label, n):
    touts = bad = badev = 0; t0 = time.perf_counter()
    for i in range(n):
        for b, r in enumerate(event(d, badsteps)):
            if r is None: touts += 1; continue
            bad += sum(r); badev += any(r)
            if any(r) and badev <= 3: print(f'    event {i}{", board %d" % b if nb > 1 else ""}: bad steps per channel {r}', flush=True)
    dt = time.perf_counter() - t0
    check(touts == 0 and bad == 0, f'{label}: {n} events{" from each of %d boards" % nb if nb > 1 else ""}, {n / dt:.1f}/s, timed out {touts}, '
                                   f'events with bad samples {badev} ({bad} bad steps)')

def section(fast):
    print('fast USB2:' if fast else 'slow USB2:')
    d = H.Haasoscope(); d.serport = port
    if not fast: d.autofastusb = False # (slow USB2 on the hat's serial port)
    try:
        with contextlib.redirect_stdout(io.StringIO()): ok = d.setup_connections() and d.init()
        if not ok: check(False, 'the library init failed'); return
        if not d.dousb or d.dofastusb != fast:
            check(False, f'not in {"fast" if fast else "slow"} USB2: USB2 readout {d.dousb}, fast {d.dofastusb} (is a hat on the board?)'); return
        if d.minfirmwareversion < 24: check(False, 'needs firmware 24+'); return
        d.ser.write(bytes([131, 6, 0x50])); time.sleep(0.02) # the test pattern
        highres = d.dohighres
        if highres: d.ser.write(bytes([143])); time.sleep(0.02) # averaging off: it smears the ramp's wraps
        ds = d.downsample
        ramps(d, f'test pattern, downsample {ds}', nev)
        quiet(d.telldownsample, 0); time.sleep(0.02)
        ramps(d, 'test pattern, no downsampling', nev)
        quiet(d.togglelogicanalyzer); ramps(d, 'with the logic analyzer', nev // 2); quiet(d.togglelogicanalyzer)
        if fast and nlong: ramps(d, 'long run, no downsampling', nlong)
        quiet(d.telldownsample, ds); time.sleep(0.02)
        if highres: d.ser.write(bytes([143])); time.sleep(0.02)
        d.ser.write(bytes([131, 6, 0x10])); time.sleep(0.02) # test pattern off
        touts = 0; t0 = time.perf_counter()
        for i in range(nev): touts += sum(r is None for r in event(d))
        check(touts == 0, f'normal data: {nev} events, {nev / (time.perf_counter() - t0):.1f}/s, timed out {touts}')
    finally:
        with contextlib.redirect_stdout(io.StringIO()): d.cleanup()

section(fast=True)
section(fast=False)
print('all checks OK' if nfail == 0 else f'{nfail} checks FAILED')
sys.exit(1 if nfail else 0)
