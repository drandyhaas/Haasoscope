"""Check a Haasoscope board without the GUI: firmware version, unique ID, switch positions, and one short event.
It sets the board(s) up with a minimal set of commands first (see commands.md), so close the GUI before running it.

usage: python board_info.py -p PORT [-n NUMBER_OF_BOARDS] [-b BOARD]
  e.g. python board_info.py -p COM6     or     python board_info.py -p /dev/ttyUSB0
Board 0 is the one the USB serial cable is plugged into; -n is how many boards are daisy-chained there."""
import argparse, time
from serial import Serial

parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
parser.add_argument('-p', '--port', required=True, help='serial port, e.g. COM6 or /dev/ttyUSB0')
parser.add_argument('-n', '--numboards', type=int, default=1, help='number of boards in the chain (default 1)')
parser.add_argument('-b', '--board', type=int, default=0, help='which board to look at (default 0)')
args = parser.parse_args()
b, n = args.board, args.numboards
nsamples = 10

ser = Serial(args.port, 1500000, timeout=1.0, stopbits=2)
def send(*cmd): ser.write(bytes(cmd))
def ask(*cmd, nbytes=1):
    ser.reset_input_buffer(); send(*cmd); return ser.read(nbytes)

send(100); time.sleep(0.05) # (completes anything a previous program left half-sent)
# board IDs (0 for this board, 1 for the next, ...), and which board is the last one (0 and 20+ only go up to 10 boards)
if n > 10: send(50, 0, 52, n - 1)
else: send(0, 20 + n - 1)
time.sleep(0.05)
ser.reset_input_buffer()

def makeactive(): send(30 + b) if b < 10 else send(53, b) # (53 is firmware 17+; before, its argument would set the board's ID)
makeactive()
r = ask(147); version = r[0] if r else None
print(f'board {b}: firmware version', version if version is not None else 'no answer (firmware older than 5, or no board)')
v8 = version is None or version < 15 # (a v8 board, or older: no switches, and the v9 boards' firmware isn't for it)
if version is not None and v8: print(f"board {b}: a v8 board: never write the v9 boards' firmware (max10_adc_firmware) to it")

makeactive(); r = ask(142, nbytes=8)
print(f'board {b}: unique ID', r.hex() if len(r) == 8 else f'(got {len(r)} of 8 bytes)')

if version is not None and version >= 27:
    makeactive(); r = ask(154)
    if r: print(f'board {b}: clock coming in from the previous board: {"yes" if r[0] & 1 else "no"}; '
                f'running on {"that clock" if r[0] & 2 else "its own oscillator"}')


# A minimal set of commands to set the boards up properly (after the 147 above, which resets some settings)
commands = [
    [135, 0, 100], # serialdelaytimerwait of 100
    [122, 0, nsamples], # number of samples
    [123, 0], # send every sample
    [124, 3], # downsample 3
    [125, 1], # tickstowait 1
    [136, 2, 0x20, 0x00, 0x00, 0, 200], # I/O expander 1 port A: outputs (gain and oversampling switches)
    [136, 2, 0x20, 0x01, 0x00, 0, 200], # I/O expander 1 port B: outputs
    [136, 2, 0x21, 0x00, 0x00, 0, 200], # I/O expander 2 port A: outputs (LEDs)
] + ([] if v8 else [
    [136, 2, 0x21, 0x01, 0xff, 0, 200], # I/O expander 2 port B: inputs (the switches)
    [136, 2, 0x21, 0x0d, 0xff, 0, 200], # I/O expander 2 port B: pull-up resistors on
]) + [
    [136, 2, 0x20, 0x12, 0xf0, 0, 200], # I/O expander 1 port A value
    [136, 2, 0x20, 0x13, 0x0f, 0, 200], # I/O expander 1 port B value (turns on the ADCs)
    [136, 2, 0x21, 0x12, 0x00, 0, 200], # I/O expander 2 port A value
    [131, 8, 0], # ADC: offset
    [131, 6, 16], # ADC: offset binary output
    [131, 4, 36], # ADC: termination A
    [131, 5, 36], # ADC: termination B
    [131, 1, 0], # ADC: not multiplexed
] + [[136, 3, 0x60, 0x50 + 2 * ch, 0x88, 0x16, bd] for bd in range(n) for ch in range(4)] # DAC offsets, mid-range
for cmd in commands:
    send(*cmd); time.sleep(0.05)
ser.reset_input_buffer()

# the switches are on I/O expander 2 port B; a read sends back the byte the previous read got, so read twice
makeactive(); ask(146, 0x21, 0x13, b); time.sleep(0.01); makeactive(); r = ask(146, 0x21, 0x13, b)
if v8: print(f'board {b}: no gain and termination switches to read (v9 boards have them)')
elif r:
    sw = r[0]
    print(f'board {b}: switches {sw:08b}:',
          ', '.join(f'ch{c} {"1M" if sw >> c & 1 else "50"} Ohm' for c in range(4)) + ';',
          ', '.join(f'ch{c} {"super" if sw >> (c + 4) & 1 else "normal"} gain' for c in range(4)))
else: print(f'board {b}: no switch data')

send(101); time.sleep(0.05) # rolling trigger, so there is an event even with no signal
ser.reset_input_buffer(); send(100); time.sleep(0.3); send(10 + b) if b < 10 else send(51, b) # (51 is firmware 17+)
r = ser.read(4 * nsamples)
if len(r) == 4 * nsamples:
    for c in range(4): print(f'board {b}: event ch{c}:', list(r[c * nsamples:(c + 1) * nsamples]))
else: print(f'board {b}: event: got {len(r)} of {4 * nsamples} bytes')
send(136, 2, 0x20, 0x13, 0xff, 0, 200); time.sleep(0.05) # the ADCs off again, on all boards (as the GUI leaves them)
ser.close()
