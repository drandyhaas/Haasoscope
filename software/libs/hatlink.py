"""Commands over the USB2 hats (firmware 35+), so a board with a hat needs no serial cable.

A board with firmware 35+ takes commands from its USB2 hat as it does from its serial port, and answers over the one
the command came in on. HatLink stands in for the boards' serial port (the library's self.ser, firmwareupdate's ser):
it has write, read, timeout, in_waiting, reset_input_buffer, flush and close.

With several boards, each needs its hat. A command goes in through board 0's hat, which passes it down the chain to
the others, as it would from board 0's serial port. But the others' answers would come back over board 0's serial
port, so the commands a board answers go in through its own hat: those for the selected board (53 n, 30-39) through
that board's hat, an event request (10-19, 51 n, 153 n) through board n's, an i2c read (146) through the hat of the
board it names. (A command from a board's own hat is for that board, whatever was selected before.) hatorder finds
which hat is on which board.

A board passes each byte it takes on to the next board, through an 8-byte FIFO at 1.5 Mbaud (7.3 us a byte). From
its serial port bytes come no faster than that, but from its hat they come at once: so, to a board that isn't the
last, more than 8 bytes in one burst lost bytes on the way down the chain, and the next board parsed what was left
(firmware 35-37). HatLink keeps to at most 7 bytes in any 1 ms there (PACE), never splitting a command, but for the
flash updater's 162 frames (on the boards not selected, their bytes and fragments do nothing). Firmware 38+ takes a
byte from its hat only when the FIFO has room for it, and the library turns the pacing off (pace) once it knows that
every board has 38+.

The hats can be in either mode: their serial ports (asynchronous FIFO, "slow USB2"), opened with pyserial, or the
synchronous FIFO ("fast USB2"), opened with ftd2xx or pyftdi. The firmware sees which from the hat's clock. Change a
hat's mode only once the board has taken the bytes sent to it (sync() does a round trip).
"""
import time

# The commands' argument bytes (see SOLVING in serialprocessor.v): others have none
NARGS = {50: 1, 51: 1, 52: 1, 53: 1, 56: 1, 120: 2, 121: 2, 122: 2, 123: 1, 124: 1, 125: 1, 126: 1, 127: 1, 128: 1,
         129: 2, 130: 1, 131: 2, 134: 1, 135: 2, 136: 6, 138: 2, 140: 1, 141: 1, 145: 1, 146: 3, 148: 1, 149: 1,
         153: 1, 161: 2, 162: 17, 163: 4, 164: 2}
# Commands that only the selected (active) board acts on: most of them answer
SELECTED = set(range(110, 120)) | {55, 132, 133, 142, 147, 151, 154, 156, 157, 160, 161, 162, 163, 164}
# All the commands. Other bytes do nothing (e.g. 40, the firmware updater's padding)
COMMANDS = (set(range(0, 40)) | set(range(50, 60)) | {100, 101, 102} | set(range(110, 152)) | {153, 154, 155, 156, 157}
            | set(range(160, 165)))

def ishaasoscopehat(description): # a Haasoscope USB2 hat's FT232H, by the description in its EEPROM
    if isinstance(description, bytes): description = description.decode(errors="replace")
    return "Haasoscope" in description and "HaasoscopePro" not in description # (a HaasoscopePro's: "HaasoscopePro USB2")

class _SerialHat: # a hat's serial port (pyserial): slow USB2
    def __init__(self, s): self.d = s
    def write(self, b): self.d.write(b)
    def read(self, n, timeout):
        old = self.d.timeout; self.d.timeout = timeout # (put back: the library's slow USB2 event reads use it)
        try: return self.d.read(n)
        finally: self.d.timeout = old
    def waiting(self): return self.d.in_waiting
    def purge(self): self.d.reset_input_buffer()
    def purgeout(self): self.d.reset_output_buffer()
    def close(self): self.d.close()

class _Ftd2xxHat: # a hat opened with ftd2xx (Windows): fast USB2
    def __init__(self, d, readtimeout=1000):
        self.d = d; self.readtimeout = readtimeout # (the library's event reads use 1 s: put back after each read)
    def write(self, b):
        b = bytes(b)
        while b:
            n = self.d.write(b)
            if not n: raise IOError("the USB2 hat took no bytes")
            b = b[n:]
    def read(self, n, timeout):
        self.d.setTimeouts(max(1, int(timeout*1000)), 1000)
        try: return self.d.read(n)
        finally: self.d.setTimeouts(self.readtimeout, 1000)
    def waiting(self): return self.d.getQueueStatus()
    def purge(self): self.d.purge(1) # (FT_PURGE_RX)
    def purgeout(self): self.d.purge(2) # (FT_PURGE_TX)
    def close(self): self.d.close()

class _PyftdiHat: # a hat opened with pyftdi (Linux, macOS): fast USB2
    def __init__(self, d): self.d = d
    def write(self, b): self.d.write_data(bytes(b))
    def read(self, n, timeout):
        out = bytearray(); t0 = time.time()
        while len(out) < n:
            out += self.d.read_data(n - len(out))
            if len(out) >= n or time.time() - t0 > timeout: break
            time.sleep(0.0002)
        return bytes(out)
    def waiting(self): return 0 # (pyftdi can't tell: reset_input_buffer purges)
    def purge(self): self.d.purge_rx_buffer()
    def purgeout(self): self.d.purge_tx_buffer()
    def close(self): self.d.close()

def wrap(h):
    if isinstance(h, (_SerialHat, _Ftd2xxHat, _PyftdiHat)): return h
    if hasattr(h, 'getQueueStatus'): return _Ftd2xxHat(h)
    if hasattr(h, 'read_data_bytes'): return _PyftdiHat(h)
    return _SerialHat(h)

class HatLink:
    paced = True # the board reads its hat only when it is ready for a byte: no padding is needed (see firmwareupdate)
    PACE = (7, 1e-3) # at most 7 bytes in any 1 ms to the hat of a board that isn't the last (see above)

    def __init__(self, hats, owned=False, timeout=0.25):
        # hats: each board's hat (a pyserial port, or an ftd2xx or pyftdi device), board 0's first. owned: close()
        # closes them (else they are the caller's, e.g. the library's USB2 readout connections)
        self.hats = [wrap(h) for h in hats]
        self.owned = owned
        self.timeout = timeout
        self.selected = 0 # the board the chain last selected (53 n, 30-39)
        self.readfrom = 0 # the board whose hat answers come from: the last one a command that answers went to
        self.pend = bytearray(); self.need = 0 # a command waiting for its argument bytes
        self.cur = 0; self.run = bytearray() # bytes for the hat of board cur, not sent yet
        self.chainbytes = 0 # bytes sent to board 0's hat for the chain since the last to another hat
        self.pace = True # (see PACE)
        self.sent = [[] for h in self.hats] # each hat's paced writes in the last PACE[1] s: (time, bytes)

    @property
    def port(self): return "the USB2 hat" + ("s" if len(self.hats) > 1 else "")

    def _board(self, n): return n if n < len(self.hats) else 0

    def _route(self, c, a):
        # which board's hat a command (c, with arguments a) goes to
        if 10 <= c <= 19: return self._board(c - 10), True
        if c in (51, 153): return (self._board(a[0]), True) if a[0] != 255 else (0, False)
        if c == 146: return (self._board(a[2]), True) if a[2] != 200 else (0, False)
        if 30 <= c <= 39: self.selected = self._board(c - 30); return 0, False
        if c == 53: self.selected = self._board(a[0]); return 0, False
        if c in SELECTED: return self.selected, True
        if c not in COMMANDS: return self.selected, False # (does nothing: e.g. the firmware updater's padding)
        return 0, False

    def _window(self, board): # the bytes written to this board's hat in the last PACE[1] s (and the oldest's time)
        now = time.perf_counter(); w = self.sent[board]
        while w and now - w[0][0] > self.PACE[1]: w.pop(0)
        return sum(k for t, k in w), (w[0][0] if w else now)

    def _send(self):
        if self.run:
            self.hats[self.cur].write(bytes(self.run))
            if self.pace and self.cur < len(self.hats) - 1: self.sent[self.cur].append((time.perf_counter(), len(self.run)))
            if self.cur == 0: self.chainbytes += len(self.run)
            self.run = bytearray()

    def _emit(self, board, b, paced=False):
        if board != self.cur:
            self._send()
            if board != 0 and self.chainbytes:
                # The chain passes board 0's bytes on at 1.5 Mbaud (7.3 us each), a board at a time: let them get to
                # this board before it gets its own (e.g. a new sample count before the event request)
                time.sleep((self.chainbytes + board) * 8e-6 + 2e-4)
            if board != 0: self.chainbytes = 0
            self.cur = board
        if paced and self.pace and board < len(self.hats) - 1 and self._window(board)[0] + len(self.run) + len(b) > self.PACE[0]:
            self._send() # (what is waiting, then wait for room for this command: it isn't split)
            while True:
                k, t0 = self._window(board)
                if k + len(b) <= self.PACE[0]: break
                time.sleep(max(self.PACE[1] - (time.perf_counter() - t0), 0) + 1e-5)
        self.run += b

    def write(self, data):
        data = bytes(data)
        if len(self.hats) == 1: # (one board: no routing)
            self.hats[0].write(data); return len(data)
        for x in data:
            if self.need == 0:
                self.pend = bytearray([x]); self.need = NARGS.get(x, 0)
            else:
                self.pend.append(x); self.need -= 1
            if self.need == 0:
                board, answers = self._route(self.pend[0], self.pend[1:])
                if answers: self.readfrom = board
                self._emit(board, self.pend, self.pend[0] in COMMANDS and self.pend[0] != 162)
        self._send()
        return len(data)

    def read(self, n=1):
        out = bytearray(); t0 = time.time()
        hat = self.hats[self.readfrom]
        while len(out) < n:
            left = self.timeout - (time.time() - t0)
            if left <= 0 and out: break
            r = hat.read(n - len(out), max(left, 0.001))
            if r: out += r
            elif time.time() - t0 >= self.timeout: break
        return bytes(out)

    @property
    def in_waiting(self): return self.hats[self.readfrom].waiting()

    def reset_input_buffer(self):
        for h in self.hats: h.purge()

    def reset_output_buffer(self):
        for h in self.hats: h.purgeout()

    def flush(self): pass

    def sync(self):
        # A round trip on each hat (157, the settings readback, which changes nothing): then each board has taken
        # every byte sent to it, and its hat's mode can be changed (or the hat closed)
        for h in self.hats:
            h.write(bytes([157])); h.read(26, 0.3)

    def close(self):
        if self.owned:
            for h in self.hats:
                try: h.close()
                except Exception: pass

def version(hat, tries=2, timeout=0.3):
    # The firmware version a board answers over this hat (147, which also resets its settings), or None. Firmware
    # before 35 doesn't read its hat: no answer.
    h = wrap(hat)
    for i in range(tries):
        h.purge()
        h.write(bytes([147]))
        r = h.read(1, timeout)
        if r:
            time.sleep(0.02)
            if h.waiting() == 0: return r[0]
            h.purge() # (more than one byte: not an answer to 147)
    return None

def boardid(hat, timeout=0.3):
    # The ID of the board on this hat (the first byte of 157's settings), or None
    h = wrap(hat)
    for i in range(2):
        h.purge()
        h.write(bytes([157]))
        r = h.read(26, timeout)
        if len(r) == 26 and (sum(r[:24]) & 0xffff) == r[24] | (r[25] << 8): return r[0]
    return None

def hatorder(hats, log=print):
    # Which hat is on which board: [the index in hats of board 0's hat, board 1's, ...], or None if it can't be found
    # (a board doesn't answer, or more hats than chained boards). Each board is
    # given ID 100 or more (50 100, through each hat: it passes 101 on, ...); then one board ID 0 through its hat, so
    # the boards after it get 1, 2, ... The first board is the one that makes them all 0 to N-1. (Init then gives the
    # boards their IDs again, through the first board's hat.)
    hats = [wrap(h) for h in hats]
    n = len(hats)
    if n == 1: return [0]
    for first in range(n):
        for h in hats: h.write(bytes([50, 100]))
        time.sleep(0.01)
        hats[first].write(bytes([0]))
        time.sleep(0.01)
        ids = [boardid(h) for h in hats]
        if sorted(i for i in ids if i is not None) == list(range(n)):
            log("the boards' IDs on the chain, by hat:", ids)
            return [ids.index(k) for k in range(n)]
    log("couldn't find the boards' order from their hats")
    return None

def _ftdidescriptions(): # {serial number: description} of the FTDI chips attached, with ftd2xx (Windows), else {}
    found = {}
    try:
        import ftd2xx as ftd
        for i in range(ftd.createDeviceInfoList()):
            info = ftd.getDeviceInfoDetail(i)
            found[info["serial"].decode(errors="replace").upper()] = info["description"].decode(errors="replace")
    except Exception: pass
    return found

def hatports():
    # The serial ports of the Haasoscope USB2 hats attached: FT232Hs whose USB product string (Linux, macOS) or FTDI
    # description (with ftd2xx, on Windows) says "Haasoscope", and not "HaasoscopePro" (another instrument's). Other
    # ports are never opened.
    import serial.tools.list_ports
    descs = _ftdidescriptions()
    out = []
    for p in serial.tools.list_ports.comports():
        if "0403:6014" not in (p.hwid or "").upper(): continue
        desc = (p.product or "") + " " + (p.description or "")
        sn = (p.serial_number or "").upper() # (Windows can give it cut short: FT9OSK9J_V1 for FT9OSK9J_v1.10)
        for s, d in descs.items():
            if sn and (s == sn or (min(len(s), len(sn)) >= 8 and (s.startswith(sn) or sn.startswith(s)))): desc += " " + d
        if ishaasoscopehat(desc): out.append(p.device)
    return sorted(out)

def normalmode():
    # (ftd2xx, Windows) The Haasoscope hats back to the mode their EEPROM sets (asynchronous FIFO), in case a program
    # left one in its synchronous FIFO mode: then its serial port gets each byte the board writes several times. A hat
    # that won't open (another program has it) is left as it is.
    try:
        import ftd2xx as ftd
        for i in range(ftd.createDeviceInfoList()):
            if not ishaasoscopehat(ftd.getDeviceInfoDetail(i)["description"]): continue
            try: d = ftd.open(i)
            except Exception: continue
            try: d.setBitMode(0xff, 0x00)
            finally: d.close()
    except Exception: pass

def openhats(nboards=1, log=print):
    # Opens the hats' serial ports and checks the boards answer there (firmware 35+): returns a HatLink (that owns
    # them), or None (no hat, or a board that doesn't answer over it: use the serial port then)
    import sys
    from serial import Serial
    ports = hatports()
    if not ports: log("no Haasoscope USB2 hat found"); return None
    if len(ports) != nboards: log("%d USB2 hats for %d boards" % (len(ports), nboards)); return None
    normalmode()
    hats = []
    try:
        for p in ports: hats.append(Serial(p, 12000000 if sys.platform == "darwin" else 32000000, timeout=0.05))
        for h in hats: h.reset_output_buffer() # (bytes an earlier program left in the hat would reach the board)
        vers = [version(h) for h in hats]
        log("firmware version over the USB2 hat%s %s: %s" % ("s" if len(ports) > 1 else "", ", ".join(ports), vers))
        if any(v is None or v < 35 for v in vers):
            log("not every board answers over its USB2 hat (that needs firmware 35+)"); raise LookupError
        order = hatorder(hats, log)
        if order is None: raise LookupError
        return HatLink([hats[i] for i in order], owned=True)
    except Exception as e:
        if not isinstance(e, LookupError): log("opening the USB2 hats:", e)
        for h in hats:
            try: h.close()
            except Exception: pass
        return None
