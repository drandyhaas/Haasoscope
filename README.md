# Haasoscope

Docs, design, firmware, and software for the Haasoscope!
Read the guide here: https://goo.gl/1Ry1k4 

Original funding campaign: https://www.crowdsupply.com/andy-haas/haasoscope (see the "updates" tab for lots of info)
Now also for sale on eBay - just search for "Haasoscope": https://www.ebay.com/sch/i.html?_nkw=haasoscope

A changelog for the python code is here: https://docs.google.com/document/d/18tjrI03KipmFqbNIHOzAKYy1VVE9wWbefSHazbPP8Gc/edit?usp=sharing and it also has pointers to changelogs for the firmware, board, and android app.

3D printable cases are available (see the guide for info)

## Programming a new board

**This is for v9 boards only. Don't write this firmware to a v8 board** (firmware 5, or anything below 15:
`python software/board_info.py -p PORT` shows it). Its FPGA pins are wired differently, clock and trigger among them. v8
boards can't be updated over USB, and the software works with the firmware they have.

A new board (or one with firmware older than 34) needs its FPGA's flash written once over JTAG, with a USB-Blaster on
the board's JTAG header. After that, update it over USB with the software's File > Update firmware (or
`software/update_firmware.py`; see [software/commands.md](software/commands.md)).

Write `max10_adc_firmware/output_files/serial1.pof`:
- Quartus Prime Programmer (the free Lite edition): Hardware Setup: the USB-Blaster; Mode: JTAG; Add File: the
  `.pof`; tick Program/Configure on its top line (that ticks all its parts); Start. It takes about 30 s. Or open
  `max10_adc_firmware/Chain2.cdf`, which has the `.pof` in it.
- From the command line, in `max10_adc_firmware`: `quartus_pgm -c "USB-Blaster [USB-1]" -m jtag -o "pv;output_files/serial1.pof"`
  (with the cable's name as `jtagconfig` prints it).
- Without Quartus: `max10_adc_firmware/openocd_program.sh` (OpenOCD, with `output_files/serial1.svf`, the same
  thing as an SVF file).

Not `serial1.sof` (or `Chain1.cdf`): it loads the FPGA's RAM only, so it's gone at power-off, and the flash keeps
what it had.

The `.pof` holds the firmware twice: image 0, the factory image, which only JTAG writes, and image 1, which updates
replace. Each firmware build makes the `.pof` and the `.svf` again (`max10_adc_firmware/makepof.tcl`).

To check the board afterwards: `python software/board_info.py -p PORT` prints its firmware version, and
`python software/update_firmware.py PORT --status` should say "running image 0, the update marker wasn't set" (a
`.pof` clears the marker, so power-ups load image 0 until the next update).
