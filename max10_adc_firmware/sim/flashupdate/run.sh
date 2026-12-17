#!/bin/sh
# Simulates the firmware's update commands (160-164: serialprocessor.v and flashupdate.v) with Icarus Verilog, with
# models of the two flash IPs (flash_models.v), driven over serial as the software does (tb_flash.v). Three runs: the
# commands, and the choice of image at power-up with the update marker set (image 0 loaded normally: boots image 1;
# image 0 after image 1 failed: stays). Each prints "errors: 0" when all is well.
# usage: sh run.sh   (iverilog and vvp on the PATH, or in IVERILOG, e.g. IVERILOG=/c/iverilog/bin)
cd "$(dirname "$0")"
F=../..
B=${IVERILOG:+$IVERILOG/}
python gen_pyframes.py || exit 1
for t in "" "-DBOOTTEST=4'b0010" "-DBOOTTEST=4'b0101"; do
  ${B}iverilog -g2012 -o tb.vvp $t -s tb tb_flash.v flash_models.v $F/serialprocessor.v $F/flashupdate.v $F/screenwriter.v $F/oledball.v 2>&1 | grep -iv "warning\|declared here\|implicit" | head -20
  ${B}vvp -n tb.vvp | grep -v "^VCD"
done
rm -f tb.vvp
