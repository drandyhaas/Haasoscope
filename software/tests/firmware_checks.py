"""Checks of the board's firmware over raw serial (no library), on a lone board.

usage: python firmware_checks.py PORT [all|i2c|reset|clock|spi|coincidence|slowadc|args ...]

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

Every check prints what it found and OK or FAIL; a check needing newer firmware than the board's is skipped. The
board is left in its 147 (reset) state, with ID 0: start the GUI (or the library's init) afterwards.
"""
import sys, time, random
from serial import Serial

port = sys.argv[1]
what = set(sys.argv[2:]) or {'all'}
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
def version():
    r = ask(147); return r[0] if r else None
def i2cread(chip, reg):
    # 146 sends back the byte its previous read got (the read itself takes a while): ask twice
    ask(146, chip, reg, 200); time.sleep(0.005); r = ask(146, chip, reg, 200); return r[0] if r else None
def i2cwrite(chip, reg, val):
    return bytes([136, 2, chip, reg, val, 0, 200])
def event(board=0): # prime, let the rolling trigger fire (within 0.2 s), read the board's event
    ser.reset_input_buffer(); cmd(100); time.sleep(0.3)
    if v < 25: cmd(10 + board); return readall()
    for i in range(5): # checksummed readout (153): the serial line can lose bytes, so re-request until it's whole
        cmd(153, board); r = readall()
        if len(r) > 2 and sum(r[:-2]) & 0xffff == r[-2] | r[-1] << 8: return r[:-2]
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
cmd(0); cmd(20); cmd(30); drain() # ID 0, the last board (a lone board: no trigger comes in from the right), and active
v = version()
if v is None: print('the board does not answer'); sys.exit(1)
print('firmware version', v)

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
    cmd(134, 0); time.sleep(0.005); cmd(134, 0); time.sleep(0.005) # (writes the latch out, unchanged)
    base = i2cread(0x20, 0x14)
    state = base; bad = 0; n = 60
    for i in range(n):
        chans = [random.randrange(4) for _ in range(random.randint(1, 3))]
        ser.write(b''.join(bytes([134, c]) for c in chans))
        for c in chans: state ^= (1 << c)
        time.sleep(0.005)
        bad += (i2cread(0x20, 0x14) != state)
    check(bad == 0, f'{n} bursts of 1-3 gain toggles: relay latch wrong after {bad}')
    for c in range(4): # put the gains back
        if (state ^ base) & (1 << c): cmd(134, c); time.sleep(0.005)
    time.sleep(0.01); check(i2cread(0x20, 0x14) == base, 'gains put back')
    seen = set() # the LED blinker (io3 pulses every ~0.34 s) still gets written
    for i in range(12):
        seen.add(i2cread(0x21, 0x14)); time.sleep(0.1)
    check(len(seen - {None}) >= 2, 'LED/io port values seen over 1.2 s: ' + ' '.join(sorted(f'{x:08b}' for x in seen if x is not None)))

if wanted('reset', 28):
    version(); time.sleep(0.01)
    check(i2cread(0x20, 0x14) == 0x30, 'after 147 the relay latch is 0x30 (gains low, no oversampling)')
    cmd(134, 1); time.sleep(0.01); g = i2cread(0x20, 0x14)
    check(g == 0x32, f'after toggling channel 1\'s gain it is 0x{g:02x} (expect 0x32)' if g is not None else 'read failed')
    version(); time.sleep(0.01); g = i2cread(0x20, 0x14)
    check(g == 0x30, f'after 147 again it is 0x{g:02x} (expect 0x30)' if g is not None else 'read failed')

if wanted('clock', 27):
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
        ser.reset_input_buffer(); cmd(100); time.sleep(0.05); cmd(153, 0); r = readall()
        if not r: time.sleep(2.1) # (the board ignores commands while it waits)
        ser.reset_input_buffer(); return len(r) > 0
    cmd(131, 6, 0x50); cmd(102); cmd(129, 0, 0); cmd(149, 200); cmd(148, 3); time.sleep(0.02)
    check(triggered(), '4 channels, 3 more required: triggers (each sees the 3 others)')
    cmd(150); time.sleep(0.02) # allow the same channel (firing earlier) to count too: 4 count
    check(triggered(), '4 channels, 3 more required, same channel counts too: triggers (4 count; firmware 27 never did)')
    cmd(130, 3); time.sleep(0.02) # trigger on channels 0-2 only
    check(triggered(), '3 channels, 3 more required, same channel counts too: triggers (3 count)')
    cmd(150); time.sleep(0.02)
    check(not triggered(), '3 channels, 3 more required: does not trigger (only 2 others)')
    version(); cmd(131, 6, 0x10); time.sleep(0.02) # (147 resets the trigger settings) test pattern off

if wanted('slowadc', 28):
    for a, b, n in [(0, 100, 100), (0, 0, 1), (8, 0, 2047), (255, 255, 2047), (0, 6, 6)]:
        cmd(120, a, b); time.sleep(0.01)
        ser.reset_input_buffer(); cmd(110); time.sleep(0.1 + n * 2e-5); r = readall(); vv = version()
        check(len(r) == 2 * n and vv == v, f'120 {a} {b}: {len(r)} bytes (expect {2 * n}), then version {vv}')

if wanted('args', 29):
    for a, b, n in [(2, 0, 512), (0x20, 0x00, 8192), (0x20, 0x08, 8192), (0xff, 0xff, 8192)]:
        cmd(122, a, b); time.sleep(0.01); r = event()
        check(len(r) == 4 * n, f'122 {a} {b} ({256 * a + b} samples): an event of {len(r)} bytes (expect {4 * n})')
    # The trigger point (121) is where the trigger lands in the event: triggering on the ADCs' test pattern (a ramp
    # that wraps every 128 samples), it sets where the ramp wraps in the event, mod 128 samples.
    cmd(122, 0, 0); cmd(131, 6, 0x50); cmd(102); cmd(129, 0, 0); time.sleep(0.02) # all samples, normal triggering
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

cmd(0); drain()
print('all checks OK' if nfail == 0 else f'{nfail} checks FAILED')
ser.close()
sys.exit(1 if nfail else 0)
