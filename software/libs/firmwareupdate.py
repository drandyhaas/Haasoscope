"""Firmware updates over serial (firmware 34+): commands 160-164, see commands.md and max10_adc_firmware/flashupdate.v.

The board's flash holds two configuration images. Image 0, the factory image, is written only over JTAG (the
dual-image max10_adc_firmware/output_files/serial1.pof). Image 1 is what updates replace
(output_files/serial1_cfm1_auto.rpd, made with it). Power-ups load image 0, which boots image 1 when the update marker
is set. (That firmware is for v9 boards. v8 boards, firmware 5, have other wiring: never put it on one.) update()
clears the marker, writes image 1 and reads it back, boots it, and sets the marker again only once the new image has
loaded and answers. So an image that doesn't load never becomes the one power-ups use, and if image 1 is bad the chip
goes back to image 0 by itself. A cancelled or failed update leaves the board on its factory firmware from the next
power-up.

Works on a pyserial port (or anything with write, read, timeout and reset_input_buffer), for the library
(HaasoscopeLibQt.updatefirmware), the GUI's "Update firmware" and update_firmware.py. With firmware 35+ that can be
the boards' USB2 hats (libs/hatlink.py): then no serial port is needed.
"""
import os, time
import numpy as np

IMAGE1, IMAGE0, IMAGEWORDS, NWORDS = 8192, 44032, 35840, 79872 # flash word addresses (32-bit words)
FIRSTV9 = 15 # boards with firmware before this are v8 boards (or older): max10_adc_firmware isn't for them
MARKER = 0x48415353
MSM = {0b0010: "image 0", 0b0100: "image 1", 0b0101: "image 0, because image 1 failed to load",
       0b0011: "image 1, because image 0 failed to load"}
here = os.path.dirname(os.path.abspath(__file__))
DEFAULT_RPD = os.path.normpath(os.path.join(here, "..", "..", "max10_adc_firmware", "output_files", "serial1_cfm1_auto.rpd"))

class UpdateError(Exception): pass

_REV = np.array([int('{:08b}'.format(i)[::-1], 2) for i in range(256)], dtype=np.uint8) # each byte's bits reversed

def frame(addr, word):
    # 162: the word address (5 nibbles) and the word (8), most significant first, then their Fletcher sum (s2, s1), as
    # bytes 64-79, which aren't commands (see FLASHRX in serialprocessor.v)
    nib = [(addr >> s) & 15 for s in (16, 12, 8, 4, 0)] + [(word >> s) & 15 for s in range(28, -1, -4)]
    s1 = s2 = 0
    for n in nib: s1 = (s1 + n) & 255; s2 = (s2 + s1) & 255
    nib += [s2 >> 4, s2 & 15, s1 >> 4, s1 & 15]
    return bytes([162] + [0x40 | n for n in nib])

def orders():
    # The ways the .rpd's bytes could make up the flash's 32-bit words: which byte goes in each byte of the word (low
    # first), and whether each byte's bits are reversed. findorder picks the one the board's image 0 shows. (On the
    # boards it is ((3,2,1,0), True): the first byte in the word's top byte, each byte's bits reversed.)
    import itertools
    return [(p, r) for r in (False, True) for p in itertools.permutations(range(4))]

def towords(data, order):
    p, r = order
    a = np.frombuffer(bytes(data), dtype=np.uint8).reshape(-1, 4)[:, list(p)]
    if r: a = _REV[a]
    a = a.astype(np.uint32)
    return a[:, 0] | (a[:, 1] << 8) | (a[:, 2] << 16) | (a[:, 3] << 24)

def findorder(data, image0words):
    # Every image starts with the same header (16 bytes; it was the same for different designs): find the one order
    # that turns the .rpd's first 12 bytes into the first 3 words of the board's image 0. None if none or several do.
    got = [o for o in orders() if list(towords(data[:12], o)) == list(image0words[:3])]
    return got[0] if len(got) == 1 else None

def readrpd(path):
    data = open(path, 'rb').read()
    if len(data) != IMAGEWORDS*4:
        raise UpdateError("%s has %d bytes, not %d: use the serial1_cfm1_auto.rpd made with the dual-image build"
                          % (os.path.basename(path), len(data), IMAGEWORDS*4))
    return data

def describe(s):
    # The updater's status (see Flash.status) in words
    if s is None: return "no answer to 160 (firmware 34+ is needed)"
    t = "running %s" % MSM.get(s['msm'], "msm %s" % format(s['msm'], '04b'))
    t += ", the update marker " + ("was set" if s['marker'] else "wasn't set") + " when it started"
    return t

class Flash:
    pad = 48 # bytes 40 (which do nothing) after each 162, for the flash to write the word: up to 305 us, and 48 bytes
             # take 352 us at 1.5 Mbaud with 2 stop bits. A word sent too soon is lost, and found by the read back.
    def __init__(self, ser, board, log=print):
        self.ser, self.board, self.log = ser, board, log
        if getattr(ser, 'paced', False): self.pad = 0 # (a board reads its USB2 hat only when it's ready for the byte)

    def select(self): self.ser.write(bytes([53, self.board])) # (the active board answers; the others pass bytes on)

    def drain(self, quiet=0.05):
        old = self.ser.timeout; self.ser.timeout = quiet
        try:
            self.ser.reset_input_buffer()
            while self.ser.read(4096): pass
        finally: self.ser.timeout = old

    def readn(self, n, timeout):
        old = self.ser.timeout; self.ser.timeout = 0.01
        r = b''; t0 = time.time()
        try:
            while len(r) < n and time.time() - t0 < timeout: r += self.ser.read(n - len(r))
        finally: self.ser.timeout = old
        return r

    def status(self, tries=3):
        # 160: 12 bytes and their 16-bit sum. None if no good answer (firmware before 34 doesn't answer).
        for i in range(tries):
            if i: self.drain()
            self.select(); self.ser.write(bytes([160]))
            r = self.readn(14, 0.3)
            if len(r) == 14 and (sum(r[:12]) & 0xffff) == r[12] | (r[13] << 8): break
        else: return None
        return dict(version=r[0], started=r[1] >> 7 & 1, marker=r[1] >> 6 & 1, msm=r[1] & 15, prev1=r[2], prev2=r[3],
                    inreg=r[4] & 3, csr=r[5], erase=r[6], wrok=r[7] | (r[8] << 8), wrbad=r[9] | (r[10] << 8), wrfail=r[11])

    def erase(self, sector):
        # 161: sectors 1-4 (1: the marker, in UFM1; 3 and 4: image 1). The flash takes up to 350 ms.
        self.drain(0.01); self.select()
        self.ser.write(bytes([161, sector, 255 - sector]))
        r = self.readn(1, 2.0)
        if r != b'\x01':
            raise UpdateError("board %d: erasing flash sector %d %s" % (self.board, sector,
                              "got no answer" if not r else "was refused" if r[0] == 2 else "failed"))

    def write(self, words, progress=None, what="Writing"):
        # 162 for each (address, word), with padding while the flash writes it. No answers: read back to check.
        self.select()
        chunk = 128
        for i in range(0, len(words), chunk):
            self.ser.write(b''.join(frame(a, w) + bytes([40]) * self.pad for a, w in words[i:i + chunk]))
            if progress: progress(what, i + min(chunk, len(words) - i), len(words))
        if hasattr(self.ser, 'flush'): self.ser.flush()
        time.sleep(0.01)

    def read(self, addr, n, tries=4):
        # 163: n words (1-64) from addr, 4 bytes each (low first), then the 16-bit sum of the bytes
        for i in range(tries):
            if i: self.drain()
            self.select()
            self.ser.write(bytes([163, addr >> 16, (addr >> 8) & 255, addr & 255, n]))
            r = self.readn(4*n + 2, 0.2 + 4*n*11/1.5e6*3)
            if len(r) == 4*n + 2 and (sum(r[:4*n]) & 0xffff) == r[4*n] | (r[4*n + 1] << 8):
                return np.frombuffer(r[:4*n], dtype='<u4').copy()
        raise UpdateError("board %d: no good answer reading the flash at word %d" % (self.board, addr))

    def readrange(self, addr, count, progress=None, what="Reading back"):
        out = np.empty(count, dtype=np.uint32)
        for i in range(0, count, 64):
            n = min(64, count - i)
            out[i:i + n] = self.read(addr + i, n)
            if progress and (i // 64) % 8 == 0: progress(what, i + n, count)
        return out

    def reboot(self, image):
        # 164: reconfigure from image 0 or 1 (image 0 boots image 1 again if the marker is set). No answer.
        self.drain(0.01); self.select()
        self.ser.write(bytes([164, image, 255 - image]))

    def version(self, tries=10):
        # 147: the firmware version (it also resets the board's settings)
        for i in range(tries):
            self.drain(0.02); self.select(); self.ser.write(bytes([147]))
            r = self.readn(1, 0.2)
            if r: return r[0]
            time.sleep(0.2)
        return None

def assignids(ser, nboards):
    # As init does: the boards' IDs (the first gets 0, the next 1, ...), and which is the last
    if nboards > 10: ser.write(bytes([50, 0])); ser.write(bytes([52, nboards - 1]))
    else: ser.write(bytes([0])); ser.write(bytes([20 + nboards - 1]))

def updateboard(ser, nboards, board, data, progress=None, log=print, rebooted=None):
    # Write data (an image 1 .rpd's bytes) to the board's image 1, check it, boot it, and set the marker once it runs.
    # Returns the new firmware's version. Raises UpdateError if it doesn't work. rebooted (a set): gets the board's
    # number when it is rebooted (its settings are then those of a power-up).
    def step(text, done=0, total=1):
        if progress and progress("Board %d: %s" % (board, text), done, total) is False:
            raise UpdateError("cancelled (the board will load its factory firmware at the next power-up)")
    f = Flash(ser, board, log)
    s = f.status()
    if s is None: raise UpdateError("board %d doesn't answer the updater's status (160): it needs firmware 34+, "
                                    "flashed once over JTAG (max10_adc_firmware/output_files/serial1.pof, for v9 "
                                    "boards only: NOT for v8 boards, firmware 5, which can't be updated)" % board)
    log("board %d: %s" % (board, describe(s)))
    if not s['started']: raise UpdateError("board %d: the updater hasn't started" % board)
    head = f.read(IMAGE0, 3)
    order = findorder(data, head)
    if order is None:
        raise UpdateError("board %d: the file doesn't start as the board's factory image does (%s): is it a "
                          "serial1_cfm1_auto.rpd from the dual-image build?" % (board, ' '.join('%08x' % w for w in head)))
    words = towords(data, order)
    log("board %d: the image's bytes go in the flash's words in byte order %s%s" % (board, order[0], ", bits reversed" if order[1] else ""))
    step("clearing the update marker")
    f.erase(1) # (from now on, power-ups load the factory image until the update is done)
    for attempt in range(3):
        step("erasing")
        f.erase(3); f.erase(4)
        todo = [(IMAGE1 + i, int(words[i])) for i in np.nonzero(words != 0xffffffff)[0]]
        log("board %d: writing %d words" % (board, len(todo)))
        f.write(todo, lambda w, d, t: step(w, d, t))
        for check in range(4):
            got = f.readrange(IMAGE1, IMAGEWORDS, lambda w, d, t: step(w, d, t))
            bad = np.nonzero(got != words)[0]
            if len(bad) == 0: break
            blank = bad[got[bad] == 0xffffffff]
            log("board %d: %d words not as written (%d still blank)" % (board, len(bad), len(blank)))
            if len(blank) < len(bad): break # (a word with wrong bits: erase and write it all again)
            f.write([(IMAGE1 + int(i), int(words[i])) for i in blank], lambda w, d, t: step(w, d, t), "Writing again")
        if len(bad) == 0: break
    else: raise UpdateError("board %d: the image didn't read back as written, after 3 tries" % board)
    s = f.status()
    if s is None or s['wrok'] == 0: raise UpdateError("board %d: no status after writing" % board)
    step("starting the new firmware")
    if rebooted is not None: rebooted.add(board)
    f.reboot(1)
    time.sleep(1.0)
    f.drain(0.1)
    assignids(ser, nboards)
    v = f.version()
    s = f.status()
    if v is None or s is None:
        raise UpdateError("board %d doesn't answer after booting the new firmware (power-cycle it: it then loads its "
                          "factory firmware)" % board)
    if s['msm'] != 0b0100 or s['wrok'] != 0: # (the count of words written starts again at 0 in a new configuration)
        raise UpdateError("board %d: the new firmware didn't start: %s (firmware %d). Power-ups keep loading the "
                          "factory firmware." % (board, describe(s), v))
    step("setting the update marker")
    f.write([(0, MARKER)])
    if int(f.read(0, 1)[0]) != MARKER: raise UpdateError("board %d: the update marker didn't write: power-ups load "
                                                         "the factory firmware (firmware %d runs until then)" % (board, v))
    log("board %d: firmware %d, running image 1, the update marker now set: power-ups load it" % (board, v))
    return v

def update(ser, nboards, data, boards=None, progress=None, log=print, rebooted=None):
    # Each board in turn. Returns {board: new version}.
    return {b: updateboard(ser, nboards, b, data, progress, log, rebooted) for b in (range(nboards) if boards is None else boards)}

def factory(ser, nboards, board, log=print):
    # Go back to the factory image: clear the marker, and reboot into image 0. Returns its version.
    f = Flash(ser, board, log)
    if f.status() is None: raise UpdateError("board %d doesn't answer the updater's status (160)" % board)
    f.erase(1)
    f.reboot(0)
    time.sleep(1.0); f.drain(0.1)
    assignids(ser, nboards)
    v = f.version()
    log("board %d: firmware %s, %s" % (board, v, describe(f.status())))
    return v
