Commands are received in [serialprocessor.v](../max10_adc_firmware/serialprocessor.v) and handled [in the SOLVING case](../max10_adc_firmware/serialprocessor.v#L253). Each command has a starting `id` number. Some commands take additional arguments. Commands are passed along a multiboard chain so they are seen by all boards.

`0-9` tells the board its `ID`. The first board will get usually be sent a `0`, and then it sends a `1` to the next board, which then sends a `2` to the next, and so on. Board `0` is special since it creates the clock for all boards: a board given any other ID takes its clock from the board before it in the chain. Since firmware 27 it only does so when a clock is really coming in from there (see `154`), so that a stray byte 1-9 (e.g. what is left of a command whose first byte got lost) can't leave a lone board without a clock. `50` (+ 1 more byte) sets the ID the same way (firmware 17+).

`10-19` tells the board with ID 10 less to send its event data. For instance, `10` will tell board `0` to send its data. The data will be 4 channels of fast ADC data, plus additional info if other options are enabled. Each channel is sent in order, starting with channel `0`. N samples are sent for each channel, from earliest to latest in time. Each sample is one byte (8 bits), where `0` is the highest voltage for the input (e.g. 3.75V), and `255` is the lowest (e.g. -3.75V). (It's an inverting op-amp configuration.)

`20-29` tells the board with ID 20 less that it's the last one (the highest ID). For instance, sending 21 tells board with `ID 1` that it's the last board. It needs to know this in order to ignore signals on its unconnected trigger inputs on its left-side male connector.

`30-39` tells the board with ID 30 less to be the "active" board. For instance, `31` would tell the board with `ID 1` to be active, and all other boards to the right of it to be in "passthrough". Then sending another request for some data with come from the active board, and be passed through the boards to its right. If one wanted to get the board unique max10 string from board `2`, they would send `32` followed by the command to send the unique string (142).

`100` tells all boards to "arm" their triggers, and then record a new event. Note that there is also an auto-rearm mode which will always get a new event after sending the last one (see below). If the board does not record a new event, it will continue to send the same event each time it is asked to send an event.

`101`/`102` tells boards to roll / not roll the trigger. Rolling the trigger means automatically generating a trigger every 0.2 seconds (like auto mode on a scope).

`110-119` tells boards to send the "slow ADC" data from a given pin. For instance, 110 sends the data from all boards from slow ADC input 1 (pin 6), 118 would send slow ADC data from input 8 (pin 14), etc. The data is sent as N samples (set below), and each sample is 2 bytes. The first byte is the lowest 8 bits (0-255), and the second holds the higher 4 bits (0-15). It's a 12-bit ADC. So the 12-bit value is 256 times the second byte plus the first byte.

`120` (+ 2 more bytes) is how many slow ADC samples to send. It is `256*a+b` samples, where `a` is the first byte and `b` is the second byte. For instance, `120 1 10` would send `256*1+10=266` samples. It can be 1 to 2047 (firmware 28+ keeps it in that range; with older firmware, 0 or more than 2047 hangs the board until it is power-cycled).

`121` (+ 2 more bytes) is the trigger point in time (how many samples to record before the trigger). It is `256*a+b` samples, where `a` is the first byte and `b` is the second byte. It is limited to 4-8176. (Firmware 28 and older first kept only the low 13 bits of the number: 9000 became 808.) The old advice to add pow(2,12) no longer applies: with the 8192-sample memory, that just moves the trigger point by 4096 samples.

`122` (+ 2 more bytes) is how many fast ADC samples to send. It is `256*a+b` samples, where `a` is the first byte and `b` is the second byte. For instance, `122 1 100` would send `256*1+100=356` samples. 0, or more than 8192, sends all 8192. (Firmware 28 and older kept only the low 13 bits: 8200 sent 8.) If the trigger point is then beyond the samples sent (more than the number minus 5), it is moved to the middle of them.

`123` (+ 1 more byte) is how many fast ADC samples to skip sending after each sample sent. The byte is `2^n`, e.g. if the byte is `3`, then `2^3=8` samples are skipped.

`124` (+ 1 more byte) is the "timebase", i.e. what fraction of fast ADC samples to actually record. It is `1/2^n`, so if the byte is `3`, then `1/2^3=1/8` fast ADC samples are recorded.

`125` (+ 1 more byte) is the number of clock ticks (20ns) to wait between sending serial bytes. It is `2^n`, so if the byte is `4`, then `2^4=16` ticks are waited.

`126` (+ 1 more byte) is the channel to draw on the miniscreen, e.g. `126 3` would draw channel 3 on each board's mini-screen.

`127` (+ 1 more byte) sets the trigger threshold for the fast ADC channels.

`128` (+ 1 more byte) is the type. If the byte is `1` it's a rising edge, if it's `0` it's falling.

`129` (+ 2 more bytes) is how long a channel must be above/below the trigger threshold to fire it. It is `256*a+b samples`, where a is the first byte and b is the second byte.

`130` (+ 1 more byte) toggles whether the trigger is active for a given channel, e.g. `130 6` would toggle the trigger activity for channel 6.

`131` (+ 2 more bytes) is for talking to the SPI interface on the fast ADCs on all boards. The first byte is the 7 bit address to send to on the ADC, and the second is the byte sent to that address. See the [max19506 datasheet](https://datasheets.maximintegrated.com/en/ds/MAX19506.pdf) for info, and/or see the example commands in `tellSPIsetup` in [the python library](https://github.com/drandyhaas/Haasoscope/blob/master/software/libs/HaasoscopeLibQt.py). With firmware 28+ the next command can follow right away; older firmware drops any byte that comes in the next ~15 us, while it sends the SPI write. `131 10 90` (0x0A 0x5A) resets all the ADCs' registers to their power-on values: the library does this at startup, since the ADCs keep their settings through a reload of the FPGA, and a stray write (from a garbled command) would otherwise last until the board's power is cycled. The same goes for the IO expanders' settings, which the library also puts back at startup (see `resetchips`).

`132/133` will send the delaycounter / carrycounter extra data (1 byte) from the active board.

`134` (+ 1 more byte) toggles the x10 gain for a given channel, e.g. `134 6` would toggle the x10 gain for channel 6.

`135` (+ 2 more bytes) says how many 2us ticks to wait after sending each 32 bytes of serial data (serialdelaytimerwait). It is `256*a+b` ticks, where a is the first byte and b is the second byte.

`136` (+ 6 more bytes!) talks over i2c to the IO expanders and DAC on the boards. The first bytes is how many bytes of info to send (not counting address). The second byte is the i2c address to send to. The 3rd-5th bytes are the data to send. And the 6th byte is which board ID to talk to (or 200 to talk to all boards). See `setupi2c` and `setdac` in [the python library](https://github.com/drandyhaas/Haasoscope/blob/master/software/libs/HaasoscopeLibQt.py) for examples. Since firmware 27 a request that comes while the i2c bus is busy (e.g. with the board's LED blinking) waits for it, instead of being dropped; still leave a few ms between requests, since only one can wait.

`137` toggles whether data is sent back over the serial interface or the USB2 hat.

`138` (+ 2 more bytes) is how many ADC samples (`256*a+b`) to shift the reference wave by in order to be 90deg out of phase, for lockin calculations in the FPGA. When it is not 0, the board sends 16 bytes of lockin results before each event: four 32-bit numbers, low byte first: the sums of channel 2 times channel 3, and of channel 2 times the shifted channel 3 (both signed, after subtracting the means), then the means of channels 2 and 3. They are over all the samples in the board's memory (8192), less the shift at each end (firmware 27+; before, the means were wrong and only the first half was used). `147` sets it back to 0 (firmware 27+).

`139` toggles auto-rearming of the trigger. Without it, you need to send `100` to record a new event each time.

`140` (+ 1 more byte) sets the "runt" trigger threshold for the fast ADC channels.

`141` (+ 1 more byte) toggles the oversampling for a given channel, e.g. `141 4` would toggle oversampling for channel 4.

`142` tells the active board to send its unique 8-byte ID back over serial.

`143` toggles "high-res" mode for all channels.

`144` toggles whether the external trigger pin is active, for all boards.

-- Following commands require the [new firmware](../max10_adc_firmware/output_files)!

`145` (+ 1 more byte) is how many channels to send data for, from each board. For instance, `145 4` would send all 4 channels from all boards. Note that the logic analyzer data is the "5th channel" on each board, so `145 5` sends all 4 channels plus the logic analyzer data. The logic analyzer data is the same number of samples as and synchronous with the fast ADC data. It is 1 byte per sample, and each bit is 0/1 for each of the 8 logic analyzer pins being low/high.

`146` (+ 3 more bytes) requests a byte to be read from i2c (e.g. ioexpander inputs) from a given i2c address, chip address, and board. The byte sent back is the one the previous `146` read (the read takes a while), so send it twice, a few ms apart, for a fresh value.

`147` requests the firmware version byte to be sent back over serial from the currently active board. It also puts most settings back to their defaults (trigger, samples, USB2, lockin, ...). With firmware 28+ that includes setting the gain and oversampling relays to their defaults (gain low, no oversampling); older firmware only reset its own copy of them, so the relays stayed as they were until the next `134` or `141`.

`51` (+ 1 more byte) tells the board with that ID to send its event data, like `10-19` (firmware 17+). An ID of `255` makes all boards send at once (used when every board has its own USB2 hat).

`153` (+ 1 more byte) is the same as `51`, but over serial the board then also sends a 16-bit checksum: the sum of all the event bytes it just sent (including any logic analyzer data, but not lockin data), low byte first (firmware 25+). The software uses it to spot an event that lost or garbled bytes on the way, and asks for it again with another `153`: without a new `100`, the board sends the same event again. Over USB2 no checksum is sent.

`154` asks the active board whether a clock is coming in from the board before it in the chain (firmware 27+). The byte sent back has bit 0 set if a clock is coming in, bit 1 if the board is running on that clock (rather than its own oscillator), and bit 2 if the `155` self-test is on.

`155` toggles a self-test of that clock watch on all boards (firmware 27+): it then watches a 25 MHz signal made inside the board instead, so `154` should say a clock is coming in. Board IDs don't change the clock source while it is on. `147` turns it off.

