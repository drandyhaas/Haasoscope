Commands are received in [serialprocessor.v](../max10_adc_firmware/serialprocessor.v) and handled [in the SOLVING case](../max10_adc_firmware/serialprocessor.v#L253). Each command has a starting `id` number. Some commands take additional arguments. Commands are passed along a multiboard chain so they are seen by all boards.

`0-9` tells the board its `ID`. The first board will get usually be sent a `0`, and then it sends a `1` to the next board, which then sends a `2` to the next, and so on. Board `0` is special since it creates the clock for all boards: a board given any other ID takes its clock from the board before it in the chain. Since firmware 27 it only does so when a clock is really coming in from there (see `154`), so that a stray byte 1-9 (e.g. what is left of a command whose first byte got lost) can't leave a lone board without a clock. `50` (+ 1 more byte) sets the ID the same way (firmware 17+).

`10-19` tells the board with ID 10 less to send its event data. For instance, `10` will tell board `0` to send its data. The data will be 4 channels of fast ADC data, plus additional info if other options are enabled. Each channel is sent in order, starting with channel `0`. N samples are sent for each channel, from earliest to latest in time. Each sample is one byte (8 bits), where `0` is the highest voltage for the input (e.g. 3.75V), and `255` is the lowest (e.g. -3.75V). (It's an inverting op-amp configuration.)

`20-29` tells the board with ID 20 less that it's the last one (the highest ID). For instance, sending 21 tells board with `ID 1` that it's the last board. It needs to know this in order to ignore signals on its unconnected trigger inputs on its left-side male connector.

`52` (+ 1 more byte) and `53` (+ 1 more byte) do the same as `20-29` and `30-39`, for any ID up to 255 (firmware 17+): `52 n` tells the board with ID `n` that it's the last one, and `53 n` makes the board with ID `n` the active one. (`51`, below, replaces `10-19` the same way.) The library uses them with more than 10 boards.

`30-39` tells the board with ID 30 less to be the "active" board. For instance, `31` would tell the board with `ID 1` to be active, and all other boards to the right of it to be in "passthrough". Then sending another request for some data with come from the active board, and be passed through the boards to its right. If one wanted to get the board unique max10 string from board `2`, they would send `32` followed by the command to send the unique string (142).

`100` tells all boards to "arm" their triggers, and then record a new event. Note that there is also an auto-rearm mode which will always get a new event after sending the last one (see below). If the board does not record a new event, it will continue to send the same event each time it is asked to send an event.

A board asked for its event (`10-19`, `51`, `153`) waits until it has one: up to 2 s, if the trigger doesn't fire. With firmware 32+ any byte that comes in ends the wait, and is taken as the next command (the event isn't sent: ask again). Before, it ignored everything for those 2 s, so a command sent while no trigger came (e.g. a new threshold in Normal mode) was lost.

`101`/`102` tells boards to roll / not roll the trigger. Rolling the trigger means automatically generating a trigger every 0.2 seconds (like auto mode on a scope).

`110-119` tells the active board to send the "slow ADC" (the MAX10's own 1 MHz ADC) data from a given input: `110` is input AIN1, `111` the one on pin 6, up to `118` the one on pin 14, and `119` is the FPGA's temperature sensor. The board takes N samples (set below) after the command comes, then sends them, each as 2 bytes: the first byte is the lowest 8 bits (0-255), and the second holds the higher 4 bits (0-15). It's a 12-bit ADC. So the 12-bit value is 256 times the second byte plus the first byte. With firmware 32+, if the ADC stops giving samples, the board gives up after 0.25 s with no sample, and sends nothing, instead of waiting (deaf to commands) forever.

`120` (+ 2 more bytes) is how many slow ADC samples to send. It is `256*a+b` samples, where `a` is the first byte and `b` is the second byte. For instance, `120 1 10` would send `256*1+10=266` samples. It can be 1 to 2047 (firmware 28+ keeps it in that range; with older firmware, 0 or more than 2047 hangs the board until it is power-cycled).

`121` (+ 2 more bytes) is the trigger point in time (how many samples to record before the trigger). It is `256*a+b` samples, where `a` is the first byte and `b` is the second byte. It is limited to 4 to N-16, where N is the number of samples sent (`122`), or 8192 when all are sent (firmware 32+; before, 4-8176 whatever was sent). With fewer than 20 samples sent it goes to the middle of them. (Firmware 28 and older first kept only the low 13 bits of the number: 9000 became 808.) The old advice to add pow(2,12) no longer applies: with the 8192-sample memory, that just moves the trigger point by 4096 samples.

`122` (+ 2 more bytes) is how many fast ADC samples to send. It is `256*a+b` samples, where `a` is the first byte and `b` is the second byte. For instance, `122 1 100` would send `256*1+100=356` samples. 0, or more than 8192, sends all 8192. (Firmware 28 and older kept only the low 13 bits: 8200 sent 8.) If the trigger point is then beyond the samples sent (more than the number minus 5), it is moved to the middle of them.

`123` (+ 1 more byte) is how many fast ADC samples to skip sending after each sample sent. The byte is `2^n`, e.g. if the byte is `3`, then `2^3=8` samples are skipped. It is at most 12 (firmware 32+; more sent bytes from beyond the memory).

`124` (+ 1 more byte) is the "timebase", i.e. what fraction of fast ADC samples to actually record. It is `1/2^n`, so if the byte is `3`, then `1/2^3=1/8` fast ADC samples are recorded. It is at most 22.

`125` (+ 1 more byte) sets how fast the board reads its memory out to the serial or USB2 sender: at most one byte every `2^(n+1)` ticks of the 50 MHz clock (20 ns each), and over serial no faster than the port sends them. So over serial it only slows the readout when `2^(n+1)` ticks are longer than a byte takes to send (7.3 us at 1.5 Mbaud with 2 stop bits), i.e. for `n` of 8 or more. It is at most 30. The library always sends `1`.

`126` (+ 1 more byte) is the channel to draw on the miniscreen, e.g. `126 3` would draw channel 3 on each board's mini-screen.

The mini-screen (an SSD1306 OLED, if fitted) shows a game of pong that plays itself until the board's first event is read out over serial (firmware 33+; 30-32 showed "Haasoscope", earlier ones a picture), then the chosen channel's 128 samples around the trigger, with the board's ID as marks along the top. Since firmware 33 each column is drawn as its sample is read out, wherever the trigger is in the sample memory (before, the columns past the end of the memory weren't updated), and if the ID is lowered after that, its old marks stay until those columns are drawn again.

`127` (+ 1 more byte) sets the trigger threshold for the fast ADC channels, in ADC counts (`0` is the highest voltage: the library sends `255` minus the threshold it shows).

`128` (+ 1 more byte) is the type. If the byte is `1` it fires when the ADC count rises past the threshold, if it's `0` when it falls past it. Since the ADC counts go down as the voltage goes up, `1` is a falling edge in volts, and `0` a rising one.

`129` (+ 2 more bytes) is how long a channel must be above/below the trigger threshold to fire it. It is `256*a+b`, where a is the first byte and b is the second byte: the low 13 bits are the number of samples (0 fires at once), and bit 13 (`+8192`) counts only the samples that are recorded (every `2^n`, with the `124` timebase) instead of every 8 ns one. The library always sets bit 13.

`130` (+ 1 more byte) toggles whether the trigger is active for a given channel, e.g. `130 6` would toggle the trigger activity for channel 6.

`131` (+ 2 more bytes) is for talking to the SPI interface on the fast ADCs on all boards. The first byte is the 7 bit address to send to on the ADC, and the second is the byte sent to that address. See the [max19506 datasheet](https://datasheets.maximintegrated.com/en/ds/MAX19506.pdf) for info, and/or see the example commands in `tellSPIsetup` in [the python library](https://github.com/drandyhaas/Haasoscope/blob/master/software/libs/HaasoscopeLibQt.py). With firmware 28+ the next command can follow right away; older firmware drops any byte that comes in the next ~15 us, while it sends the SPI write. `131 10 90` (0x0A 0x5A) resets all the ADCs' registers to their power-on values: the library does this at startup, since the ADCs keep their settings through a reload of the FPGA, and a stray write (from a garbled command) would otherwise last until the board's power is cycled. The same goes for the IO expanders' settings, which the library also puts back at startup (see `resetchips`).

`132/133` will send the delaycounter / carrycounter extra data (1 byte) from the active board. (Nothing is wired to them in this firmware: they are always 0.)

`134` (+ 1 more byte) toggles the x10 gain for a given channel, e.g. `134 6` would toggle the x10 gain for channel 6.

`135` (+ 2 more bytes) says how many 2us ticks to wait after sending each 32 bytes of serial data (serialdelaytimerwait). It is `256*a+b` ticks, where a is the first byte and b is the second byte. It is at most 1000 (firmware 32+: more kept the board busy for minutes per event).

`136` (+ 6 more bytes!) talks over i2c to the IO expanders and DAC on the boards. The first bytes is how many bytes of info to send (not counting address): 1 to 3 (firmware 32+ ignores the request otherwise). The second byte is the i2c address to send to. The 3rd-5th bytes are the data to send. And the 6th byte is which board ID to talk to (or 200 to talk to all boards). See `setupi2c` and `setdac` in [the python library](https://github.com/drandyhaas/Haasoscope/blob/master/software/libs/HaasoscopeLibQt.py) for examples. Since firmware 27 a request that comes while the i2c bus is busy (e.g. with the board's LED blinking) waits for it, instead of being dropped; still leave a few ms between requests, since only one can wait.

At startup (power-up, or a reload of the FPGA), firmware 32+ turns the ADCs off: it sets the first IO expander's (`0x20`) port B, where the ADCs' shutdown lines are, to all high and makes it outputs (after putting the expander back in its usual register layout, as the library's `resetchips` does). The IO expanders keep their state through a reload of the FPGA, so before, a program that quit without its cleanup left the ADCs on, heating the board. The library's init turns them on (`setupi2c`), and its cleanup off again.

`137` toggles whether data is sent back over the serial interface or the USB2 hat.

`138` (+ 2 more bytes) is how many ADC samples (`256*a+b`) to shift the reference wave by in order to be 90deg out of phase, for lockin calculations in the FPGA. When it is not 0, the board sends 16 bytes of lockin results before each event: four 32-bit numbers, low byte first: the sums of channel 2 times channel 3, and of channel 2 times the shifted channel 3 (both signed, after subtracting the means), then the means of channels 2 and 3. When the event is asked for with `153`, firmware 32+ then sends a 16-bit checksum, the sum of those 16 bytes, low byte first (and the event's own checksum after the event, as always).

With firmware 32+ the sums are over the event's own samples, starting at the first one sent: the number sent (`122`), rounded down to a power of 2 (all 8192 when all are sent), less the shift at each end. They take about 3 ms, whatever the timebase. (Firmware 27-31 summed over all 8192 samples in the memory, from wherever its read pointer was, and took longer the slower the timebase; before 27, the means were wrong and only the first half was used.) `147` sets it back to 0 (firmware 27+).

`139` toggles auto-rearming of the trigger. Without it, you need to send `100` to record a new event each time.

`140` (+ 1 more byte) sets the "runt" trigger threshold for the fast ADC channels.

`141` (+ 1 more byte) toggles the oversampling for a given channel, e.g. `141 4` would toggle oversampling for channel 4.

`142` tells the active board to send its unique 8-byte ID back over serial.

`143` toggles "high-res" mode for all channels.

`144` toggles whether the external trigger pin is active, for all boards.

-- Following commands require the [new firmware](../max10_adc_firmware/output_files)!

`145` (+ 1 more byte) is how many channels to send data for, from each board. For instance, `145 4` would send all 4 channels from all boards. Note that the logic analyzer data is the "5th channel" on each board, so `145 5` sends all 4 channels plus the logic analyzer data. It can be 1 to 5 (firmware 32+ ignores other values). The logic analyzer data is the same number of samples as and synchronous with the fast ADC data. It is 1 byte per sample: bits 0-4 are 0/1 for logic analyzer inputs 1-5 being low/high. (Only those 5 inputs are recorded: ignore bits 5-7.)

`146` (+ 3 more bytes) requests a byte to be read from i2c (e.g. ioexpander inputs) from a given i2c address, chip address, and board. The byte sent back is the one the previous `146` read (the read takes a while), so send it twice, a few ms apart, for a fresh value.

`147` requests the firmware version byte to be sent back over serial from the currently active board. It also puts most settings back to their defaults, on every board (the command goes down the chain): the trigger (thresholds, channels, type, point, coincidences, external trigger), the samples sent and skipped, the timebase, the readout speed, high-res, auto-rearm, the rolling trigger (on), USB2 (off), lockin (off), and the clock-watch self-test (off). With firmware 28+ that includes setting the gain and oversampling relays to their defaults (gain low, no oversampling); older firmware only reset its own copy of them, so the relays stayed as they were until the next `134` or `141`. Firmware 32+ also resets the time over threshold (`129`) and the serial delay (`135`), to 0.

`54` makes the last board toggle sending its clock out on its left connector (it normally doesn't). `55` steps the phase of the active board's clocks (PLL) once. `56` (+ 1 more byte) delays the external trigger by that many 8 ns ticks of the ADC clock (0-31). `57` toggles whether the boards trigger only from the boards to their right (no self-triggering). The trigger output (`trigout0`, pin 101) is high for 11 clocks (88 ns) from each trigger, in both modes (firmware 33+: before, with `57` on, it sent the channels' self-trigger bits in turn for the trigger board, which is no longer supported, nor is its clock calibration through `spareleft`). `58` toggles the fast USB2 readout (the hat's synchronous FIFO mode; the library uses it whenever the hat's EEPROM is set to 245 FIFO and ftd2xx or pyftdi is installed, and slow USB2 otherwise), and `59` toggles a cross-check of it: the board also sends the event over serial.

`148` (+ 1 more byte) is how many other channels (0-3) must fire within the hold time of a channel for the self-trigger to fire. `149` (+ 1 more byte) is that hold time, in recorded samples (default 10): how long a channel's firing counts for the coincidence, and also the dead time of the trigger rate counter. `150` toggles whether the same channel, firing again within the hold time, counts as a coincidence. `151` asks the active board for its trigger rate counter: 4 bytes, low byte first, the number of times its trigger fired since the last `151`, which resets it (firmware 22+).

`51` (+ 1 more byte) tells the board with that ID to send its event data, like `10-19` (firmware 17+). An ID of `255` makes all boards send at once (used when every board has its own USB2 hat).

`153` (+ 1 more byte) is the same as `51`, but over serial the board then also sends a 16-bit checksum: the sum of all the event bytes it just sent (including any logic analyzer data, but not lockin data), low byte first (firmware 25+). The software uses it to spot an event that lost or garbled bytes on the way, and asks for it again with another `153`: without a new `100`, the board sends the same event again. Over USB2 no checksum is sent.

`154` asks the active board whether a clock is coming in from the board before it in the chain (firmware 27+). The byte sent back has bit 0 set if a clock is coming in, bit 1 if the board is running on that clock (rather than its own oscillator), and bit 2 if the `155` self-test is on.

`155` toggles a self-test of that clock watch on all boards (firmware 27+): it then watches a 25 MHz signal made inside the board instead, so `154` should say a clock is coming in. Board IDs don't change the clock source while it is on. `147` turns it off.

`157` asks the active board for its settings (firmware 32+), to check that the commands sent to set it up all got there. It sends back 24 bytes, then their 16-bit sum (low byte first): its ID, the trigger thresholds (`127`, `140`), the trigger channels (high 4 bits) and type (low 4), the time over threshold (`129`, 2 bytes), the trigger point (`121`, 2 bytes), the samples sent (`122`, 2 bytes, 0 for all), the timebase (`124`), the samples skipped (`123`, high 4 bits) and channels sent (`145`, low 3 bits), the readout speed (`125`), the serial delay (`135`, 2 bytes), a byte of flags (from bit 7 down: high-res, external trigger, no self-trigger, auto-rearm, USB2, fast USB2, the fast USB2 cross-check, rolling trigger), the gain relays (high 4 bits) and oversampling (low 4), the lockin shift (`138`, 2 bytes), the external trigger delay (high 5 bits), same-channel coincidence and the coincidences required (low 2), the coincidence hold time (`149`), the mini-screen channel (`126`), the clock flags and slow ADC samples' high bits (bit 6: it's the last board, 5: it sends its clock left, 4: clock slave, 3: the `155` self-test, bits 2-0: `120`'s bits 10-8), and the slow ADC samples' low byte. Two-byte numbers are low byte first. See `readsettings` in the library, which checks them at startup.

`156` asks the active board for a check of its clock (firmware 31+). It sends back 6 bytes: a count of its 50 MHz clock's cycles since power-up (32 bits, low byte first, wrapping around every 86 s), how many times its PLL has lost lock since power-up (stops at 255), and a check byte, the sum of the other 5 bytes (mod 256). Reading the count twice and comparing with the PC's clock gives the board's clock frequency: see `tests/clock_check.py`. A flaky oscillator (e.g. from a bad solder joint) shows as a wrong frequency or lost locks, and as garbled serial bytes, since the serial port runs on that clock.

