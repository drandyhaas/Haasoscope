"""Update the boards' firmware (firmware 34+), or show the updater's status, or go back to the factory firmware.

usage: python update_firmware.py [PORT] [--rpd FILE] [--boards N] [--status] [--factory] [--board B]

  PORT        the boards' serial port (a CH340: COM6, /dev/ttyUSB0, ...). Leave it out to use the boards' USB2 hats
              (firmware 35+: each board needs its hat), or the serial port if they don't answer there and there is
              only one CH340
  --rpd FILE  the image to write (default: max10_adc_firmware/output_files/serial1_cfm1_auto.rpd)
  --boards N  how many boards are chained (default 1); all are updated, or only --board B
  --status    only show which image each board runs, and the updater's counts (without changing its settings)
  --factory   clear the update marker and reboot into the factory image (image 0)

The GUI's File > Update firmware does the same as this with no options. See libs/firmwareupdate.py for how it works,
and commands.md (160-164). v9 boards with firmware before 34 need the dual-image
max10_adc_firmware/output_files/serial1.pof flashed once over JTAG (see the README). It's not for v8 boards (firmware 5):
their wiring is different, and they can't be updated.
"""
import sys, os, time, argparse
from serial import Serial
import serial.tools.list_ports
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from libs import firmwareupdate as fu
from libs import hatlink

ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
ap.add_argument('port', nargs='?')
ap.add_argument('--rpd', default=fu.DEFAULT_RPD)
ap.add_argument('--boards', type=int, default=1)
ap.add_argument('--board', type=int)
ap.add_argument('--status', action='store_true')
ap.add_argument('--factory', action='store_true')
a = ap.parse_args()
boards = [a.board] if a.board is not None else list(range(a.boards))

ser = None if a.port else hatlink.openhats(a.boards)
if ser: print("over the USB2 hat" + ("s" if a.boards > 1 else ""))
else:
    port = a.port
    if not port:
        ch340 = [p.device for p in serial.tools.list_ports.comports() if '1A86:7523' in (p.hwid or '').upper()]
        if len(ch340) != 1: sys.exit("give the boards' serial port (CH340s found: %s)" % (", ".join(ch340) or "none"))
        port = ch340[0]
    print("over the serial port", port)
    ser = Serial(port, 1500000, timeout=0.05, stopbits=2)
    time.sleep(0.1)
fu.Flash(ser, 0).drain()
fu.assignids(ser, a.boards)
try:
    if a.status:
        for b in boards:
            f = fu.Flash(ser, b)
            s = f.status()
            print("board %d: %s" % (b, fu.describe(s)))
            if s: print("  the update marker is now %s" % ("set" if int(f.read(0, 1)[0]) == fu.MARKER else "clear"))
            if s: print("  previous states %02x %02x, input register %d, flash status %02x, last erase %d, words written %d, "
                        "frames refused %d, writes failed %d" % (s['prev1'], s['prev2'], s['inreg'], s['csr'], s['erase'],
                        s['wrok'], s['wrbad'], s['wrfail']))
    elif a.factory:
        for b in boards: print("board %d: now firmware %s" % (b, fu.factory(ser, a.boards, b)))
    else:
        data = fu.readrpd(a.rpd)
        print("writing", a.rpd, "built", time.strftime("%Y-%m-%d %H:%M", time.localtime(os.path.getmtime(a.rpd))))
        t0 = time.time(); last = [0]
        def progress(text, done, total):
            if time.time() - last[0] > 1 or done == total:
                last[0] = time.time(); print("  %s: %d/%d" % (text, done, total), flush=True)
        for b in boards:
            v = fu.updateboard(ser, a.boards, b, data, progress)
            print("board %d: now firmware %d (%.0f s)" % (b, v, time.time() - t0))
except fu.UpdateError as e:
    print("FAILED:", e); sys.exit(1)
finally:
    ser.close()
