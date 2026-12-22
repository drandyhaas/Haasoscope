# Haasoscope v24–v39 improvements

In five days (December 15–19, 2026) the board's firmware went from v24 to v39, with the Python software alongside. A board with a USB2 hat now needs no serial cable and updates its own firmware, with the factory image kept as a fallback. Events read over serial are checksummed and the board's settings read back, so a lost or garbled byte no longer reaches the display or goes unnoticed.

| Key figure | |
|---|---|
| **~1,000 events/s** | in fast USB2, now chosen automatically (slow USB2: about 77/s) |
| **0** corrupted events shown over serial | the serial chip corrupts 1–3%, now caught and re-read |
| **5 s** | to update a board's firmware over its hat (18 s over serial) |
| **121 million** command bytes | through the hat in a 12-minute stress test, with 7.5 million answers, without an error (v36) |
| **1,282** logic elements freed | by the new mini-screen logic, spent on updates and the hat link |

## Still open

- **Issue 87:** in fast USB2 the hat's data pins and RD# miss the FT232H's setup time in timing analysis: RD# by 1.95 ns at the slow 85 °C corner and 1.15 ns at slow 0 °C, now that the model includes the board's traces, the hat clock's delay and the pins' loads (v39). The hat's reads and writes run clean on the bench, but for one case: while board 0 of a chain sends its clock on to board 1, a reply byte to its hat is lost about once in 5–10 minutes of full-rate commands (4 in 18.6 million answers, v38), and none with that output off (13.7 million). Each reply byte has its own WR# edge, and WR# is the output closest to missing setup; events, which hold WR# low across bytes, were clean (832 MB). RD# can't be fixed in firmware on this board. Next board revision: route the hat's clock to pin 90, a clock pin, with a short trace.
- **Issues 93–95** (issue 90, closed): two chained boards, each with its own hat, pass every test script that takes `--boards=N`, a lost clock, firmware updates through the chain (over the hats and over serial), and the triggers between boards, with the ADCs' test pattern and with a real signal through a T (v39: below). With a continuous 2 MHz signal, 2–3% of events still catch different cycles on the two boards: a trigger that comes in the few clocks between their arms (#94). The traces are shifted only when one board's channels trigger (#93), and the clock phase is calibrated only at start-up (#95). Board 0 passes on the bytes it takes from its hat through an 8-byte FIFO; since v38 it takes them only as fast as it passes them on, so the software no longer paces them (below): a 128-byte burst to board 0's hat now goes in one write and reaches both boards.
- The FPGA is 96% full (7,752 logic elements).
- v8 boards: checked on one board, on its own, over serial, with the ADCs' test pattern and a 1 MHz square wave (Dec 22: below). The trigger inputs, a USB2 hat, over-oversampling and a chain of them haven't been.

## Sixteen firmware versions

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
| v36 | Hat flushes (SIWU#) to the datasheet |
| v37 | Averaging's first sample right |
| v38 | Whole-memory events in order; hat bytes paced by the chain |
| v39 | Boards in a chain arm together |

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
| SIWU# (the hat's flush to the PC) held 250 ns, and never during a write | v36 | In 12 minutes of commands on a warm board, v35 lost one byte from 4 of 7.86 million answers (SIWU# was low 50 ns, and could overlap the next answer's first byte); v36, in the same test: **0 of 7.52 million**, and 714,196 events (1.46 GB) clean |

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
| Logic held idle while the PLL is unlocked; safe state machines | v30 | A glitching clock can't leave the board in a stray state; when the board giving it its clock rebooted, a second board kept all 31 of its settings and answered at once |
| ADCs and port expanders reset and checked at startup | software | A garbled command no longer lasts until a power cycle (ADCs sending only 255s, LEDs dead); about 0.4 s more at startup |
| ADCs off at power-up | v32 | A reloaded or power-cycled board doesn't sit there heating up |
| Hat's write line idle at power-up; all pins locked | v29 | No junk byte written to the hat; a recompile can't move an output onto a wired pin |

## Boards update their own firmware

No JTAG cable, and a factory image to fall back on.

| Change | Version | Gain |
|---|---|---|
| Two images in the flash, updates over serial | v34 | The factory image stays as a fallback if an update fails; `update_firmware.py` and File > Update firmware in the GUI |
| Updates over the hat | v35 | **5 s per board**, against 18 s over serial |
| Updates through a chain | v35 | Two chained boards, each with its hat, updated in 18 s (37 s over serial), sent back to their factory images (`--factory`) and updated again; a power cycle loads the updated image |

## Smaller logic, steadier timing

Space freed by the mini-screen paid for updates and the hat link.

| Change | Version | Gain |
|---|---|---|
| Mini-screen start text drawn from a small font | v30 | Its driver went from 663 to 107 logic elements; worst setup slack 0.286 → 0.491 ns |
| Pong start screen and smaller screen logic | v33 | **1,282 fewer logic elements**, down to 5,523 (68%), later spent on v34's updater and v35's hat link (7,518, 93%) |
| ADC data captured in the I/O cells | v31 | The ADC sampling point no longer moves between builds |
| ADC data timing set to the middle of the window | software | From 1–1.5 ns of margin on one side to no bad samples within ±1.5 ns |
| Hat timing constraints from the datasheet | v33 | Were 1 ns placeholders, with outputs missing by 3.2 ns; now short by 0.28 ns, at the slow 85 °C corner only (issue 87) |
| Hat timing modelled with the board's traces, the hat clock's delay and the pins' loads | v36 | The analysis shows the real margins (RD# short by 1.94 ns at slow 85 °C, 1.97 in v38's build and 1.95 in v39's, issue 87); OE#, timed over its two clocks, passes with 15.5 ns to spare |
| Scoped timing constraints; clock-crossing fixes | v30 | Paths left untimed by mistake are now checked |
| Build for the production chip (10M08SAE144C8G) | v34 | Same image and timing as the engineering-sample build; closes issue 92 |
| Start of a downsampled acquisition registered a clock early | v39 | The 125 MHz domain's worst setup slack was −0.30 ns at slow 85 °C in v39's first build; now +0.72 ns |
| Hold margin for the event memories' read | v39 | Their read clock is a mux in logic and arrives about 3 ns late; one build missed hold there by 0.06 ns at slow 0 °C. A minimum delay of 0.3 ns now asks for margin: worst hold +0.32 ns |

## The numbers on screen and on disk are right

Software fixes to the measurements themselves.

| Change | Version | Gain |
|---|---|---|
| Lock-in fixes | v27, v32 | Means were doubled and covered only half the samples; now they match a recomputation exactly, 3 ms per event, checksummed |
| Oversampling fixes | software | Clipped samples flipped to the opposite rail (322 in a test), a ±20 signal came out as ±50, and a channel's trigger was mixed up; all fixed |
| Recorded sample periods and times | software | Were wrong when zoomed, oversampled or resampled, and HDF5 times changed units with the zoom; now right for each channel, always in ns |
| Calibrations with several boards | software | Each file was applied to another board's channels; existing files now work in any chain |
| Commands through a chain | software, v38 | Board 0 passes each byte on at 1.5 Mbaud through an 8-byte FIFO, but took bytes from its hat at once: a burst of 8 commands or more lost most of them on the way to board 1, which then misread the rest. For v35–v37 the library writes at most 7 bytes in any 1 ms to the hat of a board that isn't the last; a 64-command burst now reaches every board, and events are as fast as before. v38 takes a byte from its hat only when the FIFO has room, so the library sends at full speed: on two boards a 128-byte burst goes in one write and reaches both, and board 0 takes commands at up to 73 kB/s instead of 2.7 |
| Averaging's first sample | v37, software | With averaging on, an event triggered at once could start with a partial sum: a quarter of the signal at downsample 2, in 120 of 800 events on two boards with a noisy input; now 0 of 800. For older firmware, including v8 boards', the software shows sample 1's value there |
| Triggers between chained boards | v39, software | Each board armed when the arm command reached it, 7.4 µs a hop after the one before, but passed triggers on regardless: with a fast continuous signal the boards caught different cycles, so their traces were offset by random whole periods. Now every board arms when the last one does, within 3 clocks in simulation, and doesn't answer for an event before it has armed. At start-up the software steps board 1's clock phase clear of the points where a trigger's hop gains or loses a clock (board 1's PLL locks in one of two phases, 4 ns apart, and in one the round trip was 2 samples, in the other 3). It then shifts each board's trace by its trigger's delay: a signal that reaches both boards at once is shown on both within 1.2 ns (it was 10.8 or 12.8 ns, depending on which board triggered). Checked with a 2 MHz signal through a T: the same offset in 100 of 100 events with bursts, and in 97–98 of 100 with a continuous signal (before, it scattered over the whole period). Trigger auto rearm, which armed each board as its own event went out, is no longer used with several boards |
| Whole-memory events | v38 | With all 8192 samples read, the acquisition's last memory write landed on the event's first or second sample, one sample newer than its last; in 1 event in 2^downsample its first sample was its newest. Now every event is whole and in order: simulated at 7 downsamplings, and the ADC timing check passes on two boards with every sample checked (v37 passed it only with the first two samples skipped) |

## Older boards work with this software

v8 boards (firmware 5) and v9 boards with their first firmware can't be updated over USB, so the software works around what their firmware lacks. These are checked against a fake board in `host_check.py`, and most of them on a real v8 board with `old_firmware_check.py`. v8 boards are wired differently: the firmware in `max10_adc_firmware` is for v9 boards only, and the GUI, `board_info.py` and the README now say so.

| Change | Firmware | Gain |
|---|---|---|
| Trigger time sent with its flag at the right bit | <18 | The flag was dropped, so the time over threshold counted ADC clocks instead of samples (wrong by 2^downsample) |
| Lock-in sums divided by the samples they cover | <27 | Amplitudes were half what they should be |
| No more samples than the board records (4096) | <18 | With `-r13` every event came up short |
| Commands the board doesn't have aren't sent | <18–21 | The GUI showed modes the board ignored, and an external-trigger delay's argument would have been taken as a command |
| ADCs left at their default data timing | <31 | The new timing was measured only with v31+'s I/O-register capture |
| Each serial event read twice, used when two copies agree | <25 | No checksum before v25: garbled events (1–3% over the serial chip) are now dropped instead of shown |
| An event whose first copy lost bytes asked for again | <25 | It was dropped: 3% of 512-sample events on a v8 board, 10�14% of 4096-sample ones; now 0 of 400 |
| Channel 0's stale first sample replaced | <26 | It held the previous event's value |
| Every channel's first sample replaced when all 4096 are read, downsampled | <18 | It came from just after the event's end, in every event (with averaging off; with it on, it was replaced already) |
| Commands held while a board may wait for a trigger | <32 | A setting changed in Normal mode with no trigger was dropped |
| I2C writes sent twice; gain port read back | <27 | A write that met an LED update was lost, leaving a relay unswitched |
| Oversampling merges the two ADCs' samples in the order they were taken | <18 | The order changed with the firmware in May 2021, and the software's with it: on a v8 board each pair of samples was swapped since, a zigzag on every edge. With a 1 MHz square wave, clean edges in 20 of 20 events (0 of 20 before) |
| Modes noted, and turned back after a crash | <20 | Their 147 doesn't reset the modes: after a crash, toggles went the wrong way until a power cycle |
| A busy board asked again at startup | all | A board still waiting for a trigger, or stuck writing to its hat, made startup quit |

## The GUI holds up, and every part has a check

Fixes, cleanup and 14 test scripts.

| Change | Version | Gain |
|---|---|---|
| GUI fixes | software | Persist no longer stops acquisition; the info panel runs; the USB2 box works with normal trigger; the controls show the real settings; no crashes from bad calibration files or missing decode support; unattended runs return exit codes |
| Trigger board support removed | v33 | The trigger output is kept; the GUI and library are simpler |
| Cleanup | software | Dead firmware and Python 2 files removed (the build is byte-identical); new `board_info.py`; install notes updated |
| Test scripts in `software/tests` | tests | 14 of them: firmware, readout, lock-in, GUI, oversampling, host, clock, ADC timing, init, USB2, hat, hat stress, a lost clock and the triggers between boards, each printing OK or FAIL, and most of them on one board or a chain (`--boards=N`); plus simulations of the firmware updater, the hat link, the averaging, the sample memory's writes and the arm in a chain |

---

Commits from 10703c3 on master, through v39 and the older-board workarounds. Measurements are from one board, or two chained, on the bench at room temperature.
