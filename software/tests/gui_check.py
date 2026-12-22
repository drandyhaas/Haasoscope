"""Check of the GUI (HaasoscopeQt.py) on a lone board, run offscreen, clicking through it like a user.

usage: python gui_check.py PORT [--boards=N] [--realupdate]

- It starts with a busy USB2 port (the board's own serial port, already open by then: so no FT232H is opened), and a
  -script that changes settings in the library (auto rearm on, time over threshold 50). In a chain auto rearm is refused
  (the boards must arm together, so the software arms each event), and its box is greyed out.
- After startup the controls show the library's settings (offset level, highres, auto rearm, time over threshold, USB2).
- Turning a channel's trigger off, hiding another channel and selecting the first again leaves its trigger off.
- Oversampling and over-oversampling clicks on channels 0 and 1: the merged channels are hidden and stop triggering,
  the checkboxes show what the library did.
- Recording to file (h5, then csv) while the timebase, oversampling and resampling change: the times saved for each
  event (in ns) are its own, and match the sample periods saved with it. Zooming in (a negative downsample, display
  only) changes nothing in the file.
- File > Update firmware (with the flash writing stood in for, and the dialogs answered): it pauses acquisition, keeps
  the timers off the serial port while it runs, shows the progress, and then the outcome (done, or the error), and
  leaves the run button off (the boards need init again). With firmware before 34 it only says what's needed (and
  before 15, a v8 board, that it can't be updated).
- The once-a-second info panel updates; after a (simulated) serial error the GUI quits with exit code 1.
Only serial readout: USB2 ports are not opened. With --boards=N, a chain of N boards on the first board's serial port
(the GUI's -bN). With --realupdate, File > Update firmware really writes max10_adc_firmware/output_files'
serial1_cfm1_auto.rpd to every board (about 20 s a board), and each board must then run its firmware.
"""
import os, sys, time, runpy, tempfile, shutil
import numpy as np, h5py
os.environ["QT_QPA_PLATFORM"] = "offscreen"
args = [a for a in sys.argv[1:] if not a.startswith('--')]
opts = dict((a[2:].split('=', 1) + ['1'])[:2] for a in sys.argv[1:] if a.startswith('--'))
port = args[0]; nb = int(opts.get('boards', 1)); realupdate = 'realupdate' in opts
sw = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, sw); os.chdir(sw)
import libs.HaasoscopeLibQt as L
orig_init = L.Haasoscope.__init__
def init(self, *a, **k):
    orig_init(self, *a, **k); self.usbport = [port] # a USB2 port that will be busy (and no USB2 autodetect)
L.Haasoscope.__init__ = init
from pyqtgraph.Qt import QtCore, QtWidgets
from serial import SerialException
script = os.path.join(tempfile.mkdtemp(), 'gui_check_script.py')
with open(script, 'w') as f: f.write('d.toggleautorearm()\nd.settriggertime(50)\n')
nfail = 0
def check(ok, text):
    global nfail
    nfail += not ok
    print(('  OK    ' if ok else '  FAIL  ') + text, flush=True)

orig_exec = QtWidgets.QApplication.exec_
def exec_(app):
    g = sys.modules['__main__'].__dict__ # the GUI script's globals (runpy runs it as __main__)
    win, d = g['win'], g['d']; ui = win.ui
    st = dict(panel=0)
    def poll(): # drawtext fills the text browser once a second: count it, clearing it each time
        if ui.textBrowser.toPlainText(): st['panel'] += 1; ui.textBrowser.clear()
    pt = QtCore.QTimer(); pt.timeout.connect(poll); pt.start(50); st['pt'] = pt
    def lines(): return ''.join('1' if win.lines[c].isVisible() else '0' for c in range(4))
    def trigs(): return ''.join(str(int(x)) for x in d.trigsactive[:4])
    def startup():
        print('startup (with a busy USB2 port, and a -script):')
        for name, box, lib in [('offset level', ui.dacBox.value(), int(d.chanlevel[d.selectedchannel])),
                               ('highres', ui.highresCheck.isChecked(), bool(d.dohighres)),
                               ('auto rearm', ui.autorearmCheck.isChecked(), bool(d.autorearm)),
                               ('time over threshold', ui.totBox.value(), d.triggertimethresh),
                               ('USB2', ui.usb2Check.isChecked(), bool(d.dousb))]:
            check(box == lib, f'{name}: control shows {box}, library has {lib}')
        if nb == 1:
            check(d.autorearm and d.triggertimethresh == 50, 'the -script ran')
            d.toggleautorearm(); win.showboardstate() # (auto rearm off again)
        else: # (a chain: the boards must arm together, so the software arms each event, and auto rearm is refused)
            check(not d.autorearm and d.triggertimethresh == 50, 'the -script ran (its auto rearm refused: a chain)')
            ui.autorearmCheck.setEnabled(True); ui.autorearmCheck.click() # (as if it could be clicked)
            check(not d.autorearm and not ui.autorearmCheck.isChecked() and (win.showboardstate() or not ui.autorearmCheck.isEnabled()),
                  f'a chain: auto rearm refused, the box unticked and greyed out ({ui.autorearmCheck.toolTip()[:40]}...)')
        print('channel triggers:')
        ui.chanBox.setValue(0); ui.trigchanonCheck.click() # channel 0: stop triggering on it
        ui.chanBox.setValue(1); ui.chanonCheck.click() # channel 1: hide it
        ui.chanBox.setValue(0) # back to channel 0
        check(trigs() == '0011' and not ui.trigchanonCheck.isChecked() and lines() == '1011',
              f'channel 0 trigger off, channel 1 hidden, back to channel 0: triggering {trigs()}, lines shown {lines()}')
        ui.chanBox.setValue(1); ui.chanonCheck.click(); ui.chanBox.setValue(0); ui.trigchanonCheck.click() # (undo)
        check(trigs() == '1111' and lines() == '1111', f'undone: triggering {trigs()}, lines shown {lines()}')
        print('oversampling:')
        run()
    steps = [('tick oversampling on channel 0', lambda: ui.oversampCheck.click(), [1, 0, 0, 0], '1101', 1, 0),
             ('channel 1, tick oversampling', lambda: (ui.chanBox.setValue(1), ui.oversampCheck.click()), [1, 1, 0, 0], '1100', 1, 0),
             ('channel 0, tick over-oversampling', lambda: (ui.chanBox.setValue(0), ui.overoversampCheck.click()), [9, 1, 0, 0], '1000', 1, 1),
             ('untick oversampling (refused while over-)', lambda: ui.oversampCheck.click(), [9, 1, 0, 0], '1000', 1, 1),
             ('untick over-oversampling', lambda: ui.overoversampCheck.click(), [1, 1, 0, 0], '1100', 1, 0),
             ('channel 1, untick oversampling', lambda: (ui.chanBox.setValue(1), ui.oversampCheck.click()), [1, 0, 0, 0], '1101', 0, 0),
             ('channel 0, untick oversampling', lambda: (ui.chanBox.setValue(0), ui.oversampCheck.click()), [0, 0, 0, 0], '1111', 0, 0)]
    def run(i=0):
        if i >= len(steps): recording(); return
        tag, act, dov, shown, box, obox = steps[i]
        act()
        def after():
            got = (list(map(int, d.dooversample[:4])), lines(), trigs(), int(ui.oversampCheck.isChecked()), int(ui.overoversampCheck.isChecked()))
            check(got == (dov, shown, shown, box, obox),
                  f'{tag}: dooversample {got[0]}, lines shown {got[1]}, triggering {got[2]}, boxes {got[3]} {got[4]}')
            run(i + 1)
        QtCore.QTimer.singleShot(700, after) # (a few events in between)
    def recording():
        print('recording:')
        st['dir'] = tempfile.mkdtemp(); os.chdir(st['dir']) # (the GUI writes its files to the current folder)
        win.doh5 = True; win.record()
        acts = [lambda: None, lambda: ui.oversampCheck.click(), lambda: ui.resampBox.setValue(2), # (on channel 0)
                lambda: ui.resampBox.setValue(0), lambda: ui.oversampCheck.click(),
                lambda: (win.timefast(), win.timefast()), lambda: (win.timeslow(), win.timeslow()), # downsample -2 (zoom: the
                lambda: win.timeslow(), lambda: win.timefast()] # display's unit becomes ns), 0, then 1 and 0
        st['marks'] = []
        def run(i=0):
            if i >= len(acts): win.record(); checkh5(); return
            st['marks'].append(win.nevents); acts[i](); QtCore.QTimer.singleShot(1000, lambda: run(i + 1)) # (a few events each)
        run()
    def checkh5():
        fname = [f for f in os.listdir('.') if f.endswith('.h5')][0]
        bad = nx = 0; periods = set(); zoomed = []; z0, z1 = st['marks'][5], st['marks'][7] # (zoomed in and back)
        with h5py.File(fname, 'r') as f:
            for k in sorted((k for k in f.keys() if k.isdigit()), key=int):
                ds = f[k]
                if ds.ndim == 3: x = ds[:, 0, :]; nx += 1 # (this event's times; later events without them use these)
                if z0 <= int(k) < z1: zoomed.append(ds.ndim == 3)
                sp = ds.attrs['sample_periods']
                periods.add(round(float(sp[0]), 3))
                for c in range(len(sp)):
                    bad += abs(np.median(np.diff(x[c])) / sp[c] - 1) > 0.01
            nev = len([k for k in f.keys() if k.isdigit()])
        check(bad == 0 and {16.0, 8.0, 4.0, 2.0} <= periods,
              f'h5: {nev} events, times saved with {nx} of them; times not matching the saved sample period: {bad}; '
              f'channel 0 periods seen {sorted(periods)} ns')
        check(len(zoomed) > 0 and not any(zoomed), f'h5: {len(zoomed)} events while zoomed in and back: times saved again with {sum(zoomed)}')
        win.doh5 = False; win.record(); ui.oversampCheck.click() # csv, with channel 0 oversampled for a while
        QtCore.QTimer.singleShot(1500, lambda: (ui.oversampCheck.click(), QtCore.QTimer.singleShot(1000, checkcsv)))
    def checkcsv():
        win.record()
        fname = [f for f in os.listdir('.') if f.endswith('.csv')][0]
        ev = {}
        for line in open(fname):
            p = line.split(',')
            if len(p) > 6: ev.setdefault(p[0], {})[int(p[2])] = float(p[4]) # event: {channel: sample period}
        bad = sum(1 for chans in ev.values() for c, sp in chans.items() # (channel 2 is hidden while channel 0 is oversampled)
                  if sp != (4.0 if c == 0 and 2 not in chans else 8.0))
        nover = sum(1 for chans in ev.values() if 2 not in chans)
        check(bad == 0 and nover > 0, f'csv: {len(ev)} events ({nover} with channel 0 oversampled); wrong sample periods: {bad}')
        os.chdir(sw); shutil.rmtree(st['dir'], ignore_errors=True)
        updatefw()
    def updatefw():
        print('update firmware:')
        from libs import firmwareupdate as fu
        mb, fd = QtWidgets.QMessageBox, QtWidgets.QFileDialog
        orig = (mb.question, mb.information, mb.warning, fd.getOpenFileName, d.updatefirmware)
        seen, calls = [], []
        mb.question = lambda *a, **k: (seen.append(('q', a[2])), mb.Yes)[1]
        mb.information = lambda *a, **k: seen.append(('i', a[2]))
        mb.warning = lambda *a, **k: seen.append(('w', a[2]))
        fd.getOpenFileName = lambda *a, **k: (fu.DEFAULT_RPD, '')
        def fake(rpd, progress):
            calls.append((rpd, d.paused, win._busy, all(progress('Board 0: Writing', i, 4) for i in range(5))))
            return {0: 99}
        if not realupdate: d.updatefirmware = fake
        before = d.minfirmwareversion
        ui.actionUpdate_firmware.trigger()
        if realupdate and before >= 34:
            done = [t for k, t in seen if k == 'i' and 'now runs firmware' in t]
            want = [f'board {b} now runs firmware {before}' for b in range(nb)]
            check(len(done) == 1 and all(w in done[0] for w in want) and not ui.runButton.isEnabled() and not win._busy,
                  f'a real update of {nb} board{"s" if nb > 1 else ""}: {done[0].splitlines()[0] if done else [k for k, t in seen]}')
            seen.clear()
            def failing(rpd, progress): progress('Board 0: erasing', 0, 1); raise fu.UpdateError('board 0: a test failure')
            d.updatefirmware = failing
            ui.actionUpdate_firmware.trigger()
            check(any(k == 'w' and 'a test failure' in t for k, t in seen) and not win._busy, f'a failed update: the error shown {seen[-1:]}')
        elif d.minfirmwareversion < 15: # (a v8 board: the v9 boards' firmware mustn't be offered)
            check(not calls and any(k == 'i' and 'v8' in t and '.pof' not in t for k, t in seen), f'firmware {d.minfirmwareversion}: says a v8 board can\'t be updated: {seen}')
        elif d.minfirmwareversion < 34:
            check(not calls and any(k == 'i' and 'firmware 34' in t for k, t in seen), f'firmware {d.minfirmwareversion}: only says what is needed: {seen}')
        else:
            check(len(calls) == 1 and calls[0][1:] == (True, True, True) and any(k == 'q' for k, t in seen)
                  and any(k == 'i' and 'now runs firmware 99' in t for k, t in seen) and not ui.runButton.isEnabled()
                  and not win._busy and not win.timer.isActive(),
                  f'asked, paused, timers kept off the port, progress shown, then done and the run button off: {calls} {[k for k, t in seen]}')
            seen.clear()
            def failing(rpd, progress): progress('Board 0: erasing', 0, 1); raise fu.UpdateError('board 0: a test failure')
            d.updatefirmware = failing
            ui.actionUpdate_firmware.trigger()
            check(any(k == 'w' and 'a test failure' in t for k, t in seen) and not win._busy, f'a failed update: the error shown {seen[-1:]}')
        mb.question, mb.information, mb.warning, fd.getOpenFileName, d.updatefirmware = orig
        ui.runButton.setEnabled(True)
        if d.paused: win.dostartstop() # (nothing was written: carry on)
        panel()
    def panel():
        st['panel'] = 0; st['t0'] = time.time(); st['n0'] = win.nevents
        QtCore.QTimer.singleShot(4000, error)
    def error():
        el = time.time() - st['t0']
        print('running:')
        if realupdate: print('  (skipped after a real update: the boards rebooted and need init again, as the GUI says)')
        else: check(st['panel'] >= el - 2 and win.timer.isActive(),
              f'info panel updated {st["panel"]} times in {el:.1f} s; {win.nevents - st["n0"]} events; acquiring {win.timer.isActive()}')
        def fail(): raise SerialException('simulated serial failure')
        d.getchannels = fail
        QtCore.QTimer.singleShot(5000, lambda: QtWidgets.QApplication.exit(7)) # (still running 5 s after the error)
    QtCore.QTimer.singleShot(2500, startup)
    return orig_exec()
QtWidgets.QApplication.exec_ = exec_

sys.argv = ['HaasoscopeQt.py', '-p' + port, '-script' + script] + (['-b%d' % nb] if nb > 1 else []) # (-script also makes it quit with code 1 on an error)
code = None
try: runpy.run_path(os.path.join(sw, 'HaasoscopeQt.py'), run_name='__main__')
except SystemExit as e: code = e.code
check(code == 1, f'after a serial error the GUI quit with exit code {code} (expect 1)')
print('all checks OK' if nfail == 0 else f'{nfail} checks FAILED', flush=True)
os._exit(1 if nfail else 0) # (without waiting for Qt's teardown)
