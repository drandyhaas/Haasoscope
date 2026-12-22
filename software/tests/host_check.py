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
  old firmware  (v8 boards' firmware 5, and v9 boards' before 32) the trigger time's flag bit is just above the board's
            sample bits (4096 samples before firmware 18); the lock-in sums are divided by the samples they cover;
            no more samples are used than the board records; commands it doesn't have aren't sent (an argument would
            become a command); I2C reads make the board active the way it knows (30+board before 17); before 27 I2C
            writes go twice, and the gain port is read back and set again if a switch was lost; before 25 each serial
            event is read twice and used when two copies agree (it's dropped if none do), and before 26 channel 0's
            stale sample 0 is replaced; before 37, with averaging on and downsampling, every channel's sample 0 (a
            partial sum when the trigger came at once) is replaced; before 32 a command waits while a board may be waiting for a trigger (a
            request doesn't); before 20 the modes a run changes are noted, and turned back at the next startup if it
            crashed and the board wasn't power cycled (a warning if it can't tell); and a board that doesn't answer
            its version at startup is asked again, once its hat's port is read and it has stopped waiting.
  usb2      which USB2 mode the library picks: fast when a hat can do it, else slow on the hat's serial port (not on a
            HaasoscopePro's FT232H), none when there's no hat; ports set by hand are used as they are; and going from
            fast to slow releases the fast connections and takes the hats' serial ports; (firmware 35+) commands go
            over the hat when the board answers there, and no serial port is opened, but not when a serial port is
            given by hand or the board doesn't answer there.
  hatlink   (firmware 35+) commands over the USB2 hats (libs/hatlink.py), with a fake chain of boards, each with its
            hat, that takes commands as the firmware does (from its hat, or from the board before it, passing them
            on): the boards' order is found from their hats whatever IDs they had; settings go in through board 0's
            hat and reach every board; what a board answers goes in through its own hat (the selected board's, or
            the one an event or i2c read is for), and its answer comes back there, after the settings sent before
            it; a flash erase reaches only the selected board; nothing goes to a board's serial port.
  update    (firmware 34+) firmware updates over serial (libs/firmwareupdate.py), with a fake chain of boards that
            follows the firmware's commands 160-164: the image is written in the order the board's factory image
            shows, read back, booted, and kept for power-ups (the marker) only once it runs; words lost on the way are
            written again, a wrong one makes it erase and start again; an image that doesn't load, a file that
            isn't an image, firmware before 34 and a cancel all stop it with the marker clear; going back to the
            factory image; and the library's flags match the rebooted boards.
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
    def close(self): pass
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

print('adc setup:')
d = scope(31)
with contextlib.redirect_stdout(io.StringIO()): d.resetchips(); d.setupadcs()
s = d.ser.sent()
check(bytes([131, 3, 0xb8]) in s and s.find(bytes([131, 3, 0xb8])) > s.find(bytes([131, 10, 0x5a])) >= 0,
      "the ADCs' data timing set to 0xb8 (DTIME 0), after their reset")
d = scope(30)
with contextlib.redirect_stdout(io.StringIO()): d.resetchips(); d.setupadcs()
check(bytes([131, 3, 0xb8]) not in d.ser.sent(), "before firmware 31 the ADCs' data timing stays at its default")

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

print('old firmware:')
L.Haasoscope.statefile = os.path.join(os.path.dirname(os.path.abspath(__file__)), '_boardstate_test.json') # (not the user's)
if os.path.exists(L.Haasoscope.statefile): os.remove(L.Haasoscope.statefile)
def sent129(d): # the trigger time sent last with 129
    w = d.ser.written; i = max(i for i in range(len(w)) if w[i] == bytes([129]))
    return (w[i + 1][0] << 8) | w[i + 2][0]
for fw, want in ((5, 10 + 4096), (17, 10 + 4096), (18, 10 + 8192)):
    d = scope(fw)
    with contextlib.redirect_stdout(io.StringIO()): d.settriggertime(10)
    check(sent129(d) == want, f'firmware {fw}: trigger time 10 sent as {sent129(d)} (expect {want}: the flag bit above its {d.boardramwidth()} bits)')
d = scope(5); d.setnumsamples(4096)
with contextlib.redirect_stdout(io.StringIO()): d.settriggertime(4096)
check(sent129(d) == 4095 + 4096, f'firmware 5, all 4096 samples: {sent129(d)} sent (expect {4095 + 4096})')

for fw, n in ((5, 4096), (26, 4096), (27, 8192)): # the samples the lock-in sums are over, less the shift at each end
    d = scope(fw); d.lockinanalyzedataboard = 0; d.numtoshift = 10; d.debuglockin = False; d.dousb = False
    d.ser.buf += lockinbytes(-500000, 300000, 120, 130)[:16]
    with contextlib.redirect_stdout(io.StringIO()): d.getlockindata(0)
    want = np.hypot(-500000, 300000) / (n - 2 * 10 - 1)
    check(abs(d.lockinamp - want) < 1e-9 * want, f'firmware {fw}: lock-in amplitude {d.lockinamp:.3f} (expect {want:.3f}, from {n - 21} samples)')

for fw, want in ((5, 4096), (17, 4096), (18, 8192)):
    d = scope(fw); d.setnumsamples(8192)
    with contextlib.redirect_stdout(io.StringIO()): d.oldfirmwaresetup()
    check(d.num_samples == want and d.num_bytes == 4 * want and len(d.xdata) == want,
          f'firmware {fw}, 8192 samples asked for: {d.num_samples} used (expect {want})')

d = scope(5); d.noselftrig = False
with contextlib.redirect_stdout(io.StringIO()):
    d.set_ext_trig_delay(12); d.donoselftrig(); d.toggle_clk_last(); d.toggle_allow_same_chan_coin()
check(d.ser.written == [] and not d.noselftrig, f'firmware 5: 56, 57, 54 and 150 not sent (sent {d.ser.sent()})')
d = scope(19)
with contextlib.redirect_stdout(io.StringIO()): d.set_ext_trig_delay(12)
check(d.ser.sent() == bytes([56, 12]), f'firmware 19: the external trigger delay sent ({d.ser.sent()})')

d = scope(5); d.ser.answers[146] = lambda: bytes([0x5a])
v = d.readi2c(0x20, 0x00, 1)
check(v == 0x5a and bytes([31]) in d.ser.written and 53 not in d.ser.sent(),
      f'firmware 5: an I2C read makes board 1 active with 31, not 53 (read {v})')

for fw, n in ((26, 2), (27, 1)):
    d = scope(fw); d.sendi2c("20 12 ff")
    check(d.ser.written.count(bytes([136])) == n, f'firmware {fw}: an I2C write sent {d.ser.written.count(bytes([136]))} times (expect {n})')

for got, fix in ((0x30, False), (0x31, True), (None, True)): # (all gains low, no oversampling: 0x30)
    d = scope(5)
    if got is not None: d.ser.answers[146] = lambda: bytes([got])
    with contextlib.redirect_stdout(io.StringIO()): d.checkgainport(0)
    wrote = bytes([136, 2, 0x20, 0x12, 0x30]) in d.ser.sent()
    check(wrote == fix, f'firmware 5: gain port read back as {got}: {"set again" if wrote else "left"} (expect {"set again" if fix else "left"})')

class Copies(FakeSer): # a board that sends the copies of an event in turn, one for each request (10, 51 or 153)
    def __init__(self, copies):
        super().__init__(); self.copies = list(copies)
        for r in (10, 51, 153): self.answers[r] = lambda: self.copies.pop(0) if self.copies else b''
def event(n, seed, first=0):
    e = bytearray(np.random.default_rng(seed).integers(0, 256, n, dtype=np.uint8)); e[0] = first; return bytes(e)
def readevent(copies, autorearm=False, fw=5, highres=False, ds=2, ns=512):
    d = scope(fw); d.setnumsamples(ns); d.ser = Copies(copies); d.autorearm = autorearm; d.dousb = False; d.timedout = False
    d.dohighres = highres; d.downsample = ds
    with contextlib.redirect_stdout(io.StringIO()): d.getdata(0)
    return d
good = event(2048, 1, 7)
bad = bytearray(good); bad[1000] ^= 4; bad = bytes(bad)
d = readevent([good, event(2048, 1, 9)])
check(not d.timedout and d.ser.written.count(bytes([10])) == 2 and bytes(d.ydata[1].view(np.uint8)) == good[512:1024],
      f'firmware 5: each event read twice, and used when the copies agree ({d.ser.written.count(bytes([10]))} requests)')
check(int(d.ydata[0][0]) == int(d.ydata[0][1]), "  and channel 0's stale sample 0 replaced by its sample 1")
d = readevent([good, bad, event(2048, 1, 9)])
check(not d.timedout and d.ser.written.count(bytes([10])) == 3 and d.nretries == 1,
      f'  a garbled copy: asked a third time, and the two that agree used ({d.ser.written.count(bytes([10]))} requests)')
d = readevent([good[:2000], good, good])
check(not d.timedout and d.ser.written.count(bytes([10])) == 3 and bytes(d.ydata[1].view(np.uint8)) == good[512:1024],
      f'  the first copy short (bytes lost): asked again, and the two that agree used ({d.ser.written.count(bytes([10]))} requests)')
d = readevent([b'', good, good])
check(d.timedout and d.ser.written.count(bytes([10])) == 1, '  no bytes at all (no trigger yet): not asked again')
d = readevent([good] + [event(2048, s) for s in range(2, 9)])
check(d.timedout, '  no two copies agree: the event is dropped')
d = readevent([bad, good], autorearm=True)
check(not d.timedout and d.ser.written.count(bytes([10])) == 1, '  with autorearm (a request would wait for a new event): read once')
t = sum(good) & 0xffff
d = readevent([good + bytes([t & 255, t >> 8])], fw=26)
check(d.ser.written == [bytes([153, 0])] and bytes(d.ydata[0][:1].view(np.uint8)) == good[:1],
      '  firmware 26 (a checksum since 25, and sample 0 right): read once, sample 0 kept')
for fw, hr, ds, fixed in ((36, True, 2, True), (37, True, 2, False), (36, False, 2, False), (36, True, 0, False)):
    d = readevent([good + bytes([t & 255, t >> 8])], fw=fw, highres=hr, ds=ds)
    first = [int(d.ydata[c].view(np.uint8)[0]) for c in range(4)]
    want = [good[c * 512 + fixed] for c in range(4)]
    check(not d.timedout and first == want and all(good[c * 512] != good[c * 512 + 1] for c in range(4)),
          f'  firmware {fw}, averaging {"on" if hr else "off"}, downsample {ds}: every channel\'s sample 0 '
          + ('replaced by its sample 1 (a partial sum before 37)' if fixed else 'kept'))
for fw, ns, ds, fixed in ((5, 4096, 1, True), (5, 4096, 0, False), (5, 512, 2, False), (18, 4096, 2, False)):
    e = event(4 * ns, 3, 7); d = readevent([e, e], fw=fw, ds=ds, ns=ns)
    first = [int(d.ydata[c].view(np.uint8)[0]) for c in range(1, 4)]
    check(not d.timedout and first == [e[c * ns + fixed] for c in range(1, 4)] and all(e[c * ns] != e[c * ns + 1] for c in range(1, 4)),
          f'  firmware {fw}, averaging off, {ns} samples, downsample {ds}: channels 1-3\'s sample 0 '
          + ('replaced by their sample 1 (all it records: from after the event\'s end)' if fixed else 'kept'))

d = scope(30); waited = []
d.ser = L.HoldingPort(d.ser, d); d.waitforboardidle = lambda: (waited.append(1), d.boarddeaf.clear())
d.boarddeaf = {0: 1e12}
d.sendrequest(bytearray([100])); first = len(waited)
d.settriggertype(1)
d.ser.timeout = 0.7
check(first == 0 and len(waited) == 1 and d.ser._port.timeout == 0.7 and d.ser.sent() == bytes([100, 128, 1]),
      'firmware 30, a board maybe waiting for a trigger: a prime goes at once, a command waits for it (once)')

def note(): return L.Haasoscope.readstatenotes(L.Haasoscope)
d = scope(5); d.statenoting = True
with contextlib.redirect_stdout(io.StringIO()): d.togglehighres(); d.toggleautorearm()
n1 = note().get('')
with contextlib.redirect_stdout(io.StringIO()): d.togglehighres(); d.toggleautorearm()
check(n1 == {'highres': True, 'autorearm': True, 'num_board': 1} and note() == {},
      f'firmware 5: the modes changed are noted as they change ({n1}), and the note cleared when all are back')
d = scope(20); d.statenoting = True
with contextlib.redirect_stdout(io.StringIO()): d.togglehighres()
check(note() == {}, 'firmware 20 (147 resets the modes): no note')
for iodira, undo in ((0, True), (0xff, False), (None, False)):
    L.Haasoscope.writestatenote(scope(5), {'highres': True, 'usb': True, 'logic': True, 'gain': [2], 'num_board': 1})
    d = scope(5)
    if iodira is not None: d.ser.answers[146] = lambda: bytes([iodira])
    out = io.StringIO()
    with contextlib.redirect_stdout(out): d.restoreboardstate()
    s = d.ser.sent(); toggled = all(x in s for x in (bytes([143]), bytes([137]), bytes([145, 4]), bytes([134, 2])))
    check(toggled == undo and note() == {} and d.statenoting,
          f'a note left by a run that crashed, IODIRA {iodira}: modes {"toggled back" if toggled else "left"} (expect {"toggled back" if undo else "left"}), note cleared')
    if iodira is None: check('WARNING' in out.getvalue(), "  and the boards can't say if they were power cycled: a warning")

class Late(FakeSer): # a board that answers 147 only the second time it's asked (it was still busy)
    def __init__(self): super().__init__(); self.n = 0; self.answers[147] = self.version
    def version(self): self.n += 1; return bytes([5]) if self.n > 1 else b''
d = scope(); d.ser = Late(); hat = FakeSer(); hat.buf += b'stuck event'; d.usbser = [hat]
with contextlib.redirect_stdout(io.StringIO()): v = d.getfirmwareversion(0)
check(v == 5 and hat.buf == b'', f'a board busy at startup: its hat read, and asked again for its version ({v})')
if os.path.exists(L.Haasoscope.statefile): os.remove(L.Haasoscope.statefile)

print('usb2:')
class FakePort: # what serial.tools.list_ports.comports() lists
    def __init__(self, device, description, hwid, serial_number=None, product=None):
        self.device, self.description, self.hwid, self.serial_number, self.product = device, description, hwid, serial_number, product
    def __lt__(self, other): return self.device < other.device
board = FakePort('COM6', 'USB-SERIAL CH340 (COM6)', 'USB VID:PID=1A86:7523 SER=')
hat = FakePort('COM9', 'USB Serial Port (COM9)', 'USB VID:PID=0403:6014 SER=FTHAT123', 'FTHAT123')
pro = FakePort('COM7', 'USB Serial Port (COM7)', 'USB VID:PID=0403:6014 SER=FT9OSK9J_V1', 'FT9OSK9J_V1')
descs = {'FTHAT1234': 'Haasoscope USB2', 'FT9OSK9J_v1.10': 'HaasoscopePro USB2'}
def connect(ports, fast, usbport=None, autofast=True, hatver=None, serport=''):
    # setup_connections with these ports, a fast USB2 hat or not; returns the scope, and what openusbports was given.
    # hatver: the firmware version the board answers over its hat (None: no answer, as before firmware 35)
    got = {'fastasked': False, 'slowports': None, 'serialopened': 0, 'probed': 0}
    def fakeserial(*a, **k): got['serialopened'] += 1; return FakeSer()
    def version(h): got['probed'] += 1; return hatver
    L.serial.tools.list_ports.comports = lambda: list(ports)
    L.Serial = fakeserial; L.ftdidescriptions = lambda: dict(descs); L.hatlink.version = version
    d = scope(); d.try_low_latency = lambda: None; d.autofastusb = autofast; d.serport = serport
    if usbport is not None: d.usbport = list(usbport)
    def openfast():
        got['fastasked'] = True
        if fast: d.usbser.append('fast handle')
        return fast
    def openslow():
        got['slowports'] = list(d.usbport)
        for p in d.usbport: d.usbser.append('slow port ' + p); d.usbserports.append(p)
        return len(d.usbport) > 0
    d.openfastusbports = openfast; d.openusbports = openslow
    with contextlib.redirect_stdout(io.StringIO()): ok = d.setup_connections()
    return d, got, ok
d, got, ok = connect([board, hat, pro], fast=True)
check(ok and d.dofastusb and d.dousbparallel and got['slowports'] is None, 'a hat that can do fast USB2: fast, and no slow ports opened')
d, got, ok = connect([board, hat, pro], fast=False)
check(ok and not d.dofastusb and got['slowports'] == ['COM9'], f"a hat that can't: slow on its port {got['slowports']} (expect ['COM9'], not the HaasoscopePro's COM7)")
d, got, ok = connect([board, pro], fast=False)
check(ok and not d.dofastusb and got['slowports'] == [], f"only a HaasoscopePro: no USB2 ports {got['slowports']}")
d, got, ok = connect([board, hat], fast=True, usbport=['COM12'])
check(ok and not got['fastasked'] and not d.dofastusb and got['slowports'] == ['COM12'], 'USB2 ports set by hand: slow on those, no fast attempt')
d, got, ok = connect([board, hat], fast=True, autofast=False)
check(ok and not got['fastasked'] and got['slowports'] == ['COM9'], 'autofastusb off: slow')
for fast in (True, False):
    d, got, ok = connect([board, hat, pro], fast=fast, hatver=35)
    check(ok and d.hatlink and isinstance(d.ser, L.hatlink.HatLink) and got['serialopened'] == 0 and d.usbsermap == [0]
          and d.dofastusb == fast, f"{'fast' if fast else 'slow'} USB2, the board answers over its hat (firmware 35): "
          f"commands over it, no serial port opened ({got['serialopened']})")
d, got, ok = connect([hat], fast=True, hatver=35)
check(ok and d.hatlink, 'no serial port at all: the hat is enough')
d, got, ok = connect([board, hat], fast=True, hatver=34)
check(ok and not d.hatlink and got['serialopened'] == 1 and d.serport == 'COM6', 'firmware 34 (no answer over the hat): commands over serial')
d, got, ok = connect([board, hat], fast=True, hatver=35, serport='COM6')
check(ok and not d.hatlink and got['probed'] == 0 and got['serialopened'] == 1, 'a serial port given by hand: commands over it, the hat not asked')
d, got, ok = connect([board, FakePort('COM9', 'USB Serial Port (COM9)', 'USB VID:PID=0403:6014 SER=FTXX', 'FTXX')], fast=False, hatver=35)
check(ok and not d.hatlink and got['probed'] == 0, 'slow USB2 on an FT232H not known to be a hat: no bytes sent to it, commands over serial')
d, got, ok = connect([board, hat], fast=True)
class FakeFtd:
    def __init__(self): self.calls = []
    def setBitMode(self, mask, mode): self.calls.append(('mode', mode))
    def close(self): self.calls.append('close')
h = FakeFtd(); d.usbser = [h]; d.usbsern = [0]; d.usbsermap = [0]
fastftd = L.useftd2xx; L.useftd2xx = True
with contextlib.redirect_stdout(io.StringIO()): d.fastusbtoslow()
L.useftd2xx = fastftd
check(h.calls == [('mode', 0), 'close'] and d.usbser == [] and not d.dofastusb and not d.dousbparallel and d.usbport == ['COM9'],
      f'fast to slow: the hat reset and closed {h.calls}, slow on {d.usbport}')
class FakeSlowPort:
    def __init__(self): self.calls = []
    def close(self): self.calls.append('close')
fastftd = L.useftd2xx; L.useftd2xx = True
d = scope(); d.serport = 'COM6'; h = FakeFtd(); d.usbser = [h]; d.usbsern = [0]
with contextlib.redirect_stdout(io.StringIO()): d.cleanup()
check(h.calls == [('mode', 0), 'close'], f"cleanup: a fast USB2 hat back to its EEPROM's mode, then closed {h.calls} (left in sync FIFO, slow USB2 gets each byte 2-5 times)")
d = scope(); d.serport = 'COM6'; s = FakeSlowPort(); d.usbser = [s]
with contextlib.redirect_stdout(io.StringIO()): d.cleanup()
check(s.calls == ['close'], f'cleanup: a slow USB2 serial port just closed {s.calls}')
class FakeFtdModule: # the ftd2xx module, with a HaasoscopePro, the hat on COM9, and another hat
    def __init__(self): self.devs = [(b'FT9OSK9J_v1.10', b'HaasoscopePro USB2'), (b'FTHAT1234', b'Haasoscope USB2'), (b'FTOTHER99', b'Haasoscope USB2')]; self.opened = []; self.handles = []
    def createDeviceInfoList(self): return len(self.devs)
    def getDeviceInfoDetail(self, i): return {'serial': self.devs[i][0], 'description': self.devs[i][1]}
    def open(self, i): self.opened.append(self.devs[i][0].decode()); h = FakeFtd(); self.handles.append(h); return h
fm = FakeFtdModule(); realftd = getattr(L, 'ftd', None); L.ftd = fm
d = scope()
with contextlib.redirect_stdout(io.StringIO()): d.hatsnormalmode(['COM9'])
L.ftd = realftd; L.useftd2xx = fastftd
check(fm.opened == ['FTHAT1234'] and fm.handles[0].calls == [('mode', 0), 'close'],
      f"before slow USB2: only the hat behind COM9 reset {fm.opened} {[h.calls for h in fm.handles]} (not the HaasoscopePro, nor another hat)")
check(L.ishaasoscopehat(b'Haasoscope USB2') and not L.ishaasoscopehat('HaasoscopePro USB2') and not L.ishaasoscopehat('Single RS232-HS'),
      'a hat by its description, not a HaasoscopePro')
check(L.ftdidescription({'': '', 'A': 'x', 'FT9OSK9J_v1.10': 'p'}, 'FT9OSK9J_V1') == 'p' and L.ftdidescription({'': '', 'A': 'x'}, 'AB12') == '',
      "serial numbers matched in full or by 8+ characters (Windows cuts them short), not by an empty or 1-letter one")

print('hatlink:')
from libs import hatlink as HL
import time
HL.time.sleep = lambda s: None
class FakeChain:
    # Boards with firmware 35+, chained, each with its USB2 hat. A board takes bytes from its hat or from the board
    # before it (as serialprocessor.v does), passes the commands on down the chain, and answers over the hat a command
    # came in on (else over its serial port: lost here, as with no serial cable). A byte from its own hat makes it the
    # active board.
    def __init__(self, n, ids=None):
        self.b = [dict(id=(ids[i] if ids else 0), thru=False, last=False, thresh=128, erased=0, pend={}) for i in range(n)]
        self.hats = [FakeHat(self, i) for i in range(n)]; self.serialout = bytearray()
    def take(self, i, x, fromhat):
        B = self.b[i]
        if fromhat: B['thru'] = False
        p = B['pend'].setdefault(fromhat, bytearray()); p.append(x)
        need = {50: 2, 51: 2, 53: 2, 127: 2, 153: 2, 161: 3}.get(p[0], 1)
        if len(p) < need: return
        c, a = p[0], bytes(p[1:]); p.clear()
        out = self.hats[i].out if fromhat else None
        fwd = bytes([c]) + a
        if c < 10: B['id'] = c; fwd = bytes([c + 1])
        elif c == 50: B['id'] = a[0]; fwd = bytes([50, (a[0] + 1) & 255])
        elif 20 <= c <= 29: B['last'] = B['id'] == c - 20
        elif 30 <= c <= 39: B['thru'] = B['id'] != c - 30
        elif c == 53: B['thru'] = B['id'] != a[0]
        elif c == 127: B['thresh'] = a[0]
        elif c in (51, 153) or 10 <= c <= 19:
            if B['id'] == (a[0] if a else c - 10): self.answer(out, bytes([B['id']]) * 4)
        elif c in (147, 157):
            if not B['thru']:
                s = bytes([B['id'], B['thresh']] + [0] * 22)
                self.answer(out, bytes([35]) if c == 147 else s + (sum(s) & 0xffff).to_bytes(2, 'little')); fwd = b''
        elif c == 161:
            if not B['thru']: B['erased'] += 1; self.answer(out, b'\x01')
        if i + 1 < len(self.b):
            for y in fwd: self.take(i + 1, y, False)
    def answer(self, out, r):
        if out is None: self.serialout += r
        else: out += r
class FakeHat:
    def __init__(self, chain, i): self.chain, self.i, self.out, self.timeout = chain, i, bytearray(), 0.1
    def write(self, b):
        for x in bytes(b): self.chain.take(self.i, x, True)
    def read(self, n): r = bytes(self.out[:n]); del self.out[:n]; return r
    def reset_input_buffer(self): self.out.clear()
    in_waiting = property(lambda self: len(self.out))
for ids in (None, [7, 3, 3], [2, 0, 1]):
    c = FakeChain(3, ids); shuffled = [c.hats[2], c.hats[0], c.hats[1]]
    with contextlib.redirect_stdout(io.StringIO()): order = HL.hatorder(shuffled, log=lambda *a: None)
    check(order == [1, 2, 0], f'the boards order found from their hats, given out of order, IDs before {ids}: {order}')
c = FakeChain(3); link = HL.HatLink(c.hats)
link.write([0, 22]) # (the IDs, and which board is last, as init sends them)
check([B['id'] for B in c.b] == [0, 1, 2] and [B['last'] for B in c.b] == [False, False, True], 'IDs and the last board, through board 0\'s hat down the chain')
link.write([127, 77])
check([B['thresh'] for B in c.b] == [77] * 3, 'a setting through board 0\'s hat reaches every board')
for k in range(3):
    link.write([53, k, 157]); r = link.read(26)
    check(len(r) == 26 and r[0] == k and r[1] == 77 and not any(h.out for h in c.hats), f'53 {k}, 157: board {k} answers over its own hat')
link.write([53, 2, 127, 99, 157]); r = link.read(26)
check(len(r) == 26 and r[0] == 2 and r[1] == 99, 'a setting, then a command for board 2: it has the setting when it answers')
link.write([51, 1]); r = link.read(4)
check(r == bytes([1]) * 4, f'51 1: board 1\'s event, over its hat {r}')
link.write([153, 2]); r = link.read(4)
check(r == bytes([2]) * 4, f'153 2: board 2\'s, over its hat {r}')
link.write([12]); r = link.read(4)
check(r == bytes([2]) * 4, f'12: board 2\'s, over its hat {r}')
link.write([53, 1, 161, 3, 252]); r = link.read(1)
check(r == b'\x01' and [B['erased'] for B in c.b] == [0, 1, 0], f'53 1, 161 (erase): only board 1 erases {[B["erased"] for B in c.b]}')
link.write([53, 0, 147]); r = link.read(1)
check(r == bytes([35]), '53 0, 147: board 0\'s version')
check(len(c.serialout) == 0, f'nothing answered over a serial port ({len(c.serialout)} bytes)')
c = FakeChain(1); link = HL.HatLink(c.hats); link.write([53, 0, 157, 40, 40]); r = link.read(26)
check(len(r) == 26, 'one board: everything over its hat')
class LogHat(FakeHat): # (and each write's time and bytes)
    def __init__(self, chain, i): super().__init__(chain, i); self.log = []
    def write(self, b): self.log.append((time.perf_counter(), bytes(b))); super().write(b)
def commands(b): # a write's commands (their bytes), or None if one is split
    out = []; i = 0
    while i < len(b): n = 1 + (17 if b[i] == 162 else HL.NARGS.get(b[i], 0)); out.append(b[i:i + n]); i += n
    return out if i == len(b) else None
burst = sum(([127, 100 + k % 50] for k in range(64)), []) + [127, 201] # (128 + 2 bytes)
frames = ([162] + [64] * 17) * 3 # (the flash updater's: not paced)
for n in (2, 3):
    c = FakeChain(n); c.hats = [LogHat(c, i) for i in range(n)]; link = HL.HatLink(c.hats)
    link.write([0, 20 + n - 1]); t0 = time.perf_counter(); link.write(burst + frames + [53, n - 1, 157]); r = link.read(26)
    log = c.hats[0].log; cs = [commands(b) for t, b in log]
    paced = [(t, sum(len(x) for x in cl if x[0] != 162)) for (t, b), cl in zip(log, cs) if cl]
    most = max(sum(k for u, k in paced if t <= u < t + 1e-3) for t, k in paced)
    check(None not in cs and most <= 7 and [B['thresh'] for B in c.b] == [201] * n and r[1:2] == bytes([201])
          and any(len(b) >= 54 for t, b in log),
          f'{n} boards, a burst of 65 commands to board 0\'s hat: at most {most} bytes in any 1 ms (7), {len(log)} writes, '
          f'none splits a command: {None not in cs}; every board took the last {[B["thresh"] for B in c.b]}; the 162 frames unpaced')
c = FakeChain(1); c.hats = [LogHat(c, 0)]; link = HL.HatLink(c.hats); link.write(burst)
check(len(c.hats[0].log) == 1 and c.b[0]['thresh'] == 201, f'one board: the burst in one write ({len(c.hats[0].log)})')
for fw in (37, 38): # (init's setup for the boards' versions: the pacing only before firmware 38)
    d = scope(fw); c = FakeChain(2); d.ser = HL.HatLink(c.hats); d.hatlink = True
    with contextlib.redirect_stdout(io.StringIO()): d.oldfirmwaresetup()
    check(d.ser.pace == (fw < 38), f'2 boards, firmware {fw}: the pacing to board 0\'s hat {"on" if d.ser.pace else "off"}')
c = FakeChain(2); c.hats = [LogHat(c, i) for i in range(2)]; link = HL.HatLink(c.hats); link.pace = False
link.write([0, 21]); link.write(burst); r = link.read(0)
check(any(b == bytes(burst) for t, b in c.hats[0].log) and [B['thresh'] for B in c.b] == [201] * 2,
      f'2 boards, the pacing off (firmware 38+): the burst to board 0\'s hat in one write')

print('update:')
import libs.firmwareupdate as fu
class FakeTime: # (so waits and timeouts take no real time)
    t = 0.
    def time(self): return self.t
    def sleep(self, s): self.t += s
fu.time = FakeTime()
HEADER = bytes.fromhex("50ff47ff4dff49c243ff42fbe30c6e00")
class FakeBoards:
    # Boards with firmware 34+, as seen over serial: the byte stream is taken command by command as the firmware does
    # (serialprocessor.v), with the flash as the On-Chip Flash IP has it (a write only clears bits; an erase sets a
    # sector to all 1s; image 0 is read-only). order: how this board's flash holds the .rpd's bytes. Faults: dropevery
    # (every so many 162s is lost), corrupt (the word at that address is written wrong, once), badimage (image 1 won't
    # load), oldfirmware (no answer to 160-164).
    def __init__(self, n=1, order=((0,1,2,3), True), newversion=35, dropevery=0, corrupt=None, badimage=False, oldfirmware=False):
        self.timeout = 0.1; self.out = bytearray(); self.pending = bytearray()
        self.order, self.newversion, self.dropevery, self.corrupt = order, newversion, dropevery, corrupt
        self.badimage, self.oldfirmware = badimage, oldfirmware
        self.boards = []
        for b in range(n):
            fl = np.full(fu.NWORDS, 0xffffffff, dtype=np.uint32)
            fl[fu.IMAGE0:fu.IMAGE0+4] = fu.towords(HEADER, order)
            self.boards.append(dict(flash=fl, msm=0b0010, wrok=0, wrbad=0, version=34, erases=0))
        self.active = 0; self.n162 = 0; self.expected = None
    def write(self, b): self.pending += bytes(b); self.process()
    def read(self, n):
        if not self.out: fu.time.t += 0.01
        r = bytes(self.out[:n]); del self.out[:n]; return r
    def reset_input_buffer(self): self.out.clear()
    def reply(self, b):
        if not self.oldfirmware: self.out += bytes(b)
    def process(self):
        p = self.pending
        while p:
            c = p[0]; B = self.boards[self.active] if self.active < len(self.boards) else None
            need = {53: 2, 50: 2, 52: 2, 161: 3, 162: 18, 163: 5, 164: 3}.get(c, 1)
            if c == 162:
                for k in range(1, min(len(p), 18)):
                    if p[k] >> 4 != 4: # (a byte lost: the frame is dropped, and this byte taken as a command)
                        if B: B['wrbad'] += 1
                        del p[:k]; break
                else:
                    if len(p) < 18: return
                    self.do162(B, p[1:18]); del p[:18]
                continue
            if len(p) < need: return
            a = p[:need]; del p[:need]
            if c == 53: self.active = a[1]
            elif c == 147: self.out += bytes([B['version']])
            elif self.oldfirmware or B is None or c not in (160, 161, 163, 164): pass
            elif c == 160:
                s = bytes([1, 0x80 | (0x40 if B['flash'][0] == fu.MARKER else 0) | B['msm'], 0, 0, 0, 0x1c, 1,
                           B['wrok'] & 255, B['wrok'] >> 8, B['wrbad'] & 255, B['wrbad'] >> 8, 0])
                self.reply(s + (sum(s) & 0xffff).to_bytes(2, 'little'))
            elif c == 161:
                s = a[1]
                if a[2] != 255 - s or not 1 <= s <= 4: self.reply([2]); continue
                lo, hi = {1: (0, 4096), 2: (4096, 8192), 3: (8192, 29184), 4: (29184, 44032)}[s]
                B['flash'][lo:hi] = 0xffffffff; B['erases'] += 1; self.reply([1])
            elif c == 163:
                addr = (a[1] & 1) << 16 | a[2] << 8 | a[3]; n = a[4] if 1 <= a[4] <= 64 else 64
                w = B['flash'][addr:addr+n].astype('<u4').tobytes()
                self.reply(w + (sum(w) & 0xffff).to_bytes(2, 'little'))
            elif c == 164 and a[2] == 255 - a[1] and a[1] <= 1:
                img1 = a[1] == 1 or B['flash'][0] == fu.MARKER # (image 0 boots image 1 when the marker is set)
                ok = not self.badimage and self.expected is not None and np.array_equal(B['flash'][fu.IMAGE1:fu.IMAGE1+fu.IMAGEWORDS], self.expected)
                B['msm'] = (0b0100 if ok else 0b0101) if img1 else 0b0010
                if B['msm'] == 0b0100: B['version'] = self.newversion
                B['wrok'] = B['wrbad'] = 0
                self.out.clear()
    def do162(self, B, nib):
        if B is None or self.oldfirmware: return
        v = [x & 15 for x in nib]; s1 = s2 = 0
        for x in v[:13]: s1 = (s1 + x) & 255; s2 = (s2 + s1) & 255
        addr = int(''.join('%x' % x for x in v[:5]), 16); word = int(''.join('%x' % x for x in v[5:13]), 16)
        self.n162 += 1
        if self.dropevery and self.n162 % self.dropevery == 0: return # (sent while the flash was still writing)
        if (s2 << 8 | s1) != int(''.join('%x' % x for x in v[13:]), 16) or addr >= fu.IMAGE0: B['wrbad'] += 1; return
        if self.corrupt == addr: word &= 0xfffffff0; self.corrupt = None
        B['flash'][addr] &= word; B['wrok'] += 1

rng = np.random.default_rng(1)
img = bytearray(b'\xff' * (fu.IMAGEWORDS*4)); img[:16] = HEADER
body = rng.integers(0, 256, 6000, dtype=np.uint8).tobytes(); img[16:16+len(body)] = body; img = bytes(img)
logs = []
def run(fake, data=img, boards=None, progress=None):
    fake.expected = fu.towords(data, fake.order)
    logs.clear()
    try: return fu.update(fake, len(fake.boards), data, boards, progress, log=logs.append), None
    except fu.UpdateError as e: return None, str(e)

for order in (((3,2,1,0), True), ((0,1,2,3), True), ((1,0,3,2), False)): # (the first is the boards')
    f = FakeBoards(order=order); v, err = run(f)
    B = f.boards[0]
    check(v == {0: 35} and err is None and np.array_equal(B['flash'][fu.IMAGE1:fu.IMAGE1+fu.IMAGEWORDS], f.expected)
          and B['flash'][0] == fu.MARKER and B['msm'] == 0b0100, f'update with the flash order {order}: {v} {err}')
f = FakeBoards(dropevery=97); v, err = run(f)
check(v == {0: 35} and any('still blank' in l for l in logs) and f.boards[0]['erases'] == 3,
      f'words lost on the way are written again, without erasing again: {v} {err} {f.boards[0]["erases"]} erases')
f = FakeBoards(corrupt=fu.IMAGE1 + 1); v, err = run(f)
check(v == {0: 35} and f.boards[0]['erases'] == 5, f'a word written wrong: erased and written again: {v} {err} {f.boards[0]["erases"]} erases')
f = FakeBoards(badimage=True); v, err = run(f)
check(v is None and "didn't start" in err and f.boards[0]['flash'][0] == 0xffffffff and f.boards[0]['msm'] == 0b0101,
      f'an image that does not load: stopped, the marker clear: {err}')
f = FakeBoards(); f.boards[0]['flash'][0] = fu.MARKER
bad = bytearray(img); bad[4] ^= 0xff; v, err = run(f, bytes(bad))
check(v is None and "doesn't start as" in err and f.boards[0]['erases'] == 0 and f.boards[0]['flash'][0] == fu.MARKER,
      f'a file that is not an image: refused before anything is erased: {err}')
f = FakeBoards(oldfirmware=True); v, err = run(f)
check(v is None and 'firmware 34+' in err and f.boards[0]['erases'] == 0, f'firmware before 34: refused: {err}')
f = FakeBoards(); f.boards[0]['flash'][0] = fu.MARKER
v, err = run(f, progress=lambda t, d, n: not t.endswith('Writing') or d < 1000)
check(v is None and 'cancelled' in err and f.boards[0]['flash'][0] == 0xffffffff and f.boards[0]['msm'] == 0b0010,
      f'cancelled: stopped, the marker clear, no reboot: {err}')
try: fu.readrpd(__file__); short = False
except fu.UpdateError: short = True
check(short, 'a file of the wrong size is refused')
f = FakeBoards(n=2); v, err = run(f)
check(v == {0: 35, 1: 35} and all(B['flash'][0] == fu.MARKER for B in f.boards), f'two boards: {v} {err}')
f = FakeBoards(); run(f); vf = fu.factory(f, 1, 0, log=logs.append)
check(vf == 35 and f.boards[0]['flash'][0] == 0xffffffff and f.boards[0]['msm'] == 0b0010,
      'back to the factory image: the marker cleared, rebooted into image 0 (the fake keeps the version)')
d = scope(34); d.ser = FakeBoards(); d.dohighres = True; d.dofastusb = True
d.drain_serial = lambda *a: None; d.waitforboardidle = lambda: None
import tempfile
with tempfile.NamedTemporaryFile(suffix='.rpd', delete=False) as t: t.write(img)
d.ser.expected = fu.towords(img, d.ser.order)
with contextlib.redirect_stdout(io.StringIO()): v = d.updatefirmware(t.name)
os.unlink(t.name)
check(v == {0: 35} and not d.dohighres and not d.dofastusb, f"the library's updatefirmware, and its flags as a rebooted board's: {v}")
class Counting(FakeBoards): # (counts the padding bytes, in the writes of words)
    def write(self, b):
        b = bytes(b)
        if b[:1] == bytes([162]): self.n40 = getattr(self, 'n40', 0) + b.count(40)
        FakeBoards.write(self, b)
f = Counting(); fu.time.t = 0; link = HL.HatLink([f]); f.expected = fu.towords(img, f.order)
logs.clear(); v = fu.update(link, 1, img, log=logs.append)
check(v == {0: 35} and f.n40 == 0 and f.boards[0]['flash'][0] == fu.MARKER, f'an update over a USB2 hat: no padding after each word (the board reads its hat when ready) {v}, {f.n40} padding bytes')

print('all checks OK' if nfail == 0 else f'{nfail} checks FAILED')
sys.exit(1 if nfail else 0)
