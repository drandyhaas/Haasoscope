#!/bin/sh
# Simulates oscillo.v's writes to the sample RAM in acquisitions that fill it (firmware 38) with Icarus Verilog
# (tb_fullram.v): around the whole RAM, every sample one ramp step on from the one before. Prints "errors: 0" when all
# is well. OSCILLO=path checks another copy of oscillo.v.
# usage: sh run.sh   (iverilog and vvp on the PATH, or in IVERILOG, e.g. IVERILOG=/c/iverilog/bin)
cd "$(dirname "$0")"
F=../..
B=${IVERILOG:+$IVERILOG/}
${B}iverilog -g2012 -o tb.vvp -s tb tb_fullram.v ${OSCILLO:-$F/oscillo.v} 2>&1 | grep -iv "warning\|declared here\|implicit" | head -20
${B}vvp -n tb.vvp | grep -v "^VCD"
rm -f tb.vvp
