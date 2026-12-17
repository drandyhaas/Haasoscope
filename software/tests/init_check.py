"""Check that the library's startup (init) puts the board's own chips in order, whatever state they were left in.

usage: python init_check.py PORT

The ADCs' registers and the I2C port expanders' settings survive a reflash of the FPGA and a restart of the software,
so a stray write (from a garbled command) used to last until the board's power was cycled. This puts them into two
states seen on a real board: the ADCs powered down with their outputs held high (every sample 255), and the second
port expander (0x21) switched to its other register layout (BANK=1: the LEDs stop updating). Then:
- a plain init leaves the board working: the ADCs' test pattern is a ramp on every channel, the LEDs update, and both
  expanders' IOCON is 0 (at 0x0a, and 0x05 is 0 too);
- an init whose first reset is skipped finds the bad chips in its check, resets them and sets them up again.
Needs firmware 27+. Only serial readout: USB2 ports are not opened. Ends with the board set up by the library.
"""
import os, sys, time, io, contextlib
import numpy as np
from serial import Serial
port = sys.argv[1]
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
    cmd(0); cmd(20); cmd(30); drain() # ID 0, the last board, and active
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
def i2cread(chip, reg): # 146 sends back the byte its previous read got (the read itself takes a while): ask twice
    ask(146, chip, reg, 200); time.sleep(0.005); r = ask(146, chip, reg, 200); return r[0] if r else None
def event():
    ser.reset_input_buffer(); cmd(100); time.sleep(0.3)
    for i in range(5):
        cmd(153, 0); r = readall()
        if len(r) > 2 and sum(r[:-2]) & 0xffff == r[-2] | r[-1] << 8: return r[:-2]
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
    cmd(131, 6, 0x50); time.sleep(0.02); r = event(); cmd(131, 6, 0x10); time.sleep(0.02)
    stuck = len(r) > 0 and all(v == 255 for v in r[1:])
    iocon = i2cread(0x21, 0x05) # (where IOCON is in BANK=1)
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
    try:
        with contextlib.redirect_stdout(out):
            d = L.Haasoscope(); d.serport = port; d.usbport = []
            d.openusbports = lambda: False # (no USB2)
            d.openfastusbports = lambda: False
            ok = d.setup_connections() and d.init()
            d.ser.close() # (not d.cleanup(), which would shut the ADCs down)
    finally:
        L.Haasoscope.resetchips = orig
    return ok, calls[0], out.getvalue()

def working():
    opn()
    cmd(131, 6, 0x50); time.sleep(0.02); r = event(); cmd(131, 6, 0x10); time.sleep(0.02)
    n = len(r) // 4
    chans = [ramp(r[c * n:(c + 1) * n]) for c in range(4)] if n else []
    seen = set()
    for i in range(12):
        seen.add(i2cread(0x21, 0x14)); time.sleep(0.1)
    iocon = [(i2cread(chip, 0x0a), i2cread(chip, 0x05)) for chip in (0x20, 0x21)]
    ser.close()
    return chans, seen - {None}, iocon

opn(); v = ask(147); ser.close()
if not v: print('the board does not answer'); sys.exit(1)
if v[0] < 27: print('needs firmware 27+, the board has', v[0]); sys.exit(1)
print('firmware version', v[0])

for skipfirst in (False, True):
    print('init after a stray write' + (', with its first reset skipped:' if skipfirst else ':'))
    stuck, iocon = corrupt()
    check(stuck and iocon is not None and iocon & 0x80, f'set up the bad state: ADC samples all 255 ({stuck}), expander 0x21 IOCON 0x{iocon or 0:02x} (BANK=1)')
    ok, ncalls, out = libinit(skipfirst)
    found = [l for l in out.splitlines() if l.startswith('not as set up') or l.startswith('WARNING')]
    check(ok, 'init returned OK')
    if skipfirst:
        check(len(found) == 1 and found[0].startswith('not as set up') and 'ADC channel' in found[0] and '0x21' in found[0] and ncalls == 2,
              'its check found the stuck ADCs and expander 0x21, and set them up again: ' + (found[0][:110] + '...' if found else 'nothing found'))
    else:
        check(not found, 'nothing left for its check to find' + (': ' + found[0][:100] if found else ''))
    chans, leds, iocon = working()
    check(chans == [True] * 4, f'afterwards the test pattern is a ramp on all 4 channels: {chans}')
    check(len(leds) >= 2, 'afterwards the LEDs update: ' + ' '.join(f'{x:08b}' for x in sorted(leds)))
    check(all(x == (0, 0) for x in iocon), f'afterwards IOCON (and 0x05) of expanders 0x20, 0x21: {iocon}')

opn(); cmd(136, 2, 0x20, 0x13, 0xff, 0, 200); time.sleep(0.05); ser.close() # the ADCs off (as the library's cleanup leaves them)
print('all checks OK' if nfail == 0 else f'{nfail} checks FAILED')
sys.exit(1 if nfail else 0)
