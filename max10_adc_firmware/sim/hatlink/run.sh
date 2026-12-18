#!/bin/sh
# Simulates the USB2 hat as a command link (firmware 35: serialprocessor.v) with Icarus Verilog: commands sent to a
# model of the hat's FT232H in its asynchronous and synchronous 245 FIFO modes, replies checked (tb_hat.v), with the
# flash IPs' models (../flashupdate/flash_models.v) for the firmware update commands. Prints "errors: 0" when all is well.
# usage: sh run.sh   (iverilog and vvp on the PATH, or in IVERILOG, e.g. IVERILOG=/c/iverilog/bin)
cd "$(dirname "$0")"
F=../..
B=${IVERILOG:+$IVERILOG/}
${B}iverilog -g2012 -o tb.vvp -s tb tb_hat.v ../flashupdate/flash_models.v $F/serialprocessor.v $F/serialprocessor_slave.v $F/async.v $F/flashupdate.v $F/screenwriter.v $F/oledball.v 2>&1 | grep -iv "warning\|declared here\|implicit" | head -20
${B}vvp -n tb.vvp | grep -v "^VCD"
rm -f tb.vvp
