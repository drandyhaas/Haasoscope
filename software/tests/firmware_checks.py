"""Checks of the board's firmware over raw serial (no library), on a lone board.

usage: python firmware_checks.py PORT [all|i2c|reset|clock|spi|coincidence|slowadc|args|settings|wait|limits ...] [--boards=N]

  i2c     (v27+) bursts of host I2C writes (to the first MCP23017's DEFVALA register, which the board does not use)
          and of gain toggles (134), each checked by reading the register back; the LED blinker still gets written.
  reset   (v28+) 147 (the version request, which resets most settings) also sets the gain/oversampling relays.
  clock   (v27+) the clock-in watch (154), its self-test (155), and stray ID bytes (bare 1-9, and 50 n).
  spi     (v28+) a command right behind a 131 (SPI write to the ADCs) is not lost, and the writes take effect
          (the ADCs' test pattern on, then off again).
  coincidence (v28+) self-trigger coincidences (148/149/150) on the ADCs' test pattern, which fires all 4 channels at once.
  slowadc (v28+) the number of slow-ADC samples (120) is limited to 1-2047, so 0 or too many can't hang the board.
  args    (v29+) the number of samples to send (122) and the trigger point (121) are clamped whole: too big an
          argument gives the most there is, not what is left of it in 13 bits (8200 samples were 8 before).
  settings (v32+) the settings readback (157): its checksum, the values 147 resets to, and values sent.
  wait    (v32+) a command sent while the board waits for a trigger (asked for its event, with none coming) is
          taken at once, not lost: the settings show it.
  limits  (v32+) the arguments of 121, 123, 124, 125, 135, 136 and 145 are kept in range (157 shows what was kept).

Every check prints what it found and OK or FAIL; a check needing newer firmware than the board's is skipped. It turns
the ADCs on and sets them up first (firmware 32+ turns them off at startup), and off again at the end. The board is
left in its 147 (reset) state, with ID 0: start the GUI (or the library's init) afterwards.

With --boards=N, a chain of N boards on the first board's serial port: the checks run on each board in turn (as the
active board, its answers coming back through the boards before it), each a run of this script with --board=B. The
settings commands go to every board, so 147 is sent to every board where a check resets one, and in the coincidence
and trigger point checks the other boards' channels don't trigger (their ADCs' ramps aren't in step with this one's).
The clock check is the chain's: the first board is its own clock master and the others are clock slaves, and stay so
through stray ID bytes (each board then answers under its new ID) and the watch's self-test.
"""
import sys, time, random, subprocess
from serial import Serial

args = [a for a in sys.argv[1:] if not a.startswith('--')]
opts = dict((a[2:].split('=', 1) + ['1'])[:2] for a in sys.argv[1:] if a.startswith('--'))
port = args[0]
what = set(args[1:]) or {'all'}
nb = int(opts.get('boards', 1))
if nb > 1 and 'board' not in opts: # each board in turn, in a run of its own
    fails = 0
    for b in range(nb):
        print(f'== board {b} of {nb}', flush=True)
        fails += subprocess.call([sys.executable, __file__] + sys.argv[1:] + [f'--board={b}']) != 0
    print('all boards OK' if fails == 0 else f'{fails} boards FAILED')
    sys.exit(1 if fails else 0)
cur = int(opts.get('board', 0)) # the board checked (the active one)
ser = Serial(port, 1500000, timeout=0.5, stopbits=2)
nfail = 0

def drain():
    time.sleep(0.05); ser.reset_input_buffer()
def cmd(*b): ser.write(bytes(b))
def ask(*b, n=1):
    ser.reset_input_buffer(); cmd(*b); return ser.read(n)
def readall(): # until the line goes quiet
    r = b''
    while True:
        c = ser.read(65536)
        if not c: return r
        r += c
def version(): # (147 resets most settings: in a chain, on every board, so they all stay alike)
    r = None
    for b in range(nb):
        if nb > 1: cmd(53, b)
        a = ask(147)
        if b == cur: r = a
    if nb > 1: cmd(53, cur)
    return r[0] if r else None
def i2cread(chip, reg):
    # 146 sends back the byte its previous read got (the read itself takes a while): ask twice
    b = cur if nb > 1 else 200
    ask(146, chip, reg, b); time.sleep(0.005); r = ask(146, chip, reg, b); return r[0] if r else None
def i2cwrite(chip, reg, val):
    return bytes([136, 2, chip, reg, val, 0, 200])
def others_off(): # (in a chain) the other boards' channels don't trigger: the trigger comes from this board's
    for b in range(nb):
        if b != cur:
            for c in range(4): cmd(130, 4 * b + c)
evlen = None # the length of the last whole event read (see event)
def event(board=None): # prime, let the rolling trigger fire (within 0.2 s), read the board's event
    if board is None: board = cur
    ser.reset_input_buffer(); cmd(100); time.sleep(0.3)
    if v < 25: cmd(10 + board); return readall()
    # Checksummed readout (153), asked for again (the board sends the same event until it's primed again; channel 0's
    # sample 0 can differ on the first) until a copy is whole: the serial line can lose bytes (here a quarter of the
    # copies of a 32 KB event), and a 16-bit sum doesn't change when the bytes lost are zeros, as in a signal clipped at
    # code 0 (the ADC's top). So a copy with a good sum is taken if it's as long as the last event, or once two agree.
    global evlen
    copies = []; empty = 0
    for i in range(10):
        cmd(153, board); r = readall()
        if not r:
            empty += 1
            if empty == 3: break # (no event: no trigger came)
        elif len(r) > 2 and sum(r[:-2]) & 0xffff == r[-2] | r[-1] << 8:
            r = r[:-2]
            if len(r) == evlen or any(len(c) == len(r) and c[1:] == r[1:] for c in copies): evlen = len(r); return r
            copies.append(r)
    return b''
def check(ok, text):
    global nfail
    nfail += not ok
    print(('  OK    ' if ok else '  FAIL  ') + text)
def wanted(name, minversion):
    if not ({'all', name} & what): return False
    if v < minversion: print(f'{name}: skipped (needs firmware {minversion}+)'); return False
    print(f'{name}:'); return True

cmd(100); drain() # (completes anything half-sent)
cmd(0); cmd(20 + nb - 1); cmd(30 + cur); drain() # IDs from 0, the last board (a lone board: no trigger comes in from the right), and active
v = version()
if v is None: print('the board does not answer'); sys.exit(1)
print('firmware version', v, f'(board {cur} of {nb})' if nb > 1 else '')
# The ADCs on (their shutdown lines are on the first port expander's port B) and set up, as the library's init does
for c in ([136, 2, 0x20, 0x01, 0x00, 0, 200], [136, 2, 0x20, 0x13, 0x0f, 0, 200], # port B outputs, ADCs on, DC coupling
          [131, 10, 90], [131, 8, 0], [131, 6, 16], [131, 4, 27], [131, 5, 27], [131, 1, 0], [131, 3, 0xb8]): # ADC reset and setup (as setupadcs)
    cmd(*c); time.sleep(0.01)
drain()

if wanted('i2c', 27):
    random.seed(1)
    bad = 0; n = 100 # bursts of DEFVALA writes on chip 0x20, back to back: does the last one land?
    for i in range(n):
        vals = [random.randrange(256) for _ in range(random.randint(2, 4))]
        ser.write(b''.join(i2cwrite(0x20, 0x06, x) for x in vals))
        time.sleep(0.005)
        bad += (i2cread(0x20, 0x06) != vals[-1])
    check(bad == 0, f'{n} bursts of 2-4 I2C writes: last write missing in {bad}')
    bad = 0 # single writes with time between them (how the software sends them)
    for i in range(50):
        x = random.randrange(256); ser.write(i2cwrite(0x20, 0x06, x)); time.sleep(0.003)
        bad += (i2cread(0x20, 0x06) != x)
    check(bad == 0, f'50 single I2C writes: missing {bad}')
    cmd(*i2cwrite(0x20, 0x06, 0)); time.sleep(0.01)
    # gain toggles (134) back to back: the relays' port latch (OLATA: gain bits low nibble, oversampling high) must match
    cmd(134, 4 * cur); time.sleep(0.005); cmd(134, 4 * cur); time.sleep(0.005) # (writes the latch out, unchanged)
    base = i2cread(0x20, 0x14)
    state = base; bad = 0; n = 60
    for i in range(n):
        chans = [random.randrange(4) for _ in range(random.randint(1, 3))]
        ser.write(b''.join(bytes([134, 4 * cur + c]) for c in chans)) # (134's argument: the board's ID x 4 + the channel)
        for c in chans: state ^= (1 << c)
        time.sleep(0.005)
        bad += (i2cread(0x20, 0x14) != state)
    check(bad == 0, f'{n} bursts of 1-3 gain toggles: relay latch wrong after {bad}')
    for c in range(4): # put the gains back
        if (state ^ base) & (1 << c): cmd(134, 4 * cur + c); time.sleep(0.005)
    time.sleep(0.01); check(i2cread(0x20, 0x14) == base, 'gains put back')
    seen = set() # the LED blinker (io3 pulses every ~0.34 s) still gets written
    for i in range(12):
        seen.add(i2cread(0x21, 0x14)); time.sleep(0.1)
    check(len(seen - {None}) >= 2, 'LED/io port values seen over 1.2 s: ' + ' '.join(sorted(f'{x:08b}' for x in seen if x is not None)))

if wanted('reset', 28):
    version(); time.sleep(0.01)
    check(i2cread(0x20, 0x14) == 0x30, 'after 147 the relay latch is 0x30 (gains low, no oversampling)')
    cmd(134, 4 * cur + 1); time.sleep(0.01); g = i2cread(0x20, 0x14)
    check(g == 0x32, f'after toggling channel 1\'s gain it is 0x{g:02x} (expect 0x32)' if g is not None else 'read failed')
    version(); time.sleep(0.01); g = i2cread(0x20, 0x14)
    check(g == 0x30, f'after 147 again it is 0x{g:02x} (expect 0x30)' if g is not None else 'read failed')

if nb > 1 and wanted('clock', 27): # the chain's
    def chainstatus(): # each board's (clock-in seen, clock slave, self-test)
        out = []
        for b in range(nb):
            cmd(53, b); r = ask(154); out.append(None if not r else (r[0] & 1, (r[0] >> 1) & 1, (r[0] >> 2) & 1))
        cmd(53, cur); return out
    chain = [(0, 0, 0)] + [(1, 1, 0)] * (nb - 1)
    s = chainstatus(); check(s == chain, f'board 0 its own master, no clock coming in; the others clock slaves: {s}')
    cmd(155); time.sleep(0.01); s = chainstatus()
    check(s == [(1, 0, 1)] + [(1, 1, 1)] * (nb - 1), f'self-test on: every board watches its internal 25 MHz, and none switches its clock: {s}')
    cmd(155); time.sleep(0.01); s = chainstatus(); check(s == chain, f'self-test off: {s}')
    for x in [1, 3, 10 - nb]: # (stray ID bytes: board b gets x + b)
        cmd(x); time.sleep(0.05)
        got = [len(event(x + b)) for b in range(nb)]
        cmd(0); time.sleep(0.05); s = chainstatus()
        check(all(got) and s == chain, f'stray bare {x}: an event from each board under its new ID ({got} bytes); after 0, {s}')
    cmd(50, 4); time.sleep(0.05)
    got = [len(event(4 + b)) for b in range(nb)]
    cmd(0); time.sleep(0.05); s = chainstatus(); vv = version()
    check(all(got) and s == chain and vv == v, f'command 50 4: events under IDs 4 on ({got} bytes); after 0, {s}, version {vv}')

if nb == 1 and wanted('clock', 27):
    def status():
        r = ask(154); return r[0] if r else None
    def bits(s): return None if s is None else (s & 1, (s >> 1) & 1, (s >> 2) & 1) # clock-in seen, clock slave, self-test
    s = bits(status()); check(s == (0, 0, 0), f'lone board: clock-in seen / clock slave / self-test = {s}')
    cmd(155); time.sleep(0.01); s = bits(status())
    check(s == (1, 0, 1), f'self-test on (watching an internal 25 MHz): {s}')
    cmd(3); time.sleep(0.01); s = bits(status())
    check(s == (1, 0, 1), f'a stray bare 3 during the self-test does not switch the clock: {s}')
    cmd(155); time.sleep(0.01); s = bits(status()); check(s == (0, 0, 0), f'self-test off: {s}')
    cmd(155); time.sleep(0.01); version(); s = bits(status()); check(s == (0, 0, 0), f'147 turns the self-test off: {s}')
    for b in [1, 3, 9]:
        cmd(b); time.sleep(0.05)
        vv = version(); s = status()
        check(vv == v and s == 0, f'stray bare {b}: version {vv}, status {s}')
    cmd(50, 4); time.sleep(0.05); vv = version(); s = status()
    check(vv == v and s == 0, f'command 50 4: version {vv}, status {s}')
    cmd(7); time.sleep(0.05) # a stray ID byte mid-acquisition: the board keeps taking events, under its new ID
    r = event(7); check(len(r) > 0, f'after a stray 7, an event read as board 7: {len(r)} bytes')
    cmd(0); time.sleep(0.05); r = event()
    check(len(r) > 0, f'ID back to 0, an event read as board 0: {len(r)} bytes')

if wanted('spi', 28):
    def mad(a, b): # mean absolute difference of two events' samples
        n = min(len(a), len(b)); return sum(abs(x - y) for x, y in zip(a[:n], b[:n])) / max(n, 1)
    ref = event(); ref2 = event()
    check(len(ref) > 0 and len(ref) == len(ref2), f'two events: {len(ref)}, {len(ref2)} bytes; they differ by {mad(ref, ref2):.1f} on average (noise)')
    # the ADCs' test pattern on (131 6 0x50), with a version request right behind it, in the same write
    r = ask(131, 6, 0x50, 147); check(r == bytes([v]), f'a 147 right behind a 131 is answered: {list(r)}')
    pat = event(); check(mad(pat, ref) > 10, f'test pattern on: the event differs by {mad(pat, ref):.1f} on average')
    # several 131s back to back, ending with the pattern off again (131 6 0x10), then a version request
    r = ask(131, 6, 0x50, 131, 6, 0x10, 131, 1, 0x00, 147)
    check(r == bytes([v]), f'three 131s back to back, then 147: answered {list(r)}')
    back = event(); check(mad(back, ref) < 3 * mad(ref, ref2) + 2, f'test pattern off again: the event differs from the first by {mad(back, ref):.1f}')

if wanted('coincidence', 28):
    # The ADCs' test pattern is a ramp, the same on all 4 channels, which wraps (falls through any threshold) every
    # 128 samples on all of them at once. Normal triggering (not rolling), on plain edges (129 0 0), a coincidence
    # hold time (149) longer than that, and requiring 3 more channels (148 3).
    def triggered(): # prime, and ask for the event: it only comes if the board triggered within its 2 s wait
        ser.reset_input_buffer(); cmd(100); time.sleep(0.05); cmd(153, cur); r = readall()
        if not r: time.sleep(2.1) # (the board ignores commands while it waits)
        ser.reset_input_buffer(); return len(r) > 0
    cmd(131, 6, 0x50); cmd(102); cmd(129, 0, 0); cmd(149, 200); cmd(148, 3); others_off(); time.sleep(0.02)
    check(triggered(), '4 channels, 3 more required: triggers (each sees the 3 others)')
    cmd(150); time.sleep(0.02) # allow the same channel (firing earlier) to count too: 4 count
    check(triggered(), '4 channels, 3 more required, same channel counts too: triggers (4 count; firmware 27 never did)')
    cmd(130, 4 * cur + 3); time.sleep(0.02) # trigger on channels 0-2 only
    check(triggered(), '3 channels, 3 more required, same channel counts too: triggers (3 count)')
    cmd(150); time.sleep(0.02)
    check(not triggered(), '3 channels, 3 more required: does not trigger (only 2 others)')
    version(); cmd(131, 6, 0x10); time.sleep(0.02) # (147 resets the trigger settings) test pattern off

if wanted('slowadc', 28):
    for a, b, n in [(0, 100, 100), (0, 0, 1), (8, 0, 2047), (255, 255, 2047), (0, 6, 6)]:
        cmd(120, a, b); time.sleep(0.01)
        for t in range(3): # (the serial chip loses bytes now and then, about 1 answer in 20 this long, and 110's has no checksum: ask again)
            ser.reset_input_buffer(); cmd(110); time.sleep(0.1 + n * 2e-5); r = readall()
            if len(r) == 2 * n: break
        vv = version()
        check(len(r) == 2 * n and vv == v, f'120 {a} {b}: {len(r)} bytes (expect {2 * n}{", asked %d times" % (t + 1) if t else ""}), then version {vv}')

if wanted('args', 29):
    for a, b, n in [(2, 0, 512), (0x20, 0x00, 8192), (0x20, 0x08, 8192), (0xff, 0xff, 8192)]:
        cmd(122, a, b); time.sleep(0.01); r = event()
        check(len(r) == 4 * n, f'122 {a} {b} ({256 * a + b} samples): an event of {len(r)} bytes (expect {4 * n})')
    # The trigger point (121) is where the trigger lands in the event: triggering on the ADCs' test pattern (a ramp
    # that wraps every 128 samples), it sets where the ramp wraps in the event, mod 128 samples.
    cmd(122, 0, 0); cmd(131, 6, 0x50); cmd(102); cmd(129, 0, 0); others_off(); time.sleep(0.02) # all samples, normal triggering
    def wrapphase(tp):
        cmd(121, tp >> 8, tp & 255); time.sleep(0.01)
        for i in range(3): # (now and then the first event in normal triggering doesn't come)
            r = event(); ch = r[:len(r) // 4]
            w = [i for i in range(1, len(ch)) if ch[i] < ch[i - 1] - 64]
            if w: return w[0] % 128
    top, big, wrapped = wrapphase(8176), wrapphase(9000), wrapphase(9000 % 8192)
    check(top is not None and big == top and wrapped != top,
          f'121 9000 lands where 121 8176 (the most) does: ramp wraps at {big} and {top} (mod 128), not at {wrapped} as 121 808 does')
    low, four = wrapphase(8192 + 2), wrapphase(4)
    check(low is not None and low == top and four != top, f'121 8194 is the most too, not 2 (or 4): wraps at {low}, not {four}')
    version(); cmd(131, 6, 0x10); time.sleep(0.02) # (147 resets the trigger settings) test pattern off

def settings(): # 157: the 24 setting bytes, or None if they don't come whole
    ser.reset_input_buffer(); cmd(157); r = ser.read(26)
    if len(r) == 26 and sum(r[:24]) & 0xffff == r[24] | r[25] << 8: return r[:24]
    return None
def u16(r, i): return r[i] | r[i + 1] << 8

if wanted('settings', 32):
    version(); s = settings()
    check(s is not None, '157 sends 24 bytes and their sum')
    if s is not None:
        got = dict(thresholds=(s[1], s[2]), channels_type=s[3], point=u16(s, 6), sent=u16(s, 8), timebase=s[10],
                   skip_blocks=s[11], speed=s[12], delay=u16(s, 13), flags=s[15], gain_oversamp=s[16], lockin=u16(s, 17))
        want = dict(thresholds=(0x80, 0xff), channels_type=0xf1, point=2048, sent=0, timebase=1, skip_blocks=4, speed=5,
                    delay=0, flags=1, gain_oversamp=3, lockin=0)
        for k in want: check(got[k] == want[k], f'after 147, {k} is {got[k]} (expect {want[k]})')
    cmd(127, 0x42); cmd(122, 1, 44); cmd(124, 3); cmd(135, 0, 7); cmd(143); cmd(129, 0x20, 0x05); time.sleep(0.02)
    s = settings()
    check(s is not None and (s[1], u16(s, 8), s[10], u16(s, 13), s[15] >> 7, u16(s, 4)) == (0x42, 300, 3, 7, 1, 0x2005),
          f'157 shows what was sent (threshold, samples, timebase, delay, high-res, time over threshold): '
          f'{(s[1], u16(s, 8), s[10], u16(s, 13), s[15] >> 7, hex(u16(s, 4))) if s else None}')
    version()

if wanted('wait', 32):
    # no rolling trigger, and no channel triggering: nothing fires (not 57: a board then triggers only from its trigger
    # input on the right, which on a lone board isn't connected, and fires now and then)
    version(); cmd(102); cmd(131, 6, 0x10)
    for c in range(4 * nb): cmd(130, c) # (every board's channels)
    time.sleep(0.02)
    ser.reset_input_buffer(); cmd(100); time.sleep(0.05); cmd(153, cur); time.sleep(0.1) # it waits for a trigger (up to 2 s)
    t0 = time.time(); cmd(127, 0x37); cmd(157); r = ser.read(26); dt = time.time() - t0
    ok = len(r) == 26 and sum(r[:24]) & 0xffff == r[24] | r[25] << 8
    check(ok and r[1] == 0x37 and dt < 0.5, f'127 then 157 while it waits: {len(r)} bytes in {dt:.2f} s, '
          f'threshold {r[1] if ok else None} (expect 26 bytes at once, threshold {0x37})')
    time.sleep(2.2); extra = readall()
    check(not extra, f'no event comes afterwards ({len(extra)} bytes)')
    version()

if wanted('limits', 32):
    version()
    def after(*c):
        cmd(*c); time.sleep(0.02); return settings()
    s = after(123, 20); check(s is not None and s[11] >> 4 == 12, f'123 20 keeps {s[11] >> 4 if s else None} (expect 12)')
    s = after(124, 30); check(s is not None and s[10] == 22, f'124 30 keeps {s[10] if s else None} (expect 22)')
    s = after(125, 40); check(s is not None and s[12] == 30, f'125 40 keeps {s[12] if s else None} (expect 30)')
    version()
    s = after(135, 0x10, 0); check(s is not None and u16(s, 13) == 1000, f'135 4096 keeps {u16(s, 13) if s else None} (expect 1000)')
    for n in (0, 6, 7):
        s = after(145, n); check(s is not None and s[11] & 7 == 4, f'145 {n} is ignored: {s[11] & 7 if s else None} channels (expect 4)')
    cmd(122, 0, 100); time.sleep(0.01)
    for tp, want in ((200, 84), (1, 4), (50, 50)):
        s = after(121, tp >> 8, tp & 255); check(s is not None and u16(s, 6) == want, f'121 {tp} with 100 samples sent keeps {u16(s, 6) if s else None} (expect {want})')
    cmd(122, 0, 10); time.sleep(0.01)
    s = after(121, 0, 9); check(s is not None and u16(s, 6) == 5, f'121 9 with 10 samples sent keeps {u16(s, 6) if s else None} (expect 5, the middle)')
    before = i2cread(0x20, 0x06) # (DEFVALA of the first I/O expander, unused by the board)
    for n in (0, 4, 255): cmd(136, n, 0x20, 0x06, 0x5a, 0, 200) # a bad byte count: ignored
    time.sleep(0.05); vv = version(); afterwards = i2cread(0x20, 0x06)
    check(vv == v and afterwards == before, f'136 with 0, 4 or 255 bytes is ignored: register {before} then {afterwards}, version {vv}')
    version()

cmd(136, 2, 0x20, 0x13, 0xff, 0, 200); cmd(0); drain() # the ADCs off again (so the board doesn't sit there heating)
print('all checks OK' if nfail == 0 else f'{nfail} checks FAILED')
ser.close()
sys.exit(1 if nfail else 0)
