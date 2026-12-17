# Tests

Checks to run after a firmware or software change. Except for `oversampling_check.py` and `host_check.py`, they need a
board, alone (not in a chain), connected over serial, with nothing else using its port. Run them from anywhere, with the board's serial
port, e.g. `python tests/firmware_checks.py COM6` (or `/dev/ttyUSB0` on Linux). None of them opens a USB2 port.

Each prints OK or FAIL for every check, and exits with code 1 if any failed. Run `clock_check.py` first: a board whose
clock is flaky garbles serial bytes, which makes the other checks fail for no fault of the firmware or software.

| Script | Needs | What it checks |
|---|---|---|
| `firmware_checks.py PORT [sections]` | firmware 27+ | Raw serial, no library. I2C writes and gain toggles all land; `147` also resets the gain relays; the clock-in watch and stray ID bytes; a command right behind an SPI write (`131`) isn't lost; self-trigger coincidences on 3 and 4 channels; slow-ADC sample counts can't hang the board; out-of-range `121` and `122` arguments are clamped; (v32+) the settings readback (`157`) and its checksum, a command sent while the board waits for a trigger is taken at once, and the arguments of `121`, `123`, `124`, `125`, `135`, `136` and `145` are kept in range. Sections: `i2c`, `reset`, `clock`, `spi`, `coincidence`, `slowadc`, `args`, `settings`, `wait`, `limits` (default: all). It turns the ADCs on and sets them up first, and off at the end. Checks for newer firmware than the board's are skipped. |
| `readout_checks.py PORT [nevents]` | firmware 25+ | Event readout through the library: every event the checksum accepts is exactly right (with and without the logic analyzer), the readout speed, and timeouts when nothing triggers. |
| `lockin_check.py PORT` | firmware 27+ | The board's lock-in sums (`138`) equal the same sums done on the event, using the ADCs' test pattern as the signal. With firmware 32+ also over 512 samples sent, read out with `153`, with the lock-in bytes' checksum. |
| `gui_check.py PORT` | | The GUI, run offscreen and clicked like a user: it starts with a busy USB2 port, its controls show the library's settings after startup and a `-script`, channel triggers and oversampling clicks, recording to file (h5 and csv: each event's saved times and sample periods are its own), File > Update firmware (with the flash writing stood in for: it pauses, shows progress and the outcome, and leaves the run button off), the info panel, and exit code 1 after a serial error. |
| `init_check.py PORT` | firmware 27+ | The library's startup puts the board's own chips in order: after stray writes leave the ADCs sending only 255s and a port expander in its other register layout, an init leaves the board working, and when its first reset is skipped, its check finds them and sets them up again. |
| `adc_timing_check.py PORT [nevents]` | firmware 25+ | The timing margin of the ADC data capture, which static timing can't check: with the ADCs' test pattern on, it delays the ADCs' data outputs in 0.5 ns steps (their register 0x03) and counts the bad samples at each step. Passes if there are none from 1.5 ns earlier to 1.5 ns later than the setting the library sets up (0xB8, 1.0 ns later than the ADCs' power-on default); prints the setup and hold margins it finds. |
| `clock_check.py PORT [seconds]` | firmware 31+ | The board's 50 MHz clock against the PC's: its count of its clock's cycles (`156`), read about once a second, has 50e6 cycles per second in every interval (to within the reads' timing and 200 ppm), and its PLL doesn't lose lock. Also prints how many replies were lost or garbled. A flaky oscillator (e.g. a bad solder joint) shows here, and as garbled serial bytes. |
| `oversampling_check.py` | no board | The library's oversampling and over-oversampling on made-up data: merged traces don't wrap to the opposite rail, flat channels give no NaNs. |
| `host_check.py` | no board | The library against a fake serial port: the ADC check at startup leaves the timebase as it was, sample periods with oversampling and resampling, the `129` limit, offset levels stay in the DAC's range, the settings check (`157`) finds a wrong setting and a garbled answer, lock-in results with a bad checksum aren't used, how long the host waits after an unanswered request, a startup that quits turns the ADCs off first, when the trigger rates are read and shown, which USB2 mode is picked, and firmware updates over serial (`libs/firmwareupdate.py`) against a fake chain of boards: words lost on the way written again, a wrong one erased and written again, and an image that doesn't load, a wrong file, firmware before 34 or a cancel all stopping with the update marker clear. |

Afterwards start the GUI as usual: its startup sets the board up again. The tests turn the ADCs off when they finish, as
the GUI does when it quits (and firmware 32+ at startup), so a board left plugged in doesn't sit there heating.

Firmware updates over serial (firmware 34+) are checked on a board with `python update_firmware.py PORT` (it writes the
image made by the last compile, reads it back, boots it, and sets the update marker once it runs) and
`python update_firmware.py PORT --status`. The firmware's side of it (commands `160`-`164`) is also simulated, with
models of the flash IPs: `sh max10_adc_firmware/sim/flashupdate/run.sh` (Icarus Verilog).
