"""Check that the library's startup (init) puts the board's own chips in order, whatever state they were left in.

usage: python init_check.py PORT [--boards=N]

The ADCs' registers and the I2C port expanders' settings survive a reflash of the FPGA and a restart of the software,
so a stray write (from a garbled command) used to last until the board's power was cycled. This puts them into two
states seen on a real board: the ADCs powered down with their outputs held high (every sample 255), and the second
port expander (0x21) switched to its other register layout (BANK=1: the LEDs stop updating). Then:
- a plain init leaves the board working: the ADCs' test pattern is a ramp on every channel, the LEDs update, and both
  expanders' IOCON is 0 (at 0x0a, and 0x05 is 0 too);
- an init whose first reset is skipped finds the bad chips in its check, resets them and sets them up again.
Needs firmware 27+. Only serial readout: USB2 ports are not opened. Ends with the board set up by the library.
With --boards=N, a chain of N boards on the first board's serial port: the bad state is put on every board (the ADC
and I2C writes go to all of them), each board is checked, the check must name every board's bad chips, and the time
the library's init takes is shown.
"""
import os, sys, time, io, contextlib
import numpy as np
from serial import Serial
args = [a for a in sys.argv[1:] if not a.startswith('--')]
opts = dict((a[2:].split('=', 1) + ['1'])[:2] for a in sys.argv[1:] if a.startswith('--'))
port = args[0]; nb = int(opts.get('boards', 1))
sw = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, sw); os.chdir(sw)
import libs.HaasoscopeLibQt as L

nfail = 0
def check(ok, text):
    global nfail
    nfail += not ok
    print(('  OK    ' if ok else '  FAIL  ') + text, flush=True)

ser = None
def opn():
    global ser
    ser = Serial(port, 1500000, timeout=0.5, stopbits=2)
    time.sleep(0.1); cmd(100); time.sleep(0.3); drain() # (completes anything half-sent)
    cmd(0); cmd(20 + nb - 1); cmd(30); drain() # IDs 0 to nb-1, which one is last, and board 0 active
def cmd(*b): ser.write(bytes(b))
def drain():
    time.sleep(0.05); ser.reset_input_buffer()
def readall():
    r = b''
    while True:
        c = ser.read(65536)
        if not c: return r
        r += c
def ask(*b):
    ser.reset_input_buffer(); cmd(*b); return ser.read(1)
def i2cread(chip, reg, b=0): # 146 sends back the byte its previous read got (the read itself takes a while): ask twice
    cmd(53, b) # (board b active: its answer comes back through the boards before it)
    ask(146, chip, reg, b); time.sleep(0.005); r = ask(146, chip, reg, b); return r[0] if r else None
evlen = None # the length of the last whole event read (see event)
def event(b=0):
    ser.reset_input_buffer(); cmd(100); time.sleep(0.3)
    # Checksummed readout (153), asked for again (the board sends the same event until it's primed again; channel 0's
    # sample 0 can differ on the first) until a copy is whole: the serial line can lose bytes (here a quarter of the
    # copies of a 32 KB event), and a 16-bit sum doesn't change when the bytes lost are zeros, as in a signal clipped at
    # code 0 (the ADC's top). So a copy with a good sum is taken if it's as long as the last event, or once two agree.
    global evlen
    copies = []; empty = 0
    for i in range(10):
        cmd(153, b); r = readall()
        if not r:
            empty += 1
            if empty == 3: break # (no event: no trigger came)
        elif len(r) > 2 and sum(r[:-2]) & 0xffff == r[-2] | r[-1] << 8:
            r = r[:-2]
            if len(r) == evlen or any(len(c) == len(r) and c[1:] == r[1:] for c in copies): evlen = len(r); return r
            copies.append(r)
    return b''
def ramp(x): # rises by the same step nearly every sample, and wraps around
    x = np.frombuffer(x[1:], dtype=np.uint8).astype(int); steps = np.diff(x); rises = steps[steps > -64]
    if len(rises) == 0 or len(rises) == len(steps): return False
    values, counts = np.unique(rises, return_counts=True); step = values[np.argmax(counts)]
    return bool(step > 0 and np.mean(rises == step) >= 0.9)

def corrupt():
    opn()
    cmd(131, 0x02, 0x0c); time.sleep(0.01) # ADC digital outputs held high while powered down
    cmd(131, 0x00, 0x00); time.sleep(0.01) # ADC complete power-down
    cmd(136, 2, 0x21, 0x0a, 0xfe, 0, 200); time.sleep(0.02) # expander 0x21's IOCON: BANK=1 (and more)
    time.sleep(0.4) # (the LED updates now land in the wrong registers)
    cmd(131, 6, 0x50); time.sleep(0.02)
    stuck = []
    for b in range(nb): r = event(b); stuck.append(len(r) > 0 and all(v == 255 for v in r[1:]))
    cmd(131, 6, 0x10); time.sleep(0.02)
    iocon = [i2cread(0x21, 0x05, b) for b in range(nb)] # (where IOCON is in BANK=1)
    ser.close()
    return stuck, iocon

def libinit(skipfirst):
    calls = [0]
    orig = L.Haasoscope.resetchips
    def resetchips(self):
        calls[0] += 1
        if not (skipfirst and calls[0] == 1): orig(self)
    L.Haasoscope.resetchips = resetchips
    out = io.StringIO()
    L.num_board = nb
    try:
        with contextlib.redirect_stdout(out):
            d = L.Haasoscope(); d.serport = port; d.usbport = []
            d.openusbports = lambda: False # (no USB2)
            d.openfastusbports = lambda: False
            t0 = time.perf_counter()
            ok = d.setup_connections() and d.init()
            dt = time.perf_counter() - t0
            d.ser.close() # (not d.cleanup(), which would shut the ADCs down)
    finally:
        L.Haasoscope.resetchips = orig
    return ok, calls[0], out.getvalue(), dt

def working(): # for each board: its channels' test pattern a ramp?, the LED values seen, its expanders' IOCON
    opn()
    cmd(131, 6, 0x50); time.sleep(0.02)
    out = []
    for b in range(nb):
        r = event(b); n = len(r) // 4
        out.append([[ramp(r[c * n:(c + 1) * n]) for c in range(4)] if n else []])
    cmd(131, 6, 0x10); time.sleep(0.02)
    for b in range(nb):
        seen = set()
        for i in range(12):
            seen.add(i2cread(0x21, 0x14, b)); time.sleep(0.1)
        out[b] += [seen - {None}, [(i2cread(chip, 0x0a, b), i2cread(chip, 0x05, b)) for chip in (0x20, 0x21)]]
    ser.close()
    return out

opn(); vs = []
for b in range(nb): cmd(53, b); v = ask(147); vs.append(v[0] if v else None)
ser.close()
if None in vs: print('a board does not answer: firmware versions', vs); sys.exit(1)
if min(vs) < 27: print('needs firmware 27+, the boards have', vs); sys.exit(1)
print('firmware version', vs[0] if nb == 1 else vs)
on = lambda b: f'board {b}: ' if nb > 1 else ''

for skipfirst in (False, True):
    print('init after a stray write' + (', with its first reset skipped:' if skipfirst else ':'))
    stuck, iocon = corrupt()
    for b in range(nb):
        check(stuck[b] and iocon[b] is not None and iocon[b] & 0x80, f'{on(b)}set up the bad state: ADC samples all 255 ({stuck[b]}), expander 0x21 IOCON 0x{iocon[b] or 0:02x} (BANK=1)')
    ok, ncalls, out, dt = libinit(skipfirst)
    found = [l for l in out.splitlines() if l.startswith('not as set up') or l.startswith('WARNING')]
    check(ok, f'init returned OK ({dt:.2f} s{" for %d boards" % nb if nb > 1 else ""})')
    if skipfirst:
        named = lambda b: (f'board {b} ADC channel' in found[0] and f'board {b} port expander 0x21' in found[0]) if found else False
        check(len(found) == 1 and found[0].startswith('not as set up') and all(named(b) for b in range(nb)) and ncalls == 2,
              f'its check found the stuck ADCs and expander 0x21{" on every board" if nb > 1 else ""}, and set them up again: ' + (found[0][:110] + '...' if found else 'nothing found'))
    else:
        check(not found, 'nothing left for its check to find' + (': ' + found[0][:100] if found else ''))
    for b, (chans, leds, iocon) in enumerate(working()):
        check(chans == [True] * 4, f'{on(b)}afterwards the test pattern is a ramp on all 4 channels: {chans}')
        check(len(leds) >= 2, f'{on(b)}afterwards the LEDs update: ' + ' '.join(f'{x:08b}' for x in sorted(leds)))
        check(all(x == (0, 0) for x in iocon), f'{on(b)}afterwards IOCON (and 0x05) of expanders 0x20, 0x21: {iocon}')

opn(); cmd(136, 2, 0x20, 0x13, 0xff, 0, 200); time.sleep(0.05); ser.close() # the ADCs off (as the library's cleanup leaves them)
print('all checks OK' if nfail == 0 else f'{nfail} checks FAILED')
sys.exit(1 if nfail else 0)
