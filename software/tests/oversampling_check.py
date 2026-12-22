"""Check of the library's oversampling (two ADCs merged into one trace) and over-oversampling (four), on made-up data:
no hardware needed.

usage: python oversampling_check.py

The ADC samples are bytes 0-255, held as int8 (so 128-255 read as negative): the merging must work on the bytes, and
clip rather than wrap a value that the gain/offset matching pushes past 0 or 255 (which would draw a sample at the
opposite rail). A flat channel (rms 0) must not give NaNs. And the two ADCs' samples must be merged in the order they
were taken in, which isn't the same for firmware before 18 (v8 boards) and since.
"""
import os, sys, warnings
import numpy as np
sw = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, sw)
import libs.HaasoscopeLibQt as H

class Data(H.Haasoscope): # just the event data, without a board
    def __init__(self, ydata):
        self.ydata = [np.asarray(y, dtype=np.int8) for y in ydata]; self.num_samples = len(ydata[0])

def samples(v): return np.asarray(np.clip(np.rint(v), 0, 255), dtype=np.uint8).view(np.int8) # bytes as the board sends them
def tobytes(y): return np.asarray(y).view(np.uint8).astype(int)
def jumps(y): return int((np.abs(np.diff(y)) > 200).sum()) # a wrapped sample shows as a jump of > 200 to its neighbours
nfail = 0
def check(ok, text):
    global nfail
    nfail += not ok
    print(('  OK    ' if ok else '  FAIL  ') + text)
def run(fn, ydata, fw=39):
    d = Data(ydata); d.minfirmwareversion = fw
    with warnings.catch_warnings(record=True) as w:
        warnings.simplefilter('always')
        if fn == 'oversample': d.oversample(0, 2)
        else: d.overoversample(0, 1)
    return d, [str(x.message) for x in w]

rng = np.random.default_rng(1); ns = 512; t = np.arange(ns); zero = np.zeros(ns)
print('oversampling (channels 0 and 2 merged):')
# two ADCs seeing the same mid-scale sine, with slightly different gains and offsets: matched, then interleaved
a = samples(128 + 40 * np.sin(t / 7.) + rng.normal(0, 1, ns)); c = samples(126 + 44 * np.sin(t / 7. + 0.2) + rng.normal(0, 1, ns))
d, w = run('oversample', [a, zero, c, zero])
m = np.concatenate([tobytes(d.ydata[0]), tobytes(d.ydata[2])]); ev, od = m[0::2], m[1::2] # (from channel 2, channel 0)
check(abs(ev.mean() - od.mean()) < 0.5 and abs(ev.std() - od.std()) < 0.5 and jumps(m) == 0 and not w,
      f'mid-scale sine: halves now have means {ev.mean():.1f} / {od.mean():.1f}, rms {ev.std():.1f} / {od.std():.1f}, '
      f'jumps {jumps(m)}, warnings {len(w)}')
for name, a, c in [('one ADC clipped at the rails', samples(np.clip(128 + 140 * np.sin(t / 7.), 0, 255)), samples(128 + 100 * np.sin(t / 7.))),
                   ('a square wave against a big sine', samples(np.where(np.sin(t / 7.) > 0, 250, 5)), samples(128 + 120 * np.sin(t / 7.)))]:
    d, w = run('oversample', [a, zero, c, zero])
    m = np.concatenate([tobytes(d.ydata[0]), tobytes(d.ydata[2])])
    check(jumps(m) == 0, f'{name}: wrapped samples {jumps(m)}, range {m.min()}-{m.max()}')
# a fast sine, channel 2's ADC sampling it half a sample after channel 0's (firmware before 18), or the sample stored with
# channel 0's being the one half a sample before it (since): merged in order it's smooth, in the wrong order it zigzags
wave = lambda t: samples(128 + 100 * np.sin(t / 3.))
for fw, late in ((5, 0.5), (17, 0.5), (18, -0.5), (39, -0.5)):
    d, w = run('oversample', [wave(t), zero, wave(t + late), zero], fw)
    m = np.concatenate([tobytes(d.ydata[0]), tobytes(d.ydata[2])]); bend = np.abs(np.diff(m, 2)).max()
    check(bend < 10, f'firmware {fw}: samples merged in the order they were taken (largest bend {bend}; 67 in the wrong order)')
print('over-oversampling (channels 0-3 merged):')
ch = [samples(128 + 30 * np.sin(t / 5. + k * 0.3) + rng.normal(0, 1, ns)) for k in range(4)]
d, w = run('overoversample', ch); m = np.concatenate([tobytes(y) for y in d.ydata])
check(jumps(m) == 0 and 80 < m.min() and m.max() < 176, f'mid-scale sine (crossing byte 127/128): jumps {jumps(m)}, range {m.min()}-{m.max()}')
ch = [samples(off + 20 * np.sin(t / 5. + k * 0.3)) for k, off in enumerate([120, 136, 121, 135])]
d, w = run('overoversample', ch); m = np.concatenate([tobytes(y) for y in d.ydata])
check(jumps(m) == 0 and 90 < m.min() and m.max() < 166, f'offsets 120 / 136: jumps {jumps(m)}, range {m.min()}-{m.max()}')
d, w = run('overoversample', [np.full(ns, 10, np.int8)] * 4); m = np.concatenate([tobytes(y) for y in d.ydata])
check(not w and (m == 10).all(), f'flat channels: values {sorted(set(m.tolist()))}, warnings {w[:1]}')
print('all checks OK' if nfail == 0 else f'{nfail} checks FAILED')
sys.exit(1 if nfail else 0)
