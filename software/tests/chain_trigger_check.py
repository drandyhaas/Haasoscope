"""Triggers between boards (issue 90): a chain of 2 boards on the first board's serial port, raw serial, firmware 32+.

usage: python chain_trigger_check.py PORT [nevents]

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
"""
import sys, time
import numpy as np
from serial import Serial

port = sys.argv[1]; nev = int(sys.argv[2]) if len(sys.argv) > 2 else 20
ser = Serial(port, 1500000, timeout=0.5, stopbits=2)
nb = 2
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
def events(): # prime once, then each board's event (checksummed, re-requested if the line lost bytes); b'' if none came
    ser.reset_input_buffer(); cmd(100); time.sleep(0.05)
    out = []
    for b in range(nb):
        r = b''
        for i in range(4):
            cmd(153, b); r = readall()
            if len(r) > 2 and sum(r[:-2]) & 0xffff == r[-2] | r[-1] << 8: r = r[:-2]; break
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

cmd(100); time.sleep(0.3); ser.reset_input_buffer()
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
