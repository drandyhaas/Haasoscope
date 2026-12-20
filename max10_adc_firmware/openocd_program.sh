# Writes the board's flash over JTAG with OpenOCD and a USB-Blaster: output_files/serial1.svf, which each firmware
# build makes from output_files/serial1.pof (see makepof.tcl), so both images, as the Quartus Programmer would.
cd "$(dirname "$0")" || exit 1
openocd -f ./haasoscope.cfg -c "svf output_files/serial1.svf ; exit"

# Or with openFPGALoader and the .pof. This worked on my mac (before the dual-image firmware 34; not tried since):
# sudo openFPGALoader -c usb-blaster -f output_files/serial1.pof
