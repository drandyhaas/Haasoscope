# Haasoscope v24–v35 improvements

In three days (December 15–17, 2026) the board's firmware went from v24 to v35, with the Python software alongside. A board with a USB2 hat now needs no serial cable and updates its own firmware, with the factory image kept as a fallback. Events read over serial are checksummed and the board's settings read back, so a lost or garbled byte no longer reaches the display or goes unnoticed.

| Key figure | |
|---|---|
| **~1,000 events/s** | in fast USB2, now chosen automatically (slow USB2: about 77/s) |
| **0** corrupted events shown over serial | the serial chip corrupts 1–3%, now caught and re-read |
| **5 s** | to update a board's firmware over its hat (18 s over serial) |
| **23 million** command bytes | through the hat in a 2-minute stress test, without an error |
| **1,282** logic elements freed | by the new mini-screen logic, spent on updates and the hat link |

## Still open

- **Issue 87:** in fast USB2 the hat's data pins and RD# miss the FT232H's setup time at the slow 85 °C corner (by up to about 0.8 ns with a realistic pin load). The board is clean at room temperature; RD# can't be fixed in firmware on this board. Next board revision: route the hat's clock to pin 90, a clock pin.
- **Issue 90:** several boards, each with its own hat, are so far tested only against a simulated chain.
- **Issue 89:** the mini-screen checks on a board.
- A real power cycle into an updated firmware image hasn't been tried yet. The FPGA is 93% full (7,518 logic elements).

## Twelve firmware versions

| Version | Headline |
|---|---|
| v24 | USB2 write timeout, serial fallback |
| v25 | Checksummed event readout |
| v26 | First event byte valid |
| v27 | Clock-in watch, queued I2C |
| v28 | Relays reset, queued SPI, limits |
| v29 | Argument limits, pins locked |
| v30 | Idle while the PLL is unlocked |
| v31 | ADC data in I/O registers |
| v32 | Settings readback, ADCs off at power-up |
| v33 | Pong, fast USB2 by default |
| v34 | Firmware updates over serial |
| v35 | Commands over the hat |

## The USB2 hat runs the board on its own

Fast USB2 by default, and since v35 no serial cable at all.

| Change | Version | Gain |
|---|---|---|
| Fast USB2 (the hat's 60 MHz mode) on by default and auto-detected | v33 | **About 1,000 events/s**, against about 77/s in slow USB2, with no command-line options; falls back to slow USB2, then serial |
| Commands over the hat | v35 | A board with a hat **needs no serial cable** and can be powered by the hat; in a chain each board's commands go to its own hat |
| Hat put back in its EEPROM's mode when fast USB2 ends | software | Slow USB2 after fast USB2 got every byte 2–5 times and stalled the board; now clean |
| USB2 write timeout and fallback to serial | v24 | A non-hat FT232H, taken for a hat, hung the board until a power cycle; now it falls back in about 0.9 s |
| Safer fast USB2 handover between clock domains | v33 | A missing hat clock can't hang readout |
| Hat stress test (`software/tests/hat_stress.py`) | tests | Fast USB2: 23.0 million command bytes, 1.43 million settings answers and 118,969 test-pattern events (244 MB) in 5 minutes, **no errors**; slow USB2 also clean |

## Events and commands arrive intact

Every event checked, every setting read back.

| Change | Version | Gain |
|---|---|---|
| Checksummed event readout with retry | v25 | The serial chip corrupts 1–3% of events; now **no corrupted event reaches the display** |
| Serial delay chosen automatically, then made steadier | v25, software | Starts at full speed and slows only when that costs less than the retries; one burst no longer keeps it slow for minutes |
| First event byte valid | v26 | Channel 0 sample 0 was stale in 4 of 10 events; now 0 of 25 |
| Event timeout restarts once the event is ready | v26 | A late trigger no longer cuts an event short |
| Any command ends the wait for a trigger | v32 | Command bytes were dropped for up to 2 s |
| I2C requests queued | v27 | Bursts of writes lost their last write **47 times in 100; now never** |
| ADC setup (SPI) writes queued | v28 | A command right behind one was lost, on every board; the 10 ms pauses at startup are gone |
| Settings readback (157), checked at startup | v32 | Settings that didn't arrive are found and sent again |

## A stray byte or a glitch no longer needs a power cycle

Limits, watches and resets at startup.

| Change | Version | Gain |
|---|---|---|
| Clock-in watch | v27 | One stray byte (1–9) stopped a lone board; now it takes the next board's clock only if one is really coming in |
| Out-of-range arguments limited | v28, v29, v32 | 120 outside 1–2047 left the board deaf until a power cycle; 121/122 turned 9000 into 808 and 8200 into 8 |
| Trigger fixes | v28 | External trigger delays 13–31, and same-channel coincidence, never fired; now they do |
| 147 resets the gain relays | v28 | The relays and the FPGA agree after a reset |
| Logic held idle while the PLL is unlocked; safe state machines | v30 | A glitching clock can't leave the board in a stray state |
| ADCs and port expanders reset and checked at startup | software | A garbled command no longer lasts until a power cycle (ADCs sending only 255s, LEDs dead); about 0.4 s more at startup |
| ADCs off at power-up | v32 | A reloaded or power-cycled board doesn't sit there heating up |
| Hat's write line idle at power-up; all pins locked | v29 | No junk byte written to the hat; a recompile can't move an output onto a wired pin |

## Boards update their own firmware

No JTAG cable, and a factory image to fall back on.

| Change | Version | Gain |
|---|---|---|
| Two images in the flash, updates over serial | v34 | The factory image stays as a fallback if an update fails; `update_firmware.py` and File > Update firmware in the GUI |
| Updates over the hat | v35 | **5 s per board**, against 18 s over serial |

## Smaller logic, steadier timing

Space freed by the mini-screen paid for updates and the hat link.

| Change | Version | Gain |
|---|---|---|
| Mini-screen start text drawn from a small font | v30 | Its driver went from 663 to 107 logic elements; worst setup slack 0.286 → 0.491 ns |
| Pong start screen and smaller screen logic | v33 | **1,282 fewer logic elements**, down to 5,523 (68%), later spent on v34's updater and v35's hat link (7,518, 93%) |
| ADC data captured in the I/O cells | v31 | The ADC sampling point no longer moves between builds |
| ADC data timing set to the middle of the window | software | From 1–1.5 ns of margin on one side to no bad samples within ±1.5 ns |
| Hat timing constraints from the datasheet | v33 | Were 1 ns placeholders, with outputs missing by 3.2 ns; now short by 0.28 ns, at the slow 85 °C corner only (issue 87) |
| Scoped timing constraints; clock-crossing fixes | v30 | Paths left untimed by mistake are now checked |
| Build for the production chip (10M08SAE144C8G) | v34 | Same image and timing as the engineering-sample build; closes issue 92 |

## The numbers on screen and on disk are right

Software fixes to the measurements themselves.

| Change | Version | Gain |
|---|---|---|
| Lock-in fixes | v27, v32 | Means were doubled and covered only half the samples; now they match a recomputation exactly, 3 ms per event, checksummed |
| Oversampling fixes | software | Clipped samples flipped to the opposite rail (322 in a test), a ±20 signal came out as ±50, and a channel's trigger was mixed up; all fixed |
| Recorded sample periods and times | software | Were wrong when zoomed, oversampled or resampled, and HDF5 times changed units with the zoom; now right for each channel, always in ns |
| Calibrations with several boards | software | Each file was applied to another board's channels; existing files now work in any chain |

## The GUI holds up, and every part has a check

Fixes, cleanup and 12 test scripts.

| Change | Version | Gain |
|---|---|---|
| GUI fixes | software | Persist no longer stops acquisition; the info panel runs; the USB2 box works with normal trigger; the controls show the real settings; no crashes from bad calibration files or missing decode support; unattended runs return exit codes |
| Trigger board support removed | v33 | The trigger output is kept; the GUI and library are simpler |
| Cleanup | software | Dead firmware and Python 2 files removed (the build is byte-identical); new `board_info.py`; install notes updated |
| Test scripts in `software/tests` | tests | 12 of them: firmware, readout, lock-in, GUI, oversampling, host, clock, ADC timing, init, USB2, hat and hat stress, each printing OK or FAIL; plus simulations of the firmware updater and the hat link |

---

Commits 10703c3 to bacbe4e on master. Measurements are from one board on the bench at room temperature.
