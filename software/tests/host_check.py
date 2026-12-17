"""Checks of the library's own logic, with no board: a fake serial port takes the commands and gives canned answers.

usage: python host_check.py

  badadcs   the ADC check at startup puts the downsampling back as it was (it set it to 0 for its test event).
  period    the time between samples a channel's data has, with oversampling and sinc resampling.
  ttt       the time over threshold (129) is at most 8191 samples (8192 are allowed with all samples), so it can't
            overflow into its flag bit.
  dac       the offset level stays within the DAC's 0-8191.
  settings  (firmware 32+) the settings readback (157) is read and checked: no complaints when it matches what init
            sent, one for a setting that doesn't, and none from a board that doesn't answer properly is taken as good.
  lockin    (firmware 32+) the lock-in results are used only when their checksum is right.
  wait      how long the host waits for an event: firmware 32+ stops waiting at any command, so no extra wait.
  exit      a startup that quits because a board doesn't send its unique ID turns the ADCs off first (they were left on).
  rates     before firmware 32, with the rolling trigger off, the trigger rates aren't read (the board ignores commands
            while it waits for a trigger), and old numbers aren't shown as new.
"""
import os, sys, io, contextlib
import numpy as np
sw = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, sw); os.chdir(sw)
import libs.HaasoscopeLibQt as L
L.time.sleep = lambda s: None # (no board to wait for)

class FakeSer:
    # Remembers what was written; answers a command with the bytes set for it in self.answers (a function of the command)
    def __init__(self): self.written = []; self.timeout = 0.1; self.buf = bytearray(); self.answers = {}
    def write(self, b):
        b = bytes(b); self.written.append(b)
        if b[:1] and b[0] in self.answers: self.buf += self.answers[b[0]]()
    def read(self, n):
        r = bytes(self.buf[:n]); del self.buf[:n]; return r
    def reset_input_buffer(self): self.buf.clear()
    def sent(self): return b''.join(self.written)

nfail = 0
def check(ok, text):
    global nfail
    nfail += not ok
    print(('  OK    ' if ok else '  FAIL  ') + text)

def scope(fw=30):
    with contextlib.redirect_stdout(io.StringIO()): d = L.Haasoscope()
    d.ser = FakeSer(); d.minfirmwareversion = fw; d.maxdownsample = 15
    return d

print('badadcs:')
d = scope(); d.downsample = 3
ns = d.num_samples
ev = bytes(np.concatenate([(np.arange(ns) * 3) % 256 for c in range(4)]).astype(np.uint8)) # a clean ramp on each ADC
d.read_serial_checked = lambda b: (ev, b'')
with contextlib.redirect_stdout(io.StringIO()): d.badadcs()
wr = d.ser.written # (the library writes a command and its argument separately)
ds = [wr[i + 1][0] for i in range(len(wr) - 1) if wr[i] == bytes([124])]
check(d.downsample == 3 and ds[-1:] == [3], f'downsample {d.downsample} afterwards, last 124 sent {ds[-1:]} (expect 3, [3])')

print('period:')
d = scope(); d.downsample = 2; d.sincresample = 0
base = d.sampleperiod_us(0)
check(abs(base - 4 / d.clkrate) < 1e-12, f'downsample 2: {base * 1000:.3f} ns (expect {4000 / d.clkrate:.3f})')
d.dooversample[0] = 1; d.dooversample[1] = 9; d.dooversample[2] = 0; d.sincresample = 4
p = [d.sampleperiod_us(c) / base for c in range(3)]
check(np.allclose(p, [1 / 8, 1 / 16, 1 / 4]), f'oversampled, over-oversampled, plain, with 4x resampling: {p} of it (expect 1/8, 1/16, 1/4)')

print('ttt:')
d = scope(); d.num_samples = 8192
with contextlib.redirect_stdout(io.StringIO()): d.settriggertime(8192)
w = [x for x in d.ser.written if x[:1] == bytes([129])]
sent = (d.ser.written[-2][0] << 8) | d.ser.written[-1][0] if w else None
check(sent == 8191 + 8192, f'129 for 8192 samples: {sent} sent (expect {8191 + 8192}: 8191, with the flag bit)')

print('dac:')
d = scope(); d.selectedchannel = 0; d.gain[0] = 1
with contextlib.redirect_stdout(io.StringIO()):
    d.chanlevel[0] = 8150; d.adjustvertical(False, 10); hi = d.chanlevel[0]
    d.chanlevel[0] = 30; d.adjustvertical(True, 10); lo = d.chanlevel[0]
check((hi, lo) == (8191, 0), f'levels pushed past the ends stop at {hi} and {lo} (expect 8191 and 0)')

print('settings:')
def encode(s): # what a board sends for 157 (as the firmware lays it out: see commands.md)
    flags = (s['highres'] << 7 | s['useexttrig'] << 6 | s['noselftrig'] << 5 | s['autorearm'] << 4 | s['usb'] << 3
             | s['fastusb'] << 2 | s['checkfastusb'] << 1 | s['rolling'])
    r = [s['id'], s['trigthresh'], s['trigthreshtwo'], s['trigchannels'] << 4 | s['triggertype'],
         s['triggertot'] & 255, s['triggertot'] >> 8, s['triggerpoint'] & 255, s['triggerpoint'] >> 8,
         s['samplessent'] & 255, s['samplessent'] >> 8, s['downsample'], s['sendincrement'] << 4 | s['blockstosend'],
         s['clockbitstowait'], s['serialdelay'] & 255, s['serialdelay'] >> 8, flags, s['gain'] << 4 | s['oversamp'],
         s['lockinshift'] & 255, s['lockinshift'] >> 8, s['exttrigdelay'] << 3 | s['samechancoin'] << 2 | s['coincidences'],
         s['holdtime'], s['chanforscreen'], 1 << 6 | s['clkwatchtest'] << 3 | s['slowadcsamples'] >> 8, s['slowadcsamples'] & 255]
    t = sum(r) & 0xffff
    return bytes(r + [t & 255, t >> 8])
d = scope(32); d.dohighres = True; d.serialdelaytimerwait = 0
board = d.expectedsettings(0)
d.ser.answers[157] = lambda: encode(board)
with contextlib.redirect_stdout(io.StringIO()): bad = d.badsettings()
check(bad == [], f'a board with the settings sent: {bad} (expect none)')
board = dict(d.expectedsettings(0), trigthresh=0x12)
with contextlib.redirect_stdout(io.StringIO()): bad = d.badsettings()
check(len(bad) == 1 and 'trigthresh' in bad[0], f'a board with another threshold: {bad}')
d.ser.answers[157] = lambda: encode(d.expectedsettings(0))[:-1] + b'\0' # (a wrong sum, twice)
with contextlib.redirect_stdout(io.StringIO()): bad = d.badsettings()
check(len(bad) == 1 and "didn't send" in bad[0], f'a board whose answer has a wrong sum: {bad}')
d = scope(31); d.ser.answers[157] = lambda: b''
check(d.badsettings() == [] and not d.ser.written, 'firmware 31: no 157 sent, nothing to complain about')

print('lockin:')
def lockinbytes(r1, r2, m2, m3, good=True):
    b = b''.join(int(x & 0xffffffff).to_bytes(4, 'little') for x in (r1, r2, m2, m3))
    t = (sum(b) + (0 if good else 1)) & 0xffff
    return b + bytes([t & 255, t >> 8])
for good in (True, False):
    d = scope(32); d.lockinanalyzedataboard = 0; d.numtoshift = 10; d.lockinamp = None; d.debuglockin = False
    d.ser.buf += lockinbytes(-500000, 300000, 120, 130, good)
    with contextlib.redirect_stdout(io.StringIO()): d.getlockindata(0)
    used = d.lockinamp is not None
    check(used == good, f'lock-in bytes with a {"right" if good else "wrong"} sum: {"used" if used else "not used"}')

print('wait:')
d = scope(32); d.rollingtrigger = False; d.requesttime = 0
w32 = d.boardwaitlimit(); d.minfirmwareversion = 30; w30 = d.boardwaitlimit()
check(w32 < 0.5 and w30 > 2, f'busy time after an unanswered request, Normal mode: {w32:.2f} s (firmware 32), {w30:.2f} s (30)')

print('exit:')
d = scope(30); calls = []
d.shutdownadcs = lambda: calls.append('off')
try:
    with contextlib.redirect_stdout(io.StringIO()): d.getIDs()
    code = None
except SystemExit as e: code = e.code
check(code == -4 and calls == ['off'], f'no unique ID: exit code {code}, ADCs turned off first: {calls == ["off"]}')

print('rates:')
for fw, rolling, wantread in ((30, False, False), (30, True, True), (32, False, True)):
    d = scope(fw); d.rollingtrigger = rolling; d.dotriggercounter = 1; d.mymod = 5; d.trigratecounter = [123]
    d.ser.answers[151] = lambda: bytes([7, 0, 0, 0])
    with contextlib.redirect_stdout(io.StringIO()): text = d.chantext()
    read = bytes([151]) in d.ser.written
    shown = 'Trigger rates per board' in text
    check(read == wantread and shown == wantread,
          f'firmware {fw}, rolling {rolling}: counters {"read" if read else "not read"}, rates {"shown" if shown else "not shown"}')

print('all checks OK' if nfail == 0 else f'{nfail} checks FAILED')
sys.exit(1 if nfail else 0)
