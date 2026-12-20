# Run by Quartus after each compile (POST_FLOW_SCRIPT_FILE in serial1.qsf). In dual compressed images mode the
# assembler makes only the .sof: serial1.cof makes output_files/serial1.pof, with the same image as image 0 (the
# factory image, CFM0) and image 1 (CFM1 and CFM2), for programming over JTAG, and output_files/serial1_cfm1_auto.rpd,
# image 1's data on its own, for updates over serial (the software's "Update firmware"). (Also serial1_auto.rpd,
# serial1_cfm0_auto.rpd and serial1_ufm_auto.rpd, which aren't used.)
post_message "makepof.tcl: making output_files/serial1.pof (both images) and output_files/serial1_cfm1_auto.rpd"
qexec "quartus_cpf -c serial1.cof"
# Then output_files/serial1.svf: the .pof as an SVF file (program, then verify), for programming over JTAG without
# Quartus (openocd_program.sh). Its header asks for 25 MHz, as the SVF tried with OpenOCD before did.
post_message "makepof.tcl: making output_files/serial1.svf (the .pof, for OpenOCD)"
qexec "quartus_cpf -c -q 25MHz -g 3.3 -n p output_files/serial1.pof output_files/serial1.svf"
