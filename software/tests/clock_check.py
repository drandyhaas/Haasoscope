"""Check the board's 50 MHz clock against the PC's clock, and whether its PLL loses lock.

usage: python clock_check.py PORT [seconds]

A flaky oscillator (e.g. from a bad solder joint, which has happened on a board) makes the board's clocks wander or
drop out, and its PLL lose lock. The serial port runs on that clock, so it then also garbles or loses bytes in both
directions, and the board can seem deaf for a while.

This reads the board's count of its 50 MHz clock's cycles (156) about once a second, for 10 s by default, and
compares the cycles counted in each second with 50e6. The PC times each read from sending 156 to receiving the
reply, so it knows when the board took its count only to within that round trip (about a ms over USB); at each point
it uses the quickest of a few reads. It also prints how many replies were lost or garbled: the state of the serial
link.

Checks (needs firmware 31+):
- each interval of about 1 s has 50e6 cycles per second, to within the reads' timing and 200 ppm (the two crystals);
- so does the whole run (to within a tighter range);
- the PLL didn't lose lock during the run.
"""
import sys, time
from serial import Serial
port = sys.argv[1]; dur = float(sys.argv[2]) if len(sys.argv) > 2 else 10
F = 50e6; TOL = 200e-6

ser = Serial(port, 1500000, timeout=0.02, stopbits=2)
time.sleep(0.1); ser.reset_input_buffer()
nread = nlost = nbad = 0

def read156(): # (cycles, PLL loss-of-lock count, time sent, time received), or None if the reply was lost or garbled
    global nread, nlost, nbad
    ser.reset_input_buffer()
    t0 = time.perf_counter(); ser.write(bytes([156]))
    r = b''
    while len(r) < 6 and time.perf_counter() - t0 < 0.05: r += ser.read(6 - len(r))
    t1 = time.perf_counter(); nread += 1
    if len(r) < 6: nlost += 1; return None
    if sum(r[:5]) & 0xff != r[5]: nbad += 1; return None
    return int.from_bytes(r[:4], 'little'), r[4], t0, t1

def point(tries=6): # the quickest of a few good reads
    got = [x for x in (read156() for i in range(tries)) if x]
    return min(got, key=lambda x: x[3] - x[2]) if got else None

v = None
for i in range(10):
    ser.reset_input_buffer(); ser.write(bytes([147])); r = ser.read(1)
    if r: v = r[0]; break
    time.sleep(0.1)
if v is None: print('the board does not answer'); sys.exit(1)
if v < 31: print('needs firmware 31+, the board has', v); sys.exit(1)
print('firmware version', v)

nfail = 0
def check(ok, text):
    global nfail
    nfail += not ok
    print(('  OK    ' if ok else '  FAIL  ') + text, flush=True)

def compare(a, b): # the cycles counted from a to b against what the PC's clock says, allowing for the reads' timing
    n = (b[0] - a[0]) % 2**32
    lo = F * (b[2] - a[3]) * (1 - TOL); hi = F * (b[3] - a[2]) * (1 + TOL)
    dt = (b[2] + b[3]) / 2 - (a[2] + a[3]) / 2
    ppm = (n / dt / F - 1) * 1e6; err = ((a[3] - a[2]) + (b[3] - b[2])) / 2 / dt * 1e6
    return lo <= n <= hi, n, dt, ppm, err

points = []; t = time.perf_counter()
while time.perf_counter() - t < dur + 0.5:
    p = point()
    if p: points.append(p)
    else: print('  (no good reply at this point)')
    time.sleep(max(0, 1.0 - (time.perf_counter() - t) % 1.0))
ser.close()

print(f'serial link: {nread} reads, {nlost} replies lost, {nbad} garbled')
if len(points) < 2: print('too few readings'); sys.exit(1)
print(f'the PLL had lost lock {points[0][1]} times since power-up')
print('  interval   cycles counted   MHz          vs 50 MHz')
good = True
for a, b in zip(points, points[1:]):
    ok, n, dt, ppm, err = compare(a, b)
    good &= ok
    print(f'  {dt:6.3f} s  {n:14,d}   {n / dt / 1e6:10.6f}   {ppm:+8.0f} ppm (+-{err:.0f})' + ('' if ok else '   <- off'))
check(good, 'every interval has 50e6 cycles per second (to within the reads\' timing and 200 ppm)')
check(len(points) >= dur / 2, f'readings at {len(points)} of the {int(dur) + 1} points')
ok, n, dt, ppm, err = compare(points[0], points[-1])
check(ok, f'over the whole {dt:.1f} s: {n / dt / 1e6:.6f} MHz, {ppm:+.0f} ppm (+-{err:.0f}) from 50 MHz')
if points[0][1] == 255: # (the count stops at 255: a loss during the run wouldn't show)
    check(False, 'the PLL lost lock 255 or more times since power-up (the count stops there), so losses during the run '
                 'can\'t be seen: a sign of a flaky clock. Cycle the board\'s power and run this again')
else: check(points[-1][1] == points[0][1], f'the PLL didn\'t lose lock during the run (count {points[0][1]} -> {points[-1][1]})')
print('all checks OK' if nfail == 0 else f'{nfail} checks FAILED')
sys.exit(1 if nfail else 0)
