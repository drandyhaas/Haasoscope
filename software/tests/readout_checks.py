"""Checks of event readout over serial through the library (HaasoscopeLibQt), on a lone board with firmware 25+.

usage: python readout_checks.py PORT [nevents]

1. integrity: prime once, then read the same event nevents times. First raw (153, no retries), sorting every copy into
   good / short / full length with a bad checksum / full length with a good checksum but different bytes (an error the
   checksum missed: must be 0). Then through read_serial_checked (153 with retries): every copy it accepts must be
   the reference. Both without and with the logic analyzer.
2. speed: acquisition like the GUI's, re-requesting the same event (readout only) and priming each event.
3. normal triggering with no trigger: each request times out once, with no re-requests.
Only serial readout: USB2 ports are not opened.
"""
import os, sys, time, io, contextlib
sw = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, sw); os.chdir(sw)
import libs.HaasoscopeLibQt as H

port = sys.argv[1]
nev = int(sys.argv[2]) if len(sys.argv) > 2 else 300
nfail = 0
def check(ok, text):
    global nfail
    nfail += not ok
    print(('  OK    ' if ok else '  FAIL  ') + text)
def quiet(f, *a):
    with contextlib.redirect_stdout(io.StringIO()): return f(*a)

d = H.Haasoscope(); d.serport = port
d.openusbports = lambda: False # serial readout only
d.openfastusbports = lambda: False
with contextlib.redirect_stdout(io.StringIO()):
    ok = d.setup_connections() and d.init()
if not ok: print('could not set up the board'); sys.exit(1)
if d.minfirmwareversion < 25: print('needs firmware 25+ (checksummed readout)'); sys.exit(1)
ser = d.ser
print(f'firmware {d.minfirmwareversion}, {d.num_bytes} bytes/event, baud {d.brate}')

def integrity(label):
    print(f'integrity, {label}:')
    n = d.num_bytes + (d.num_bytes // 4 if d.dologicanalyzer else 0)
    quiet(d.drain_serial)
    ser.write(bytes([100])); time.sleep(0.35) # prime once; the rolling trigger fires within 0.2 s
    ser.write(bytes([153, 0])); ev, lg = d.read_serial_checked(0)
    if not ev: check(False, 'no good reference copy'); return
    ref = ev + lg
    good = short = badsum = undetected = 0
    t0 = time.perf_counter()
    for i in range(nev):
        ser.write(bytes([153, 0])); r = d.read_serial_exact(n + 2, d.serialidle)
        if len(r) != n + 2: short += 1; quiet(d.drain_serial, d.serialidle); continue
        if sum(r[:n]) & 0xffff != r[n] | r[n + 1] << 8: badsum += 1; quiet(d.drain_serial, d.serialidle)
        elif r[:n] != ref: undetected += 1
        else: good += 1
    dt = time.perf_counter() - t0
    check(undetected == 0, f'raw 153 x{nev}: good {good}, short {short}, bad checksum {badsum}, '
                           f'wrong but not caught {undetected} ({nev / dt:.1f}/s)')
    d.nretries = 0; wrong = failed = 0
    t0 = time.perf_counter()
    for i in range(nev):
        ser.write(bytes([153, 0])); ev, lg = d.read_serial_checked(0)
        if not ev: failed += 1; quiet(d.drain_serial); continue
        if ev + lg != ref: wrong += 1
    dt = time.perf_counter() - t0
    check(wrong == 0 and failed == 0, f'checked x{nev}: wrong {wrong}, failed {failed}, '
                                      f're-requests {d.nretries} ({nev / dt:.1f}/s)')

def acquire(label, nloop, prime):
    d.nretries = 0; bad = 0
    if not prime: ser.write(bytes([100])); time.sleep(0.35)
    t0 = time.perf_counter()
    for i in range(nloop):
        d.timedout = False
        if prime: ser.write(bytes([100])) # prime (autorearm off), as getchannels() does
        d.getdata(0)
        bad += d.timedout
    dt = time.perf_counter() - t0
    check(bad == 0, f'{label}: {nloop} events, {nloop / dt:.1f}/s, timed out {bad}, re-requests {d.nretries}, '
                    f'serial delay now {d.serialdelaytimerwait}')

integrity('event only')
quiet(d.togglelogicanalyzer); integrity('with the logic analyzer'); quiet(d.togglelogicanalyzer)
print('speed:')
acquire('the same event again (readout only)', 3 * nev, prime=False)
acquire('a new event each time, like the GUI', 30, prime=True)
print('normal triggering, no trigger:')
quiet(d.settriggerthresh, 15) # (to 240 raw, out of the channels' reach: a baseline can sit right under the default 128, and its noise then fires the trigger)
quiet(d.tellrolltrig, False); time.sleep(0.05)
d.nretries = 0; outs = []; t0 = time.perf_counter()
for i in range(3):
    d.timedout = False; ser.write(bytes([100])); d.getdata(0); outs.append(d.timedout)
check(all(outs) and d.nretries == 0, f'3 requests: timed out {outs}, re-requests {d.nretries}, {time.perf_counter() - t0:.2f} s')
time.sleep(2.1) # the board waits up to 2 s for a trigger, ignoring commands
quiet(d.tellrolltrig, True); time.sleep(0.05); quiet(d.drain_serial)
quiet(d.settriggerthresh, 127) # (back to the default, 128 raw)
acquire('rolling again', 10, prime=True)
quiet(d.cleanup)
print('all checks OK' if nfail == 0 else f'{nfail} checks FAILED')
sys.exit(1 if nfail else 0)
