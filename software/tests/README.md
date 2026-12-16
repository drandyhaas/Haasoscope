# Tests

Checks to run after a firmware or software change. Except for `oversampling_check.py`, they need a board, alone (not in
a chain), connected over serial, with nothing else using its port. Run them from anywhere, with the board's serial
port, e.g. `python tests/firmware_checks.py COM6` (or `/dev/ttyUSB0` on Linux). None of them opens a USB2 port.

Each prints OK or FAIL for every check, and exits with code 1 if any failed.

| Script | Needs | What it checks |
|---|---|---|
| `firmware_checks.py PORT [sections]` | firmware 27+ | Raw serial, no library. I2C writes and gain toggles all land; `147` also resets the gain relays; the clock-in watch and stray ID bytes; a command right behind an SPI write (`131`) isn't lost; self-trigger coincidences on 3 and 4 channels; slow-ADC sample counts can't hang the board; out-of-range `121` and `122` arguments are clamped. Sections: `i2c`, `reset`, `clock`, `spi`, `coincidence`, `slowadc`, `args` (default: all). Checks for newer firmware than the board's are skipped. |
| `readout_checks.py PORT [nevents]` | firmware 25+ | Event readout through the library: every event the checksum accepts is exactly right (with and without the logic analyzer), the readout speed, and timeouts when nothing triggers. |
| `lockin_check.py PORT` | firmware 27+ | The board's lock-in sums (`138`) equal the same sums done on the event, using the ADCs' test pattern as the signal. |
| `gui_check.py PORT` | | The GUI, run offscreen and clicked like a user: it starts with a busy USB2 port, its controls show the library's settings after startup and a `-script`, channel triggers and oversampling clicks, recording to file (h5 and csv: each event's saved times and sample periods are its own), the info panel, and exit code 1 after a serial error. |
| `init_check.py PORT` | firmware 27+ | The library's startup puts the board's own chips in order: after stray writes leave the ADCs sending only 255s and a port expander in its other register layout, an init leaves the board working, and when its first reset is skipped, its check finds them and sets them up again. |
| `oversampling_check.py` | no board | The library's oversampling and over-oversampling on made-up data: merged traces don't wrap to the opposite rail, flat channels give no NaNs. |

Afterwards start the GUI as usual: its startup sets the board up again.
