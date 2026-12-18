"""A clock-slave board losing its clock (issue 90, firmware 30+): a chain of 2 boards, each with its USB2 hat (35+).

usage: python pll_unlock_check.py

The second board runs on the first board's clock. This sets settings away from init's (downsample, trigger threshold,
averaging, a gain relay on the second board), reads the second board's settings (157) and its PLL loss-of-lock count
(156), and reboots the first board alone (164 1: it reconfigures from its image 1, as the firmware updater does), which
stops the second board's clock for a moment. Then, sending the second board nothing else first:
- it answers 157, with every setting as before;
- its PLL counted the unlock;
- the first board's settings are its power-up ones (it really rebooted);
- the second board's 50 MHz clock still counts 50e6 cycles a second.
Slow USB2 (the hats' serial ports). The ADCs are turned off at the end (the cleanup).
"""
import os, sys, io, contextlib, time
sw = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, sw); os.chdir(sw)
import libs.HaasoscopeLibQt as H
H.num_board = 2
def quiet(f, *a):
    with contextlib.redirect_stdout(io.StringIO()): return f(*a)
nfail = 0
def check(ok, text):
    global nfail
    nfail += not ok
    print(('  OK    ' if ok else '  FAIL  ') + text, flush=True)
def clock(d, b): # (cycles, PLL loss-of-lock count) from board b's 156, or None
    d.ser.write(bytes([53, b])); d.ser.write(bytes([156])); r = d.ser.read(6)
    return (int.from_bytes(r[:4], 'little'), r[4]) if len(r) == 6 and (sum(r[:5]) & 255) == r[5] else None
d = H.Haasoscope(); d.autofastusb = False # (slow USB2: the hats' serial ports)
try:
    with contextlib.redirect_stdout(io.StringIO()): ok = d.setup_connections() and d.init()
    check(ok and d.hatlink, f'init over the hats, firmware {d.minfirmwareversion}')
    quiet(d.telldownsample, 4); quiet(d.settriggerthresh, 100); quiet(d.togglehighres); quiet(d.tellswitchgain, 1)
    time.sleep(0.05)
    a1, a0 = d.readsettings(1), d.readsettings(0); c1 = clock(d, 1)
    print('  board 1 before:', {k: a1[k] for k in ('downsample', 'trigthresh', 'highres', 'gain', 'rolling', 'id')}, 'PLL unlocks', c1 and c1[1])
    d.ser.write(bytes([53, 0])); d.ser.write(bytes([164, 1, 254])) # (board 0 reconfigures from its image 1)
    time.sleep(3)
    b1 = d.readsettings(1); c1b = clock(d, 1)
    check(b1 is not None, 'board 1 answers 157 after board 0 rebooted')
    if b1:
        diff = {k: (a1[k], b1[k]) for k in a1 if a1[k] != b1[k]}
        check(not diff, f'board 1 kept all {len(a1)} settings' + (f': changed {diff}' if diff else ''))
    check(c1b is not None and c1 is not None and c1b[1] > c1[1], f'board 1 counted the unlock: PLL unlocks {c1 and c1[1]} -> {c1b and c1b[1]}')
    b0 = d.readsettings(0)
    check(b0 is not None and (b0['downsample'], b0['trigthresh'], b0['highres']) != (a0['downsample'], a0['trigthresh'], a0['highres']),
          f'board 0 rebooted: its settings are its power-up ones (downsample {b0 and b0["downsample"]}, threshold {b0 and b0["trigthresh"]})')
    def timed(): # (cycles, PLL count, when the board counted: the middle of the round trip, and its half-width)
        t0 = time.perf_counter(); c = clock(d, 1); t1 = time.perf_counter()
        return c and (c[0], c[1], (t0 + t1) / 2, (t1 - t0) / 2)
    t = timed(); time.sleep(1); u = timed()
    if t and u:
        n = (u[0] - t[0]) % 2**32; dt = u[2] - t[2]; tol = 50e6 * (t[3] + u[3]) + 200e-6 * n
        check(abs(n - 50e6 * dt) < tol, f'board 1 clock after: {n} cycles in {dt:.4f} s ({n / dt / 1e6:.4f} MHz, to within {tol / dt / 1e6:.4f})')
    else: check(False, 'board 1 clock after: no answer to 156')
finally:
    quiet(d.cleanup)
print('all checks OK' if nfail == 0 else f'{nfail} checks FAILED')
sys.exit(1 if nfail else 0)
