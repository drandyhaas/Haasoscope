#!/bin/sh
# Simulates the arm (100) in a chain of three boards (firmware 39: serialprocessor.v) with Icarus Verilog (tb_arm.v):
# the boards must arm within a few clocks of each other. Prints "errors: 0" when all is well.
# usage: sh run.sh   (iverilog and vvp on the PATH, or in IVERILOG, e.g. IVERILOG=/c/iverilog/bin)
cd "$(dirname "$0")"
F=../..
B=${IVERILOG:+$IVERILOG/}
${B}iverilog -g2012 -o tb.vvp -s tb tb_arm.v ../flashupdate/flash_models.v $F/serialprocessor.v $F/serialprocessor_slave.v $F/async.v $F/flashupdate.v $F/screenwriter.v $F/oledball.v 2>&1 | grep -iv "warning\|declared here\|implicit" | head -20
${B}vvp -n tb.vvp | grep -v "^VCD"
rm -f tb.vvp
