"""Triggers between boards (issue 90): a chain of 2 boards on the first board's serial port, raw serial, firmware 32+.

usage: python chain_trigger_check.py PORT [nevents] [--signal [--save=FILE.npz]]

The ADCs' test pattern is a ramp, one count per sample at downsample 0, so a sample's value tells its time (mod 256
samples). Normal triggering on a rising edge through 128: on its own ramp, a board triggers once every 256 samples.
- Only board 1's channels trigger (board 0's are off): board 0 must still send every event, triggered by board 1 over
  the connector; then only board 0's channels; then none (no event may come: nothing else triggers).
- The trigger lands at the same place in every event: board b's ramp value at the trigger point is the same in each.
- The delay. Where board 1 triggered, board 0's value at the trigger point minus board 1's is the delay from board 1 to
  board 0, in samples (8 ns), plus the offset between the two boards' ramps; the other way round it is the delay from
  board 0 to board 1 minus that offset. Their sum, the round trip, doesn't depend on the ramps' offset: it must be the
  same in every event (a trigger caught a clock early or late now and then would mean the timing between the boards is
  marginal). It is printed, with the one-way delays if they are equal.
The ADCs are turned off at the end, and the boards left in their 147 (reset) state.

With --signal, a real signal instead: the same square wave (or any signal with clear edges, a few MHz or slower,
continuous or in bursts) into an input of each board through a T, with equal cables. The library sets the boards up
(and calibrates the chain: calibratechain, printed); the input with the signal is found on each board (with the
rolling trigger, or for bursts by triggering near the baseline), and each board in turn triggers on it, on that input
only. Both boards' waveforms are timed against each other from their phases over the whole event (to about 0.02
sample), and the edge in each to a fraction of a sample (where it crosses the board's own midpoint, interpolated).
- The board that triggered has the edge at its trigger point (within a sample) in every event.
- The other board's waveform, minus the first's (each from its own trigger point), is the same in every event (a hop
  caught a clock early or late would move it a whole sample), or with a continuous signal in 90% of them: firmware 39
  arms the boards within about 2 clocks of each other, and a trigger in between is caught by one board and not the
  other, which catches a later cycle (before 39 they armed 7.4 us apart, and mostly did). It is how far apart the two
  boards' traces are, for a signal that reaches both at the same time: the time from one board's trigger to the other's.
- The library moves the other board's trace by its hop delay (boardshift): the two must then be within 2 ns.
- The two directions' offsets add up to minus the round trip, which doesn't depend on the boards' sampling times:
  it must be a whole number of samples (the test pattern gives 3).
"""
import os, sys, io, contextlib, time
import numpy as np
from serial import Serial

args = [a for a in sys.argv[1:] if not a.startswith('--')]
opts = dict((a[2:].split('=', 1) + ['1'])[:2] for a in sys.argv[1:] if a.startswith('--'))
port = args[0]; signal = 'signal' in opts
nev = int(args[1]) if len(args) > 1 else (100 if signal else 20)
nb = 2
if signal: # the library sets the boards up (gains, offsets, ADCs), over serial, with no USB2
    sw = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    sys.path.insert(0, sw); os.chdir(sw)
    import libs.HaasoscopeLibQt as L
    L.num_board = nb
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        d = L.Haasoscope(); d.serport = port; d.usbport = []
        d.openusbports = lambda: False; d.openfastusbports = lambda: False
        ok = d.setup_connections() and d.init()
        d.ser.close() # (not d.cleanup(), which would shut the ADCs down)
    if not ok: print(out.getvalue()[-3000:]); print('the library init failed'); sys.exit(1)
ser = Serial(port, 1500000, timeout=0.5, stopbits=2)
nfail = 0
def check(ok, text):
    global nfail
    nfail += not ok
    print(('  OK    ' if ok else '  FAIL  ') + text, flush=True)
def cmd(*b): ser.write(bytes(b))
def readall():
    r = b''
    while True:
        c = ser.read(65536)
        if not c: return r
        r += c
def ask(*b, n=1):
    ser.reset_input_buffer(); cmd(*b); return ser.read(n)
def settings(b): # board b's 157: the 24 setting bytes, or None
    cmd(53, b); r = ask(157, n=26)
    return r[:24] if len(r) == 26 and sum(r[:24]) & 0xffff == r[24] | r[25] << 8 else None
EVBYTES = 4 * 1024 # (4 channels of the 1024 samples that 122 4 0 sets, below)
def events(): # prime once, then each board's event (checksummed, re-requested if the line lost bytes); b'' if none came
    # (and its length checked: a 16-bit sum doesn't change when the bytes lost are zeros, as in a signal clipped at code 0)
    ser.reset_input_buffer(); cmd(100); time.sleep(0.05)
    out = []
    for b in range(nb):
        r = b''
        for i in range(4):
            cmd(153, b); r = readall()
            if len(r) == EVBYTES + 2 and sum(r[:-2]) & 0xffff == r[-2] | r[-1] << 8: r = r[:-2]; break
            if not r: time.sleep(2.1); break # (no trigger came: the board waited 2 s for one)
            r = b''
        out.append(r)
    return out
def channels(b, on): # turn board b's 4 channels' triggering on or off (130 toggles one: board ID x 4 + channel)
    s = settings(b)
    if s is None: return False
    have = s[3] >> 4
    for c in range(4):
        if bool(have >> c & 1) != on: cmd(130, 4 * b + c)
    time.sleep(0.02); s = settings(b)
    return s is not None and (s[3] >> 4) == (15 if on else 0)

def setchannels(b, mask): # board b's channels that trigger: those in mask
    s = settings(b)
    if s is None: return False
    for c in range(4):
        if (s[3] >> 4 >> c & 1) != (mask >> c & 1): cmd(130, 4 * b + c)
    time.sleep(0.02); s = settings(b)
    return s is not None and (s[3] >> 4) == mask
def chans(r): # an event's 4 channels, as ints
    n = len(r) // 4
    return [np.frombuffer(r[c * n:(c + 1) * n], dtype=np.uint8).astype(float) for c in range(4)]
def crossings(x, level): # where x crosses level, interpolated between samples, and which way
    a = x[:-1] - level; b = x[1:] - level
    i = np.nonzero((a < 0) != (b < 0))[0]
    return i + a[i] / (a[i] - b[i]), np.sign(b[i] - a[i])

def fundamental(x): # the frequency (cycles a sample) of x's strongest tone, from its spectrum's peak, refined
    y = (x - x.mean()) * np.hanning(len(x)); m = np.abs(np.fft.rfft(y)); k = int(np.argmax(m[1:])) + 1
    a, b, c = np.log(m[k - 1:k + 2] + 1e-9); k += 0.5 * (a - c) / (a - 2 * b + c)
    return k / len(x)
def phase(x, f): # the phase of x's tone at frequency f (a least-squares fit of a cosine and a sine, and a constant)
    n = np.arange(len(x)); w = 2 * np.pi * f * n
    A = np.stack([np.cos(w), np.sin(w), np.ones(len(x))], 1); a, b, c = np.linalg.lstsq(A, x, rcond=None)[0]
    return np.arctan2(-b, a)

def signalchecks():
    cmd(124, 0); cmd(129, 0, 0); cmd(122, 4, 0); time.sleep(0.05) # downsample 0, plain edges, 1024 samples
    s = settings(0); tp = s[6] | s[7] << 8
    print('trigger point', tp)
    cmd(101); time.sleep(0.05) # (the rolling trigger: events whatever the threshold, for the baseline)
    ev = events(); cmd(102); time.sleep(0.25)
    if not all(ev): check(False, f'events with the rolling trigger: {[len(r) for r in ev]} bytes'); return
    span = lambda ev: min(max(x.max() - x.min() for x in chans(r)) for r in ev)
    burst = span(ev) <= 40
    if burst: # (a burst, between two: trigger on every channel near the baseline until an event has the signal)
        base = int(np.mean([np.median(chans(r)[c]) for r in ev for c in range(4)]))
        setchannels(0, 15); setchannels(1, 15)
        for t in (base - 20, base + 20, base - 40, base + 40):
            cmd(127, max(1, min(254, t))); time.sleep(0.02); ev = events()
            if all(ev) and span(ev) > 40: break
        setchannels(0, 0); setchannels(1, 0)
    sig = []; mids = []
    for b in range(nb):
        xs = chans(ev[b]); ptp = [x.max() - x.min() for x in xs]; c = int(np.argmax(ptp)); x = xs[c]
        lo, hi = np.percentile(x, 2), np.percentile(x, 98)
        print(f'board {b}: the signal on channel {c}: levels {lo:.0f} and {hi:.0f} (counts; the other channels\' spans '
              f'{[int(p) for i, p in enumerate(ptp) if i != c]})' + (' - clipped' if x.min() == 0 or x.max() == 255 else ''))
        sig.append(c); mids.append((lo + hi) / 2)
        check(hi - lo > 40, f'board {b}: a signal with a span of {hi - lo:.0f} counts (more than 40)')
    thr = int(round(sum(mids) / nb)); cmd(127, thr); time.sleep(0.02)
    hop = d.hopdelay[1] if d.hopdelay else None
    if hop is None: print('(the library didn\'t calibrate the chain: it needs firmware 32+)')
    off = {}; saved = {}
    for src in (1, 0):
        other = 1 - src
        ok = setchannels(src, 1 << sig[src]) and setchannels(other, 0)
        print(f'only board {src}\'s channel {sig[src]} triggers (threshold {thr}):')
        at = []; dd = []; dp = []; missing = 0; saved[src] = []
        for e in range(nev):
            ev = events()
            if not all(ev): missing += 1; continue
            ts, ds = crossings(chans(ev[src])[sig[src]], mids[src])
            to, do = crossings(chans(ev[other])[sig[other]], mids[other])
            if not len(ts) or not len(to): missing += 1; continue
            k = np.argmin(abs(ts - tp)); same = do == ds[k]
            if not same.any(): missing += 1; continue
            j = np.argmin(abs(np.where(same, to, 1e9) - ts[k]))
            at.append(ts[k] - tp); dd.append(to[j] - ts[k])
            xs_, xo_ = chans(ev[src])[sig[src]], chans(ev[other])[sig[other]]; f = fundamental(xs_)
            saved[src].append(np.stack([chans(ev[b])[sig[b]] for b in range(nb)]).astype(np.uint8))
            per = 1 / f; dt = (phase(xs_, f) - phase(xo_, f)) / (2 * np.pi * f) # (board other's waveform this much later)
            dp.append((dt + per / 2) % per - per / 2)
        check(ok and missing == 0, f'board {other} sent every event, triggered by board {src}, with the edge in both: {len(dd)} of {nev}')
        if not dd: continue
        at = np.array(at); dd = np.array(dd); dp = np.array(dp)
        check(at.max() - at.min() < 1.5, f'board {src}\'s edge at its trigger point: {at.min():+.2f} to {at.max():+.2f} samples from it')
        print(f'  the signal: {1000 / (8 * per):.4f} MHz; one edge each, interpolated: board {other}\'s minus board {src}\'s '
              f'{dd.mean():+.2f} samples (rms {dd.std():.2f}: a sharp edge can only be placed within a sample)')
        main = abs(dp - np.median(dp)) < 0.25; dm = dp[main] # (the events of the same moment in both; see below)
        check(main.mean() >= (1 if burst else 0.9), f'board {other}\'s waveform minus board {src}\'s, from their phases over the whole '
              f'event, the same in {main.sum()} of {len(dp)} events: {dm.mean():+.3f} samples ({8 * dm.mean():+.2f} ns), rms {dm.std():.3f}'
              + ('' if main.all() else f' (the others {", ".join(f"{v:+.2f}" for v in dp[~main][:8])})'))
        print('    ' + '  '.join(f'{v:+.2f}:{c}' for v, c in zip(*np.unique(np.round(dp * 4) / 4, return_counts=True))) + '  (to 1/4 sample: events)')
        off[src] = dm.mean()
        if hop is not None:
            res = (dm.mean() + hop) * 8
            check(abs(res) < 2, f'the library moves board {other}\'s trace {hop:g} samples later (its hop delay): the two are then {res:+.2f} ns apart')
    if len(off) == 2:
        rt = -(off[0] + off[1])
        check(abs(rt - round(rt)) < 0.25, f'the round trip, from the two: {rt:.2f} samples, a whole number ({round(rt)})')
        print(f'  so for a signal that reaches both boards at once, the traces are shown {abs(off[1]) * 8:.1f} ns apart when board 1 '
              f'triggers (board 0\'s {"earlier" if off[1] < 0 else "later"}), {abs(off[0]) * 8:.1f} ns when board 0 does')
    setchannels(0, 0); setchannels(1, 0)
    if opts.get('save'): # each direction's events: [event, board, sample] of the signal's channel, and the midpoints
        np.savez(opts['save'], src1=np.array(saved.get(1, [])), src0=np.array(saved.get(0, [])), tp=tp, mids=np.array(mids))
        print('saved the events in', opts['save'])

cmd(100); time.sleep(0.3); ser.reset_input_buffer()
if signal:
    try:
        print('firmware', d.minfirmwareversion, '(the lowest of the boards)') # (not 147 here: it resets the gain relays)
        for line in out.getvalue().splitlines():
            if 'chain calibration' in line: print(line)
        signalchecks()
    finally:
        for b in range(nb): cmd(53, b); ask(147) # (normal settings again)
        cmd(136, 2, 0x20, 0x13, 0xff, 0, 200); time.sleep(0.05) # the ADCs off
        ser.close()
    print('all checks OK' if nfail == 0 else f'{nfail} checks FAILED')
    sys.exit(1 if nfail else 0)
cmd(0); cmd(20 + nb - 1); time.sleep(0.02) # IDs 0 and 1, board 1 the last
vs = []
for b in range(nb): cmd(53, b); v = ask(147); vs.append(v[0] if v else None)
if None in vs or min(vs) < 32: print('needs firmware 32+ on both boards:', vs); sys.exit(1)
print('firmware', vs)
for c in ([136, 2, 0x20, 0x01, 0x00, 0, 200], [136, 2, 0x20, 0x13, 0x0f, 0, 200], # the ADCs on, and set up as the library does
          [131, 10, 90], [131, 8, 0], [131, 6, 16], [131, 4, 27], [131, 5, 27], [131, 1, 0], [131, 3, 0xb8]):
    cmd(*c); time.sleep(0.01)
cmd(131, 6, 0x50) # the test pattern (to every board): no SPI writes after this, so the ramps' offset stays put
cmd(124, 0); cmd(102); cmd(129, 0, 0); cmd(122, 4, 0); time.sleep(0.05) # downsample 0, normal triggering on plain edges, 1024 samples
s = settings(0); tp = s[6] | s[7] << 8 if s else None
print('trigger point', tp)

ramp = {}
for src in (1, 0):
    other = 1 - src
    ok = channels(src, True) and channels(other, False)
    print(f'only board {src}\'s channels trigger:')
    got = []; missing = 0
    for e in range(nev):
        ev = events()
        if not all(ev): missing += 1; continue
        n = [len(r) // 4 for r in ev]
        got.append([int(ev[b][tp]) for b in range(nb)]) # (channel 0's sample at the trigger point)
    check(ok and missing == 0, f'board {other} sent every event, triggered by board {src} over the connector: {len(got)} of {nev}')
    if not got: continue
    g = np.array(got)
    self_vals, other_vals = set(g[:, src]), set((g[:, other] - g[:, src]) % 256)
    check(len(self_vals) == 1, f'board {src} triggers at the same place on its ramp every time: values {sorted(int(x) for x in self_vals)}')
    check(len(other_vals) == 1, f'board {other}\'s ramp minus board {src}\'s at the trigger point, the same every time: {sorted(int(x) for x in other_vals)}')
    ramp[src] = (g[:, other] - g[:, src]) % 256
print('no channel triggers:')
ok = channels(0, False) and channels(1, False)
ev = events()
check(ok and not any(ev), f'no event comes ({[len(r) for r in ev]} bytes)')
if len(ramp) == 2:
    rt = sorted(set(((ramp[1][:, None] + ramp[0][None, :]) % 256).ravel().tolist()))
    rt = [x - 256 if x > 128 else x for x in rt]
    check(len(rt) == 1, f'the round trip (board 1 to 0, plus 0 to 1) is {rt} samples (8 ns each), the same in every event')
    if len(rt) == 1:
        print(f'  so a trigger takes about {rt[0] / 2:g} samples ({rt[0] * 4:g} ns) to reach the next board: a whole number of clocks each way,'
              f' which can differ by one (the boards\' clocks aren\'t in phase)')

for b in range(nb): cmd(53, b); ask(147) # (147 on every board: normal settings again)
cmd(131, 6, 0x10); cmd(136, 2, 0x20, 0x13, 0xff, 0, 200); time.sleep(0.05) # test pattern off, ADCs off
ser.close()
print('all checks OK' if nfail == 0 else f'{nfail} checks FAILED')
sys.exit(1 if nfail else 0)
