"""Measure the timing margin of the ADC data capture in the FPGA.

usage: python adc_timing_check.py PORT [nevents] [--boards=N]

The FPGA samples each ADC's data on the same clock it sends to the ADC, so whether it samples them in their valid
window depends on the round trip: the clock out to the ADC, the ADC's output delay, the data back in. Static timing
analysis can't sign that off (see serial1.sdc), so this measures it. The MAX19506 can delay its data outputs in steps
of 1/16 of the sample period (register 0x03: DTIME, -3/16 to +3/16, and DLY_HALF_T, +8/16), 0.5 ns at 125 MHz. With
the ADCs' test pattern on (a ramp), each setting is tried, and every step of the ramp that isn't the ramp's step counts
as a bad sample. The settings with bad samples show where the data change, relative to the setting the library sets
up (0xB8: DTIME 0; the ADCs' power-on default, 0xB6, is DTIME -2/16, 1.0 ns earlier).

Passes if the library's setting and those from 1.5 ns earlier to 1.5 ns later show no bad samples on any channel (the
settings 2.0 ns earlier and later can't be made). Needs firmware 25+ (153). Only serial readout. Ends with the board
set up by the library. With --boards=N, a chain of N boards on the first board's serial port: the ADC settings go to
every board, and each board's margins are measured and checked (the others' clocks come through the chain).
"""
import os, sys, time, io, contextlib
import numpy as np
from serial import Serial
args = [a for a in sys.argv[1:] if not a.startswith('--')]
opts = dict((a[2:].split('=', 1) + ['1'])[:2] for a in sys.argv[1:] if a.startswith('--'))
port = args[0]; nev = int(args[1]) if len(args) > 1 else 3
nb = int(opts.get('boards', 1))
sw = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, sw); os.chdir(sw)
import libs.HaasoscopeLibQt as L
L.num_board = nb

def libinit():
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        d = L.Haasoscope(); d.serport = port; d.usbport = []
        d.openusbports = lambda: False # (no USB2)
        d.openfastusbports = lambda: False
        ok = d.setup_connections() and d.init()
        d.ser.close() # (not d.cleanup(), which would shut the ADCs down)
    return ok

if not libinit(): print('the library init failed'); sys.exit(1)
ser = Serial(port, 1500000, timeout=0.5, stopbits=2)
def cmd(*b): ser.write(bytes(b))
def readall():
    r = b''
    while True:
        c = ser.read(65536)
        if not c: return r
        r += c
want = None # the event's length once it's set (122): the serial line can lose bytes, and a 16-bit sum doesn't change
# when the bytes lost are zeros (each copy that comes short is asked for again)
def event(b=0):
    ser.reset_input_buffer(); cmd(100); time.sleep(0.3)
    for i in range(10): # (a quarter of the copies of a 32 KB event come back short here)
        cmd(153, b); r = readall()
        if len(r) > 2 and sum(r[:-2]) & 0xffff == r[-2] | r[-1] << 8 and (want is None or len(r) == want + 2): return r[:-2]
    return b''
vs = []
for b in range(nb):
    ser.reset_input_buffer(); cmd(53, b); cmd(147); v = ser.read(1); vs.append(v[0] if v else None)
if None in vs or min(vs) < 25: print('needs firmware 25+, the boards have', vs); sys.exit(1)
print('firmware version', vs[0] if nb == 1 else vs)
# (before firmware 38, with all 8192 samples sent, the RAM's last write of the acquisition landed on the event's first
# or second sample, which then held data one ADC clock after the event's last: those two aren't checked then)
skip = 2 if min(vs) < 38 else 0
cmd(53, nb - 1)

def badfraction(b=0): # per channel: the fraction of the ramp's steps that aren't its step (or its wrap)
    bad = np.zeros(4); tot = np.zeros(4)
    for e in range(nev):
        r = event(b); n = len(r) // 4
        if n < 300: continue
        for c in range(4):
            x = np.frombuffer(r[c * n + skip:(c + 1) * n], dtype=np.uint8).astype(int); s = np.diff(x)
            rises = s[s > -64]; v, k = np.unique(rises, return_counts=True); step = v[np.argmax(k)]
            bad[c] += np.sum((s != step) & (s != step - 256)); tot[c] += len(s)
    return None if tot.min() == 0 else bad / tot

cmd(122, 0, 0); time.sleep(0.01) # all 8192 samples
want = 4 * 8192
cmd(131, 6, 0x50); time.sleep(0.01) # test pattern on
DEFAULT, DEFREG = 0, 0xB8 # the library's setting (setupadcs): DTIME 0
dtime = {-3: 0b111, -2: 0b110, -1: 0b101, 0: 0b000, 1: 0b001, 2: 0b010, 3: 0b011}
rows = [(u, 0x80 | 0b111 << 3 | dtime[u]) for u in range(-3, 4)] # (DCLKTIME -3/16: allowed with every DTIME)
rows += [(u + 8, 0x80 | 1 << 6 | 0b111 << 3 | dtime[u]) for u in range(-3, 4)] # DLY_HALF_T: +8/16
assert (DEFAULT, DEFREG) in rows
founds = [{} for b in range(nb)]
print('data delay vs setting   reg 0x03   ' + ('bad samples per channel' if nb == 1 else '   '.join(f'board {b}: bad samples per channel' for b in range(nb))))
for u, reg in rows:
    cmd(131, 3, reg); time.sleep(0.02) # (to every board)
    rel = (u - DEFAULT + 8) % 16 - 8 # (relative to the library's setting, -8/16 to +7/16 of a period)
    cols = []
    for b in range(nb):
        f = badfraction(b); founds[b][rel] = f
        cols.append('no event' + ' ' * 22 if f is None else '  '.join(f'{x:6.1%}' if x == 0 or x >= 0.001 else ' <0.1%' for x in f))
    print(f'  {rel * 0.5:+5.1f} ns ({rel:+d}/16)     0x{reg:02x}     ' + '     '.join(cols) + ('   (the library\'s setting)' if reg == DEFREG else ''), flush=True)

cmd(131, 3, DEFREG); time.sleep(0.01) # back to the library's setting
cmd(131, 6, 0x10); time.sleep(0.01) # test pattern off
ser.close()

nfail = 0
def check(ok, text):
    global nfail
    nfail += not ok
    print(('  OK    ' if ok else '  FAIL  ') + text, flush=True)
clean = lambda f: f is not None and f.max() == 0
for b, found in enumerate(founds):
  if nb > 1: print(f'board {b}:')
  fdefault = found[0]
  bad = sorted(r for r, f in found.items() if f is not None and f.max() > 0)
  unmeasured = sorted(r for r, f in found.items() if f is None)
  if unmeasured: print('no events (not measured) with the data delayed by', ', '.join(f'{r * 0.5:+.1f} ns' for r in unmeasured))
  untested = [r for r in range(-8, 8) if r not in found]
  print('bad samples with the data delayed by', ', '.join(f'{r * 0.5:+.1f} ns' for r in bad) if bad else 'no setting', '(untested: ' + ' and '.join(f'{r * 0.5:+.1f} ns' for r in untested) + ')')
  # Delaying the data by X makes the sample point land where they change: they normally settle X before it (setup).
  # Advancing them by X lands it on the next change: that starts X after the sample point (hold).
  late = min([r for r in bad if r > 0], default=None); early = max([r for r in bad if r < 0], default=None)
  okrel = [r for r, f in found.items() if clean(f)]
  if late is not None:
      lo = max([r for r in okrel if r < late], default=0)
      print(f'setup margin: the data settle {lo * 0.5:.1f}-{late * 0.5:.1f} ns before the sample point')
  else: print(f'setup margin: the data settle more than {max(okrel, default=0) * 0.5:.1f} ns before the sample point')
  if early is not None:
      hi = min([r for r in okrel if r > early], default=0)
      print(f'hold margin: they start to change {-hi * 0.5:.1f}-{-early * 0.5:.1f} ns after it')
  else: print(f'hold margin: they start to change more than {-min(okrel, default=0) * 0.5:.1f} ns after it')
  check(clean(fdefault), "no bad samples at the library's setting")
  near = [found.get(r) for r in (-3, -2, -1, 1, 2, 3)]
  check(all(clean(f) for f in near), 'none from 1.5 ns earlier to 1.5 ns later' + (' (some not measured: no events)' if any(f is None for f in near) else ''))

libinit()
ser = Serial(port, 1500000, timeout=0.5, stopbits=2); cmd(136, 2, 0x20, 0x13, 0xff, 0, 200); time.sleep(0.05); ser.close() # the ADCs off (as the library's cleanup leaves them)
print('all checks OK' if nfail == 0 else f'{nfail} checks FAILED')
sys.exit(1 if nfail else 0)
