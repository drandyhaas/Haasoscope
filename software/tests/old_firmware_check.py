"""Checks of the library's workarounds for old firmware on a real v8 board (firmware 5): host_check.py has them against
a fake one.

usage: python old_firmware_check.py PORT

A lone board with firmware before 18, over serial (these boards have no checksum, settings readback or clock count, so
most of the other tests need newer firmware; gui_check.py works too). The known signal is the ADCs' test pattern, a ramp
on all 4 channels.

- The link: 1000 version requests, all answered right.
- Events: every sample right at 512 and all 4096 samples, at several downsamplings, averaging off, each channel's first
  sample included (channel 0's is a copy of its second, and so are the others' when all 4096 are read with downsampling).
- Integrity: the same event read over and over through read_serial_plain, which must never return a wrong one, nor give
  up on more than 1 in 50 (its copies lose bytes on the way; the count of single copies that did is shown).
- Time over threshold counts samples, not ADC clocks (the flag bit); a command sent while the board waits for a trigger
  isn't lost; gain and oversampling switches all land (the port is read back); the lock-in amplitude matches the event's.
- 8192 samples asked for: 4096 used. A run killed with modes changed: the next one puts them back.
Turns the ADCs off at the end. (A crash note is kept in a file of this test's own, not the user's.)
"""
import os, sys, time, io, contextlib, subprocess, tempfile
import numpy as np
sw = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, sw); os.chdir(sw)
import libs.HaasoscopeLibQt as H
port = sys.argv[1]
H.Haasoscope.statefile = sys.argv[3] if len(sys.argv) > 3 else os.path.join(tempfile.mkdtemp(), 'boardstate.json')
nfail = 0
def check(ok, text):
    global nfail
    nfail += not ok
    print(('  OK    ' if ok else '  FAIL  ') + text, flush=True)
def quiet(f, *a):
    with contextlib.redirect_stdout(io.StringIO()): return f(*a)
def start(nsamples=None):
    d = quiet(H.Haasoscope); d.serport = port
    d.openusbports = lambda: False; d.openfastusbports = lambda: False # serial readout only
    if nsamples: d.setnumsamples(nsamples)
    out = io.StringIO()
    with contextlib.redirect_stdout(out): ok = d.setup_connections() and d.init()
    if not ok: print(out.getvalue()); print('could not set up the board'); sys.exit(1)
    return d, out.getvalue()
def ramp(on): d.ser.write(bytes([131, 6, 0x50 if on else 0x10])); time.sleep(0.05)
def samples(n): d.setnumsamples(n); quiet(d.tellsamplessend)
def event(): # a new event's raw codes, or None
    d.timedout = False; d.sendrequest(bytes([100])); quiet(d.getdata, 0)
    return None if d.timedout else np.array(d.ydata).view(np.uint8).astype(int)
def port_a(): # the gain (bits 0-3) and oversampling (4-5) switches
    r = d.readi2c(0x20, 0x14, 0); return None if r is None else r & 0x3f

d, out = start()
if len(sys.argv) > 2 and sys.argv[2] == 'crash': # (run by the crash check below) leave modes changed, and die
    quiet(d.tellswitchgain, 1); quiet(d.toggletriggerchan, 2); quiet(d.togglelogicanalyzer)
    print(port_a(), flush=True); os._exit(3)
if d.minfirmwareversion >= 18:
    print('for firmware before 18, the board has', d.minfirmwareversion); quiet(d.cleanup); sys.exit(1)
try:
    print(f'firmware {d.minfirmwareversion}\nlink:'); lost = wrong = 0
    d.ser.timeout = 0.1
    for i in range(1000):
        d.ser.reset_input_buffer(); d.ser.write(bytes([147])); r = d.ser.read(1)
        lost += not r; wrong += bool(r) and r[0] != d.minfirmwareversion
    d.ser.timeout = d.sertimeout
    check(lost <= 2 and wrong == 0, f'1000 version requests: lost {lost}, wrong {wrong}')

    print('events (the ramp):'); quiet(d.togglehighres); ramp(True)
    for n, dss, nev in ((512, (0, 1, 3), 100), (4096, (0, 1, 2, 3), 25)):
        samples(n)
        for ds in dss:
            quiet(d.telldownsample, ds); time.sleep(0.05); event(); d.nretries = 0; bad = first = missed = 0; t0 = time.time()
            for i in range(nev):
                e = event()
                if e is None: missed += 1; continue
                step = np.diff(e, axis=1) % 256; copied = n == 4096 and ds > 0 # (sample 0 a copy of sample 1)
                bad += int((step[:, 1:] != 2**ds).any()); first += int((step[1:, 0] != (0 if copied else 2**ds)).any() or step[0, 0] != 0)
            check(bad == first == missed == 0, f'{n} samples, downsample {ds}: {nev} events, wrong {bad}, first samples wrong {first}, '
                  f'missed {missed}, re-requests {d.nretries}, {nev / (time.time() - t0):.1f}/s')

    print('integrity (the same event again):'); quiet(d.telldownsample, 0); time.sleep(0.05); ask = bytes([10])
    for n, nev in ((512, 300), (4096, 100)):
        samples(n); quiet(d.drain_serial)
        d.ser.write(bytes([100])); time.sleep(0.35); d.ser.write(ask); ref = quiet(d.read_serial_plain, 0, ask)[0]
        short = differ = wrong = none = 0
        for i in range(nev):
            d.ser.write(ask); r = d.read_serial_exact(4 * n, d.serialidle)
            if len(r) != 4 * n: short += 1; quiet(d.drain_serial, d.serialidle)
            else: differ += r[1:] != ref[1:]
        d.nretries = 0
        for i in range(nev):
            d.ser.write(ask); r = quiet(d.read_serial_plain, 0, ask)[0]
            if not r: none += 1
            else: wrong += r[1:] != ref[1:]
        check(len(ref) == 4 * n and wrong == 0 and none <= nev // 50, f'{n} samples x{nev}: wrong {wrong}, given up {none}, '
              f're-requests {d.nretries} (single copies: short {short}, garbled {differ})')

    print('time over threshold (the ramp is above it for 32 samples, 128 ADC clocks):')
    samples(512); quiet(d.telldownsample, 2); quiet(d.settriggerthresh, 127); quiet(d.tellrolltrig, False)
    for t, want in ((0, True), (20, True), (28, True), (40, False), (100, False)):
        quiet(d.settriggertime, t); time.sleep(0.02); got = [event() is not None for i in range(3)]
        check(got == [want] * 3, f'{t} samples: {"triggers" if got[0] else "no trigger"} {got}')

    print('a command while the board waits for a trigger:') # (100 samples: there is none)
    for i in range(3):
        missed = event() is None; quiet(d.tellswitchgain, 0); p = port_a(); want = 0x30 | (1 - int(d.gain[0]))
        check(missed and p == want, f'gain switched: port A {p} (expect {want})')
    if not d.gain[0]: quiet(d.tellswitchgain, 0)
    quiet(d.settriggertime, 0)

    print('gain and oversampling switches:'); bad = again = 0
    for i in range(60):
        o = io.StringIO()
        with contextlib.redirect_stdout(o): d.tellswitchgain(i % 4) if i % 3 else d.oversamp(i % 2)
        again += 'setting it' in o.getvalue()
        bad += port_a() != sum((1 - int(d.gain[c])) << c for c in range(4)) | sum((not d.dooversample[c]) << (4 + c) for c in range(2))
    check(bad == 0, f'60 switches: port A wrong after {bad} (set again by the read back: {again})')
    quiet(d.resetchans)

    print('lock-in (the ramp on channels 2 and 3):'); quiet(d.telldownsample, 2); samples(4096); quiet(d.tellrolltrig, True)
    for shift in (100, 977):
        quiet(d.telllockinnumtoshift, shift); d.numtoshift = shift; d.lockinanalyzedataboard = 0
        for attempt in range(8): # (bytes get lost: then take another event)
            time.sleep(0.05); quiet(d.drain_serial); d.ser.write(bytes([100])); time.sleep(0.35); d.ser.write(ask)
            d.lockinamp = None; quiet(d.getlockindata, 0); r = d.read_serial_exact(4 * 4096, d.serialidle, 0.5)
            if d.lockinamp is not None and len(r) == 4 * 4096: break
        else: check(False, f'shift {shift}: no whole event'); continue
        x = np.frombuffer(r, dtype=np.uint8).reshape(4, 4096).astype(int); k = np.arange(shift + 1, 4096 - shift)
        a, b = x[2] - x[2].sum() // 4096, x[3] - x[3].sum() // 4096
        want = np.hypot((a[k] * b[k]).sum(), (a[k] * b[k - shift]).sum()) / len(k)
        check(abs(d.lockinamp - want) < 0.01 * want, f'shift {shift}: amplitude {d.lockinamp:.1f} (from the event {want:.1f})')
    quiet(d.telllockinnumtoshift, 0)
finally: # (averaging back on, as cleanup expects to turn it off)
    ramp(False)
    if not d.dohighres: quiet(d.togglehighres)
    quiet(d.cleanup)

print('8192 samples asked for:'); d, out = start(8192)
try: e = event(); check(d.num_samples == 4096 and e is not None and e.shape == (4, 4096), f'{d.num_samples} used, event {None if e is None else e.shape}')
finally: quiet(d.cleanup)

print('after a run that was killed:')
r = subprocess.run([sys.executable, os.path.abspath(__file__), port, 'crash', H.Haasoscope.statefile], capture_output=True, text=True)
left = r.stdout.split()[-1:]; noted = os.path.exists(H.Haasoscope.statefile); d, out = start()
try:
    check(left == ['50'] and noted and 'turning back the modes' in out, f'it left channel 1\'s gain on (port A {left}), and a note; the next run turns them back')
    quiet(d.tellswitchgain, 0); on = port_a(); quiet(d.tellswitchgain, 0); off = port_a()
    check((on, off) == (0x31, 0x30), f'gain of channel 0 on and off: port A {on}, {off} (expect 49, 48: channel 1\'s is off again)')
    for c in (0, 1, 3): quiet(d.toggletriggerchan, c)
    ramp(True); quiet(d.settriggerthresh, 127); quiet(d.tellrolltrig, False); time.sleep(0.02); got = [event() is not None for i in range(3)]
    check(all(got), f'channel 2 triggers again: {got}')
finally: ramp(False); quiet(d.cleanup)
check(not os.path.exists(H.Haasoscope.statefile), 'no note left after a clean exit')
print('all checks OK' if nfail == 0 else f'{nfail} checks FAILED')
sys.exit(1 if nfail else 0)
