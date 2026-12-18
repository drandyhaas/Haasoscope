"""Check of the board's lock-in sums (firmware 27+, command 138) against the same sums done here on the event itself,
on a lone board.

usage: python lockin_check.py PORT [--boards=N]

The library's init sets the channels' offsets first, then everything is raw serial. The ADCs' test pattern (a ramp on
every channel) is the signal, as without an input the channels are nearly flat and the sums are all 0. After a 147
reset the event is the whole RAM, 4 x 8192 samples, from the same start address the lock-in used; the 16 bytes ahead
of it are the lock-in results: r1 and r2 (signed) and the means of channels 2 and 3.
With firmware 32+ the lock-in is over the samples sent: it is also checked with 512 of them, read out with 153, which
then sends the 16-bit sum of the lock-in bytes after them (and of the event bytes after the event).
Only serial readout: USB2 ports are not opened. The board is left in its 147 (reset) state. With --boards=N, a chain of
N boards on the first board's serial port: each board's lock-in, checked against its own event.
"""
import os, sys, time, io, contextlib
import numpy as np
sw = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, sw); os.chdir(sw)
import libs.HaasoscopeLibQt as H

args = [a for a in sys.argv[1:] if not a.startswith('--')]
opts = dict((a[2:].split('=', 1) + ['1'])[:2] for a in sys.argv[1:] if a.startswith('--'))
port = args[0]; nb = H.num_board = int(opts.get('boards', 1))
d = H.Haasoscope(); d.serport = port
d.openusbports = lambda: False # serial readout only
d.openfastusbports = lambda: False
with contextlib.redirect_stdout(io.StringIO()):
    ok = d.setup_connections() and d.init()
if not ok: print('could not set up the board'); sys.exit(1)
if d.minfirmwareversion < 27: print('needs firmware 27+ (lock-in over all 8192 samples)'); sys.exit(1)
ser = d.ser
nfail = 0
def cmd(*b): ser.write(bytes(b))
def readn(n):
    r = b''
    while len(r) < n:
        c = ser.read(n - len(r))
        if not c: break
        r += c
    return r
def s32(x): return x - 2**32 if x >= 2**31 else x

cmd(100); time.sleep(0.05); ser.reset_input_buffer()
vs = []
for bd in range(nb): ser.reset_input_buffer(); cmd(53, bd); cmd(147); v = ser.read(1); vs.append(v[0] if v else None)
print('firmware', vs[0] if nb == 1 else vs)
cmd(124, 2) # downsample 2 (the software's lock-in minimum)
cmd(131, 6, 0x50); time.sleep(0.02) # the ADCs' test pattern
cases = [(8192, 100), (8192, 977)] + ([(512, 100), (512, 30)] if d.minfirmwareversion >= 32 else [])
for bd in range(nb):
    cmd(53, bd); on = f'board {bd}: ' if nb > 1 else ''
    for N, shift in cases:
        cmd(122, 0, 0) if N == 8192 else cmd(122, N >> 8, N & 255)
        cmd(138, shift >> 8, shift & 255)
        crc = N != 8192 # (153: the sums come too)
        nl = 16 + (2 if crc else 0); nev = 4 * N + (2 if crc else 0)
        for attempt in range(5): # (the serial line can lose bytes: then just take another event)
            time.sleep(0.05); ser.reset_input_buffer()
            cmd(100); time.sleep(0.3); cmd(153, bd) if crc else cmd(10 + bd) # rolling trigger: an event within 0.2 s
            r = readn(nl + nev)
            if len(r) == nl + nev and (not crc or (sum(r[nl:-2]) & 0xffff == r[-2] | r[-1] << 8)): break
            time.sleep(0.3)
        else: print(f'  FAIL  {on}{N} samples, shift {shift}: no complete event'); nfail += 1; continue
        if crc:
            good = sum(r[:16]) & 0xffff == r[16] | r[17] << 8
            nfail += not good
            print(f'  {"OK  " if good else "FAIL"}  {on}{N} samples, shift {shift}: the lock-in bytes\' sum is {"right" if good else "wrong"}')
            r = r[:16] + r[18:-2]
        b = np.frombuffer(r, dtype=np.uint8)
        f = [int.from_bytes(r[i:i + 4], 'little') for i in range(0, 16, 4)]
        r1, r2, m2, m3 = s32(f[0]), s32(f[1]), f[2], f[3]
        c2 = b[16 + 2 * N:16 + 3 * N].astype(np.int64); c3 = b[16 + 3 * N:16 + 4 * N].astype(np.int64)
        om2, om3 = int(c2.sum()) // N, int(c3.sum()) // N
        k = np.arange(shift + 1, N - shift)
        or1 = int(((c2[k] - om2) * (c3[k] - om3)).sum())
        or2 = int(((c2[k] - om2) * (c3[k - shift] - om3)).sum())
        ok = (m2, m3, r1, r2) == (om2, om3, or1, or2) and r1 != 0 and r2 != 0
        nfail += not ok
        print(f'  {"OK  " if ok else "FAIL"}  {on}{N} samples, shift {shift}: means board {m2} {m3}, here {om2} {om3} | r1 board {r1}, '
              f'here {or1} | r2 board {r2}, here {or2} (channel 2, 3 rms {c2.std():.1f}, {c3.std():.1f})')
cmd(138, 0, 0); cmd(124, 0); cmd(131, 6, 0x10); time.sleep(0.05) # (test pattern off)
for bd in range(nb): cmd(53, bd); cmd(147); time.sleep(0.05)
ser.reset_input_buffer()
cmd(136, 2, 0x20, 0x13, 0xff, 0, 200); time.sleep(0.05) # the ADCs off (as the library's cleanup leaves them)
ser.close()
print('all checks OK' if nfail == 0 else f'{nfail} checks FAILED')
sys.exit(1 if nfail else 0)
