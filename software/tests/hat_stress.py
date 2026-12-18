"""Stress test of a board's USB2 hat link (firmware 35+): the board's reads from the hat (RD#) and its writes (WR#).

usage: python hat_stress.py [SERIALPORT] [--seconds=N] [--fastonly] [--seed=N] [--inject=N]

The library is given no serial port, so it runs the board over its hat; SERIALPORT, the board's CH340 if it has its cable
too, is held open meanwhile, and nothing may come back over it. Fast USB2 first (the hat's sync 245 FIFO at 60 MHz, the
mode whose outputs miss timing at the slow corner: see issue 87), then slow USB2 (its serial port), each for:

- Commands in (RD#), N seconds: batches of 1-40 random setting commands (127, 140, 149: 1 byte; 125: 1 byte, at most 30;
  129: 2 bytes, 14 bits; 135, 138, 120: 2 bytes), so that up to about 100 bytes wait in the hat at once, with 157 (the settings and their
  16-bit sum) among them and at the end. Each 157 answer must show the settings the commands before it gave: a byte lost
  or doubled shifts the parsing (an argument taken as a command, or a command as an argument), and a setting comes back
  wrong. Argument bytes never take the values of commands that change something lasting or reach the flash (55, 131,
  136, 146, 160-164). After an error the parsing is brought back in step (padding, then 157). The answers are also
  single bytes written to the hat (WR#, waiting for TXE#). The settings are put back at the end.
- Events out (WR# and the data pins, in bursts at the full rate in fast USB2), N seconds: events of the ADCs' test
  pattern (a ramp, averaging off), every sample of the 4 channels checked. (From a fresh library init: after an error
  above, any setting could have changed.)
- Events as answers (USB2 readout off), N/2 seconds: the same events sent back as 153's answers over the hat, a byte at
  a time, with their checksum.

The ADCs are turned off at the end (the library's cleanup). --inject=N is a self-test of the commands part: each of its
first N batches is sent with one byte left out (as if the hat had lost it), and each must be caught.
"""
import os, sys, time, io, contextlib, random
import numpy as np
from serial import Serial
sw = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, sw); os.chdir(sw)
import libs.HaasoscopeLibQt as H
from libs import hatlink

args = [a for a in sys.argv[1:] if not a.startswith('--')]
opts = dict((a[2:].split('=', 1) + ['1'])[:2] for a in sys.argv[1:] if a.startswith('--'))
serport = args[0] if args else None
secs = float(opts.get('seconds', 60))
seed = int(opts.get('seed', int(time.time())))
ninject = int(opts.get('inject', 0))
rng = random.Random(seed)
nfail = 0
def check(ok, text):
    global nfail
    nfail += not ok
    print(('  OK    ' if ok else '  FAIL  ') + text, flush=True)
def quiet(f, *a):
    with contextlib.redirect_stdout(io.StringIO()): return f(*a)

AVOID = {55, 131, 136, 146, 160, 161, 162, 163, 164} # (argument bytes taken as one of these could change something lasting)
def rb(lo=0, hi=255):
    while True:
        v = rng.randint(lo, hi)
        if v not in AVOID: return v

def setting(): # a random setting command, and what it does to 157's 24 bytes
    c = rng.choice((127, 140, 149, 125, 129, 135, 138, 120))
    if c in (127, 140, 149):
        x = rb(); i = {127: 1, 140: 2, 149: 20}[c]
        def f(s): s[i] = x
        return [c, x], f
    if c == 125: # (the readout speed: above 30 is taken as 30)
        x = rb(0, 40)
        def f(s): s[12] = min(x, 30)
        return [c, x], f
    if c == 129: # (time over threshold: 14 bits, ram_width+1 in the schematic's 13)
        a, b = rb(0, 70), rb(); v = (256 * a + b) & 0x3fff
        def f(s): s[4] = v & 255; s[5] = v >> 8
        return [c, a, b], f
    if c == 135: # (the serial delay: at most 1000)
        a, b = rb(0, 4), rb(); v = min(256 * a + b, 1000)
        def f(s): s[13] = v & 255; s[14] = v >> 8
        return [c, a, b], f
    if c == 138: # (the lock-in shift: 16 bits)
        a, b = rb(), rb()
        def f(s): s[17] = b; s[18] = a
        return [c, a, b], f
    a, b = rb(0, 9), rb(); v = 256 * a + b; v = 2047 if v > 2047 else max(v, 1) # 120: slow ADC samples, 1-2047
    def f(s): s[22] = (s[22] & 0xf8) | (v >> 8); s[23] = v & 255
    return [c, a, b], f

def restore(base): # the commands that put the fields setting() changes back to base's
    return [127, base[1], 140, base[2], 149, base[20], 125, base[12], 129, base[5], base[4], 135, base[14], base[13],
            138, base[18], base[17], 120, base[22] & 7, base[23]]

def settings(d): # 157: the 24 bytes, or None if the answer is short or its sum is wrong
    d.ser.write(bytes([157])); r = d.ser.read(26)
    return bytearray(r[:24]) if len(r) == 26 and (sum(r[:24]) & 0xffff) == r[24] | (r[25] << 8) else None

def commands(d, label, seconds):
    old = d.ser.timeout; d.ser.timeout = 1.0 # (put back at the end: the library's reads use its own)
    try: _commands(d, label, seconds)
    finally: d.ser.timeout = old

def _commands(d, label, seconds):
    base = settings(d)
    if base is None: check(False, f'{label}: no settings answer to start from'); return
    state = bytearray(base)
    nb = nbytes = nans = nerr = ncaught = 0; t0 = time.perf_counter()
    while time.perf_counter() - t0 < seconds and nerr < 10:
        out = []; want = []
        for i in range(rng.randint(1, 40)):
            if rng.random() < 0.1: out.append(157); want.append(bytes(state))
            else: b, f = setting(); out += b; f(state)
        out.append(157); want.append(bytes(state))
        drop = nb < ninject # (the self-test: a byte left out, as if the hat had lost it)
        if drop: del out[rng.randrange(len(out) - 1)]
        d.ser.write(bytes(out)); r = d.ser.read(26 * len(want))
        nb += 1; nbytes += len(out); nans += len(want)
        bad = []
        for k, w in enumerate(want):
            a = r[26 * k:26 * k + 26]
            if len(a) < 26: bad.append(f'answer {k}: {len(a)} of 26 bytes'); break
            if (sum(a[:24]) & 0xffff) != a[24] | (a[25] << 8): bad.append(f'answer {k}: wrong sum')
            elif bytes(a[:24]) != w:
                bad.append(f'answer {k}: bytes ' + ', '.join(f'{j}: {a[j]} not {w[j]}' for j in range(24) if a[j] != w[j]))
        if bad:
            if drop: ncaught += 1
            else: nerr += 1
            print(f'    batch {nb}: {"; ".join(bad)}\n      sent {out}', flush=True)
            time.sleep(0.05); d.ser.write(bytes([40] * 8)); time.sleep(0.05); d.ser.reset_input_buffer() # (back in step)
            s = settings(d)
            if s is None: print('      and no settings answer after it', flush=True); break
            state = s
    dt = time.perf_counter() - t0
    d.ser.write(bytes(restore(base)))
    end = settings(d)
    check(nerr == 0, f'{label}: {nb} batches in {dt:.0f} s, {nbytes} command bytes ({nbytes / dt / 1000:.1f} kB/s), '
                     f'{nans} settings answers ({26 * nans} bytes), errors {nerr}')
    if ninject: check(ncaught == min(ninject, nb), f'self-test: {min(ninject, nb)} batches sent with a byte left out, caught {ncaught}')
    if nerr + ncaught == 0: check(end == base, 'and the settings put back')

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

def ramps(d, label, seconds):
    n = touts = bad = badev = 0; t0 = time.perf_counter(); last = t0
    while time.perf_counter() - t0 < seconds:
        n += 1
        if not event(d): touts += 1; continue
        r = badsteps(d); bad += sum(r); badev += any(r)
        if any(r) and badev <= 3: print(f'    event {n}: bad steps per channel {r}', flush=True)
        if time.perf_counter() - last > 30: last = time.perf_counter(); print(f'    {n} events...', flush=True)
    dt = time.perf_counter() - t0
    nbytes = n * 4 * len(d.ydata[0])
    check(touts == 0 and bad == 0, f'{label}: {n} events in {dt:.0f} s ({n / dt:.0f}/s, {nbytes / 1e6:.1f} MB checked), '
                                   f'timed out {touts}, events with bad samples {badev} ({bad} bad steps)')

def temperature(d): # the FPGA's temperature sensor (119), 16 samples' mean code (it falls as the chip warms)
    d.ser.write(bytes([120, 0, 16])); time.sleep(0.01)
    d.ser.write(bytes([119])); r = d.ser.read(32)
    return np.mean([r[2 * i] | (r[2 * i + 1] << 8) for i in range(len(r) // 2)]) if len(r) == 32 else float('nan')

def session(fast): # a library session over the hat, or None
    d = H.Haasoscope() # (no serial port given)
    if not fast: d.autofastusb = False # (slow USB2 on the hat's serial port)
    with contextlib.redirect_stdout(io.StringIO()): ok = d.setup_connections() and d.init()
    if not ok: check(False, 'the library init failed (is the hat on the board, with firmware 35+?)')
    elif not (d.hatlink and d.dousb and d.dofastusb == fast):
        check(False, f'not commands over the hat in {"fast" if fast else "slow"} USB2'); ok = False
    if not ok:
        with contextlib.redirect_stdout(io.StringIO()): d.cleanup()
        return None
    return d

def done(d, ser): # the ADCs off, and nothing back over the serial port
    with contextlib.redirect_stdout(io.StringIO()): d.cleanup()
    if ser is not None:
        time.sleep(0.05); n = ser.in_waiting
        check(n == 0, f'nothing came back over the serial port ({n} bytes)')
        ser.reset_input_buffer()

def section(fast, ser):
    print('fast USB2:' if fast else 'slow USB2:', flush=True)
    d = session(fast)
    if d is None: return
    try:
        t1 = temperature(d)
        commands(d, 'commands in, with settings answers', secs)
    finally: done(d, ser)
    d = session(fast) # (a fresh start for the events: a lost command byte could have changed any setting)
    if d is None: return
    try:
        d.ser.write(bytes([131, 6, 0x50])); time.sleep(0.02) # the test pattern
        if d.dohighres: d.ser.write(bytes([143])); time.sleep(0.02) # averaging off: it smears the ramp's wraps
        ramps(d, 'events out', secs)
        quiet(d.toggledousb) # USB2 readout off: events come back as 153's answers, over the hat
        ramps(d, 'events as answers, with their checksum', secs / 2)
        quiet(d.toggledousb)
        if d.dohighres: d.ser.write(bytes([143])); time.sleep(0.02)
        d.ser.write(bytes([131, 6, 0x10])); time.sleep(0.02) # test pattern off
        t2 = temperature(d)
        print(f'  (temperature sensor code {t1:.0f} at the start, {t2:.0f} at the end: it falls as the chip warms)', flush=True)
        quiet(d.tellsamplesmax10adc)
    finally: done(d, ser)

print(f'random seed {seed}', flush=True)
ser = Serial(serport, 1500000, timeout=0.1, stopbits=2) if serport else None
try:
    section(True, ser)
    if 'fastonly' not in opts: section(False, ser)
finally:
    if ser is not None: ser.close()
print('all checks OK' if nfail == 0 else f'{nfail} checks FAILED')
sys.exit(1 if nfail else 0)
