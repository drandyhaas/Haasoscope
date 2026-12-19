## Generated SDC file "serial1.sdc"

## Copyright (C) 2018  Intel Corporation. All rights reserved.
## Your use of Intel Corporation's design tools, logic functions 
## and other software and tools, and its AMPP partner logic 
## functions, and any output files from any of the foregoing 
## (including device programming or simulation files), and any 
## associated documentation or information are expressly subject 
## to the terms and conditions of the Intel Program License 
## Subscription Agreement, the Intel Quartus Prime License Agreement,
## the Intel FPGA IP License Agreement, or other applicable license
## agreement, including, without limitation, that your use is for
## the sole purpose of programming logic devices manufactured by
## Intel and sold by Intel or its authorized distributors.  Please
## refer to the applicable agreement for further details.


## VENDOR  "Altera"
## PROGRAM "Quartus Prime"
## VERSION "Version 18.0.0 Build 614 04/24/2018 SJ Lite Edition"

## DATE    "Sat May 22 11:51:39 2021"

##
## DEVICE  "10M08SAE144C8G"
##


#**************************************************************
# Time Information
#**************************************************************

set_time_format -unit ns -decimal_places 3


#**************************************************************
# Create Clock
#**************************************************************

create_clock -name {clock_ext_osc} -period 20.000 -waveform { 0.000 10.000 } [get_ports {clock_ext_osc}]
create_clock -name {scanclk} -period 100.000 -waveform { 0.000 50.000 } [get_registers {processor:inst|scanclk}]
create_clock -name {usb_clk60} -period 16.666 -waveform { 0.000 8.333 } [get_ports {usb_clk60}]
# The hat's CLKOUT at the FT232H's pin, which its datasheet times its signals from (a virtual clock). usb_clk60 is the
# same clock at the board's pin 134, later by the traces (see Set Clock Latency).
create_clock -name {hat_clk60} -period 16.666 -waveform { 0.000 8.333 }


#**************************************************************
# Create Generated Clock
#**************************************************************

create_generated_clock -name {clk_slowadc10} -source [get_pins {inst15|altpll_component|auto_generated|pll1|inclk[0]}] -duty_cycle 50/1 -multiply_by 1 -divide_by 5 -master_clock {clock_ext_osc} [get_pins {inst15|altpll_component|auto_generated|pll1|clk[0]}] 
create_generated_clock -name {clk_mainadc} -source [get_pins {inst15|altpll_component|auto_generated|pll1|inclk[0]}] -duty_cycle 50/1 -multiply_by 5 -divide_by 2 -master_clock {clock_ext_osc} [get_pins {inst15|altpll_component|auto_generated|pll1|clk[1]}] 
create_generated_clock -name {clk_50} -source [get_pins {inst15|altpll_component|auto_generated|pll1|inclk[0]}] -duty_cycle 50/1 -multiply_by 1 -divide_by 1 -master_clock {clock_ext_osc} [get_pins {inst15|altpll_component|auto_generated|pll1|clk[3]}] 
create_generated_clock -name {clk_mainadc2} -source [get_pins {inst15|altpll_component|auto_generated|pll1|inclk[0]}] -duty_cycle 50/1 -multiply_by 5 -divide_by 2 -phase 180/1 -master_clock {clock_ext_osc} [get_pins {inst15|altpll_component|auto_generated|pll1|clk[4]}] 

#**************************************************************
# Set Clock Latency
#**************************************************************

# The hat's CLKOUT takes 0.3-0.45 ns to reach pin 134 from the FT232H: 0.25 ns over the board's 37.7 mm trace (3 vias)
# and about 0.1-0.2 ns over the hat's trace and the header (an estimate: the hat's layout isn't in this repository).
# The FPGA then takes about 4 ns more to bring it to the registers (pin 134 isn't a clock pin), which the analysis
# adds itself. (TimeQuest adds this latency to the I/O delays given against usb_clk60, but not to hat_clk60's.)
set_clock_latency -source -early 0.3 [get_clocks {usb_clk60}]
set_clock_latency -source -late 0.45 [get_clocks {usb_clk60}]


#**************************************************************
# Set Clock Uncertainty
#**************************************************************

derive_clock_uncertainty

# For the fitter only: 0.15 ns more hold margin inside usb_clk60 than timing analysis asks for. usb_clk60 reaches its
# registers through general routing (its pin, 134, can't drive a global clock), so their clock edges are up to ~0.6 ns
# apart, and the fitter's estimate of the hold delay it adds is a little optimistic: one build met hold by 0.063 ns in
# the fitter and missed it by 0.040 ns in timing analysis.
if {$::quartus(nameofexecutable) == "quartus_fit"} {
	set_clock_uncertainty -add -hold -enable_same_physical_edge -from [get_clocks {usb_clk60}] -to [get_clocks {usb_clk60}] 0.15
	# (and a value for setup: one set for a pair of clocks replaces derive_clock_uncertainty's for that pair)
	set_clock_uncertainty -setup -from [get_clocks {usb_clk60}] -to [get_clocks {usb_clk60}] 0.1
}

#**************************************************************
# Set Input Delay
#**************************************************************

# The serial inputs are asynchronous (the async_receivers synchronize them), and clock_in is a clock (the previous
# board's 50 MHz, this board's PLL reference when it is a clock slave; only its clock-in watch samples it, through a
# synchronizer, see the false paths at the end).
set_false_path -from [get_ports 232_in*]
set_input_delay -clock { clk_50 } 1 [get_ports i2c_*]

# The USB2 hat (FT232H) in fast mode, its synchronous 245 FIFO, timed against its 60 MHz CLKOUT at the FT232H
# (hat_clk60) with the datasheet's numbers (docs/USB2 FT232H.pdf, table 4.1): TXE# and RXF# change 0-9 ns after CLKOUT
# (t4, t11), and the write data and WR# must be set up 7.5 ns before it (t12, t14), with no hold (t13, t15). SIWU# is
# taken the same way. Every FT232H signal has a trace on the board and on the hat, with about the same load as CLKOUT's:
# - The hat's outputs to the board: 9.4 ns, 0.4 ns more for their traces. Their loads slow them about as much as
#   CLKOUT, so that cancels.
# - The board's outputs to the hat: 8.6 ns before CLKOUT, 0.5 ns more for their traces (the longest, OE#: 51.5 mm on
#   the board) and about 0.6 ns because CLKOUT's load (the traces, the header and the FPGA's pin, about 13 pF) delays it
#   at the FT232H's pin after the chip's own clock, at which it samples (the FPGA's outputs take about 0.6 ns longer
#   into 10 pF): an estimate, as the datasheet gives no load. Their own loads are in serial1.qsf (10 pF).
# They were 1 ns placeholders, so the fitter didn't work for them, and then the datasheet's numbers with no load and no
# board delays (the outputs missed setup by up to 0.28 ns at the slow 85 C corner). As it is modelled now (v39), RD#
# misses setup by 1.95 ns at the slow 85 C corner and 1.15 ns at slow 0 C, the data pins by up to 2.07 and 1.29 ns,
# WR# and SIWU# by up to 0.67 ns at 85 C (they pass at 0 C), and OE# passes (see its multicycle): issue 87. The board's
# registers are placed next to their pins (serial1.qsf), but their clock comes from pin 134, which can't drive a
# global clock, through about 3 ns of routing across the chip, and the pins are shared with the OLED (a mux).
# Registering them in the I/O cells would help, but slow mode uses the same pins from clk_50, and the hat's clock only
# runs in fast mode. The hat link has run without errors on the bench (tests/hat_stress.py), as real chips are
# faster than the slow corner's model. In slow mode (the asynchronous 245 FIFO, which has no CLKOUT) the
# same pins come from clk_50, paced by the state machine (WR# is low for many clocks): the 1 ns clk_50 delays below
# are placeholders that only keep those paths timed. TXE# goes to clk_50 through a synchronizer.
set_input_delay -clock { hat_clk60 } -max 9.4 {usb_txe_busy usb_rxf}
set_input_delay -clock { hat_clk60 } -min 0 {usb_txe_busy usb_rxf}
# Since v35 the hat also sends command bytes, on the same data pins (pin_*). In fast mode the board takes one at the
# second clock edge after the one at which it sets OE# low, and the hat drives it from 9 ns after OE# low (t6) until
# after the edge at which it sees RD# low, the one after that (t5): so a setup multicycle of 2 from the OE# edge, with
# the delay from it (OE#'s own output delay, up to 9.4 ns at the slow 85 C corner with its load, the hat's 9 ns and
# the traces), and
# the hold check at that edge. In slow mode (clk_50) the byte is taken after RD# has been low for 3 clocks: not timed
# (usb_clk60 and clk_50 are asynchronous groups).
set_input_delay -clock { usb_clk60 } -max 19 [get_ports pin_*]
set_input_delay -clock { usb_clk60 } -min 0 [get_ports pin_*]
set_multicycle_path -setup -end 2 -from [get_ports pin_*] -to [get_registers {processor:inst|rx60byte[*]}]
set_multicycle_path -hold -end 1 -from [get_ports pin_*] -to [get_registers {processor:inst|rx60byte[*]}]

# The trigger inputs from the neighbouring boards (trig_in*) and the external trigger come from other boards' clocks
# (the same frequency, but at a phase set by each board's clock phase calibration, not by placement here): not timed
# (the 1 ns input delays were made up, like the ADC data's). Each goes into one register first, so registers can't
# disagree. (spareleft, the trigger board's calibration signal, is unused since v33, and spareright is held low.)
set_false_path -from [get_ports {ext_trig_in trig_in*}]

# The ADC data (din1-4) go straight into the I/O cells' input registers (FAST_INPUT_REGISTER in serial1.qsf), clocked
# by the PLL outputs that also clock the ADCs (clk_flash_out, clk_flash_out_2), so when they are sampled is set by the
# silicon and the board, not by placement. Static timing can't sign this interface off: over the timing models'
# corners the round trip (the clock out to the ADC, its 2.1-5.8 ns output delay, the data back in) moves by more than
# the 8 ns sample period leaves room for. Not timed (the 1 ns input delays these had were made up, and the fitter
# added input delay chains to meet hold against them); the margin is measured on a board instead, by sweeping the
# ADC's own output delay: see software/tests/adc_timing_check.py.
set_false_path -from [get_ports {din1* din2* din3* din4*}]
# The logic analyzer inputs are asynchronous: sampled as they come (the max -4 / min 4 delays were an inverted window)
set_false_path -from [get_ports digital_in*]


#**************************************************************
# Set Output Delay
#**************************************************************

set_output_delay -clock { clk_50 } 1 [get_ports debug*]
set_output_delay -clock { clk_50 } 1 [get_ports 232_out*]
set_output_delay -clock { clk_50 } 1 [get_ports div_out]
set_output_delay -clock { clk_50 } 1 [get_ports format_out]
set_output_delay -clock { clk_50 } 1 [get_ports outsel_out]
set_output_delay -clock { clk_50 } 1 [get_ports i2c_*]
# outclk_pin passes this board's PLL reference (its oscillator, or clock_in) on to the next board, through a mux in
# the logic: not a clock or data of this board's PLL, so it was never timed, and its delay could move with each build,
# shifting the next board's clock phase (and its calibration). Kept short, as v31 had it (6.42 ns at the slow corner,
# most of it the pins' own delays), so the fitter takes a direct route each time. (A minimum delay as well made the
# fitter pad the route, which then missed the maximum.)
set_max_delay -from [get_ports {clock_ext_osc clock_in}] -to [get_ports outclk_pin] 6.6

set_output_delay -clock { clk_50 } 1 [get_ports pin_*]
set_output_delay -clock { hat_clk60 } -max 8.6 [get_ports pin_*] -add_delay
set_output_delay -clock { hat_clk60 } -min 0 [get_ports pin_*] -add_delay

set_output_delay -clock { clk_mainadc } -1 [get_ports trigout*]
set_output_delay -clock { clk_mainadc } -2 [get_ports trig_out*]

set_output_delay -clock { clk_50 } -min 1 {usb_wr usb_siwu usb_pwrsv usb_oe usb_rd}
set_output_delay -clock { clk_50 } -max 1 {usb_wr usb_siwu usb_pwrsv usb_oe usb_rd}
set_output_delay -clock { hat_clk60 } -min 0 {usb_wr usb_siwu usb_oe usb_rd} -add_delay
set_output_delay -clock { hat_clk60 } -max 8.6 {usb_wr usb_siwu usb_oe usb_rd} -add_delay
# (usb_pwrsv is held high: nothing to time.) The data pins' output enable (drive60, in fast mode) changes a whole clock
# before the hat drives them (OE# low) and after it stops (OE# high): a setup multicycle of 2.
set_multicycle_path -setup -end 2 -from [get_registers {processor:inst|drive60}] -to [get_ports pin_*]
set_multicycle_path -hold -end 1 -from [get_registers {processor:inst|drive60}] -to [get_ports pin_*]
# OE# (oe60, fast mode only) goes low two clocks before RD# (USBFAST_RD1, RD3), and high two clocks before the board
# drives the data pins again (RD4, RD6). The hat may see either change a clock late without harm: it still sees OE#
# low before RD# low, it drives the data pins straight from OE# (t6, timed above from the OE# edge), and it has let
# go of them before the board drives them. So a setup multicycle of 2, which OE# meets by about 15 ns (it would miss
# a single clock by about 1 ns at the slow 85 C corner). Not RD#: the hat takes a byte at each edge where it sees RD#
# low, so RD# going high a clock late would lose a byte.
set_multicycle_path -setup -end 2 -from [get_registers {processor:inst|oe60}] -to [get_ports usb_oe]
set_multicycle_path -hold -end 1 -from [get_registers {processor:inst|oe60}] -to [get_ports usb_oe]
# clk_flash_out(_2) are the ADCs' clocks, from the PLL (through the global clock network) to their pins: clocks, not data
# (they had output delays, and setup and hold multicycles of 2, which also relaxed hold by a whole cycle)
set_false_path -to [get_ports {clk_flash_out clk_flash_out_2}]


#**************************************************************
# Set Clock Groups
#**************************************************************

set_clock_groups -asynchronous -group {clock_ext_osc clk_slowadc10 clk_mainadc clk_50 clk_mainadc2} -group {usb_clk60 hat_clk60}

#**************************************************************
# Set False Path
#**************************************************************

set_false_path -to [get_keepers {*altera_std_synchronizer:*|din_s1}]
set_false_path -from [get_keepers {**}] -to [get_keepers {*phasedone_state*}]
set_false_path -from [get_keepers {**}] -to [get_keepers {*internal_phasestep*}]
set_false_path -from [get_keepers {*fiftyfivenm_adcblock_primitive_wrapper:adcblock_instance|wire_from_adc_dout[0]}] -to [get_registers {*altera_modular_adc_control_fsm:u_control_fsm|dout_flp[0]}]
set_false_path -from [get_keepers {*fiftyfivenm_adcblock_primitive_wrapper:adcblock_instance|wire_from_adc_dout[1]}] -to [get_registers {*altera_modular_adc_control_fsm:u_control_fsm|dout_flp[1]}]
set_false_path -from [get_keepers {*fiftyfivenm_adcblock_primitive_wrapper:adcblock_instance|wire_from_adc_dout[2]}] -to [get_registers {*altera_modular_adc_control_fsm:u_control_fsm|dout_flp[2]}]
set_false_path -from [get_keepers {*fiftyfivenm_adcblock_primitive_wrapper:adcblock_instance|wire_from_adc_dout[3]}] -to [get_registers {*altera_modular_adc_control_fsm:u_control_fsm|dout_flp[3]}]
set_false_path -from [get_keepers {*fiftyfivenm_adcblock_primitive_wrapper:adcblock_instance|wire_from_adc_dout[4]}] -to [get_registers {*altera_modular_adc_control_fsm:u_control_fsm|dout_flp[4]}]
set_false_path -from [get_keepers {*fiftyfivenm_adcblock_primitive_wrapper:adcblock_instance|wire_from_adc_dout[5]}] -to [get_registers {*altera_modular_adc_control_fsm:u_control_fsm|dout_flp[5]}]
set_false_path -from [get_keepers {*fiftyfivenm_adcblock_primitive_wrapper:adcblock_instance|wire_from_adc_dout[6]}] -to [get_registers {*altera_modular_adc_control_fsm:u_control_fsm|dout_flp[6]}]
set_false_path -from [get_keepers {*fiftyfivenm_adcblock_primitive_wrapper:adcblock_instance|wire_from_adc_dout[7]}] -to [get_registers {*altera_modular_adc_control_fsm:u_control_fsm|dout_flp[7]}]
set_false_path -from [get_keepers {*fiftyfivenm_adcblock_primitive_wrapper:adcblock_instance|wire_from_adc_dout[8]}] -to [get_registers {*altera_modular_adc_control_fsm:u_control_fsm|dout_flp[8]}]
set_false_path -from [get_keepers {*fiftyfivenm_adcblock_primitive_wrapper:adcblock_instance|wire_from_adc_dout[9]}] -to [get_registers {*altera_modular_adc_control_fsm:u_control_fsm|dout_flp[9]}]
set_false_path -from [get_keepers {*fiftyfivenm_adcblock_primitive_wrapper:adcblock_instance|wire_from_adc_dout[10]}] -to [get_registers {*altera_modular_adc_control_fsm:u_control_fsm|dout_flp[10]}]
set_false_path -from [get_keepers {*fiftyfivenm_adcblock_primitive_wrapper:adcblock_instance|wire_from_adc_dout[11]}] -to [get_registers {*altera_modular_adc_control_fsm:u_control_fsm|dout_flp[11]}]
set_false_path -from [get_registers {*altera_modular_adc_control_fsm:u_control_fsm|chsel[*]}] -to [get_pins -compatibility_mode {*|adc_inst|adcblock_instance|primitive_instance|chsel[*]}]
set_false_path -from [get_registers {*altera_modular_adc_control_fsm:u_control_fsm|soc}] -to [get_pins -compatibility_mode {*|adc_inst|adcblock_instance|primitive_instance|soc}]

#slow signals we don't care about being on time
# Settings the processor (clk_50) writes on command and the 125 MHz logic in oscillo only reads: they stay put while an
# event is taken, and a change may land a cycle of 125 MHz early or late. Not timed into clk_mainadc. (These were
# false paths from the registers to everywhere, which also left their paths inside clk_50 untimed. usb_clk60 is
# asynchronous to everything already, see set_clock_groups.)
set_false_path -from [get_registers {processor:inst|triggertot* processor:inst|rollingtrigger* processor:inst|highres* processor:inst|imthelast processor:inst|myid* processor:inst|noselftrig processor:inst|trigchannels* processor:inst|triggerpoint* processor:inst|trigthresh* processor:inst|nselftrigcoincidentreq* processor:inst|selftrigtempholdtime* processor:inst|use_ext_trig processor:inst|allowsamechancoin processor:inst|downsample[*] processor:inst|nsmp[*] processor:inst|triggertype* processor:inst|ext_trig_delay*}] -to [get_clocks {clk_mainadc}]
# oscillo's trigger address, written at the trigger, is read only after data_ready (two synchronizer stages later)
set_false_path -from [get_registers {oscillo:inst1|wraddress_triggerpoint2*}] -to [get_registers {oscillo:inst1|wraddress_triggerpoint[*]}]
# The OLED screen update: cosmetic, and its inputs hold for many cycles
set_false_path -to [get_registers processor:inst|screenwren*]

#ignore for now, don't understand it
#set_false_path -from [get_registers processor:inst|clockbitstowaitlockin*]
# (The lock-in's multiply-accumulate is pipelined over LOCKIN1-3 since v32, each step in one clock: no multicycle. The
# multicycle of 2 it had also covered the add's enable, which could then have added a product twice.)
# The loss-of-lock flag for 156 is set straight from the PLL's locked output (asynchronous), and synchronized after
set_false_path -to [get_registers {processor:inst|unlock_flag}]
#probably don't care about these
#set_false_path -to [get_registers processor:inst|sendincrementfast*]
#set_false_path -from [get_registers lp_ram_dp*] -to [get_registers processor:inst|chan*mean*]
#set_false_path -from [get_registers lp_ram_dp*] -to [get_registers processor:inst|txData*]
#set_false_path -from [get_registers processor:inst|rden] -to [get_registers lp_ram_dp*]
#set_false_path -from [get_registers *triggerpoint*] -to [get_registers *rdaddress*]
#set_false_path -from [get_registers *nsmp*] -to [get_registers *nsmp2*]
#set_false_path -from [get_registers processor:inst|rdaddress_slow*]
#set_false_path -from [get_registers processor:inst|rdaddress2_slow*]
#set_false_path -to [get_registers processor:inst|usb_dataio_slow*]


#**************************************************************
# Set Multicycle Path
#**************************************************************

set_multicycle_path -from [get_clocks {scanclk}] -to [get_clocks {clk_50}] -hold -end 2


#**************************************************************
# Set Maximum Delay
#**************************************************************



#**************************************************************
# Set Minimum Delay
#**************************************************************

# The event RAMs' read port runs on clk_rd, a mux in logic (clk, or usb_clk60 for fast USB2 reads, serialprocessor.v),
# which reaches the RAMs about 3 ns after clk reaches the registers that set their read enable and addresses: those
# paths' hold margin was under 0.2 ns, and in one build of v39 the read enable missed hold by 0.06 ns at slow 0 C (the
# fitter, which fixes hold on all paths, came up short). Each asks for 0.3 ns more than it needs here.
set_min_delay -from [get_registers {processor:inst|rden processor:inst|rdaddress_slow* processor:inst|rdadtwo_slow*}] -to [get_registers {lp_ram_dp*}] 0.3


#**************************************************************
# Set Input Transition
#**************************************************************



#**************************************************************
# Set Net Delay
#**************************************************************

set_net_delay -max 5.000 -from [get_pins -compatibility_mode {*|adc_inst|adcblock_instance|primitive_instance|eoc}]
set_net_delay -min 0.000 -from [get_pins -compatibility_mode {*|adc_inst|adcblock_instance|primitive_instance|eoc}]
set_net_delay -max 5.000 -from [get_pins -compatibility_mode {*|adc_inst|adcblock_instance|primitive_instance|clk_dft}]
set_net_delay -min 0.000 -from [get_pins -compatibility_mode {*|adc_inst|adcblock_instance|primitive_instance|clk_dft}]
set_net_delay -max 5.000 -from [get_pins -compatibility_mode {*|adc_inst|adcblock_instance|primitive_instance|dout[0]}]
set_net_delay -max 5.000 -from [get_pins -compatibility_mode {*|adc_inst|adcblock_instance|primitive_instance|dout[1]}]
set_net_delay -max 5.000 -from [get_pins -compatibility_mode {*|adc_inst|adcblock_instance|primitive_instance|dout[2]}]
set_net_delay -max 5.000 -from [get_pins -compatibility_mode {*|adc_inst|adcblock_instance|primitive_instance|dout[3]}]
set_net_delay -max 5.000 -from [get_pins -compatibility_mode {*|adc_inst|adcblock_instance|primitive_instance|dout[4]}]
set_net_delay -max 5.000 -from [get_pins -compatibility_mode {*|adc_inst|adcblock_instance|primitive_instance|dout[5]}]
set_net_delay -max 5.000 -from [get_pins -compatibility_mode {*|adc_inst|adcblock_instance|primitive_instance|dout[6]}]
set_net_delay -max 5.000 -from [get_pins -compatibility_mode {*|adc_inst|adcblock_instance|primitive_instance|dout[7]}]
set_net_delay -max 5.000 -from [get_pins -compatibility_mode {*|adc_inst|adcblock_instance|primitive_instance|dout[8]}]
set_net_delay -max 5.000 -from [get_pins -compatibility_mode {*|adc_inst|adcblock_instance|primitive_instance|dout[9]}]
set_net_delay -max 5.000 -from [get_pins -compatibility_mode {*|adc_inst|adcblock_instance|primitive_instance|dout[10]}]
set_net_delay -max 5.000 -from [get_pins -compatibility_mode {*|adc_inst|adcblock_instance|primitive_instance|dout[11]}]
set_net_delay -min 0.000 -from [get_pins -compatibility_mode {*|adc_inst|adcblock_instance|primitive_instance|dout[0]}]
set_net_delay -min 0.000 -from [get_pins -compatibility_mode {*|adc_inst|adcblock_instance|primitive_instance|dout[1]}]
set_net_delay -min 0.000 -from [get_pins -compatibility_mode {*|adc_inst|adcblock_instance|primitive_instance|dout[2]}]
set_net_delay -min 0.000 -from [get_pins -compatibility_mode {*|adc_inst|adcblock_instance|primitive_instance|dout[3]}]
set_net_delay -min 0.000 -from [get_pins -compatibility_mode {*|adc_inst|adcblock_instance|primitive_instance|dout[4]}]
set_net_delay -min 0.000 -from [get_pins -compatibility_mode {*|adc_inst|adcblock_instance|primitive_instance|dout[5]}]
set_net_delay -min 0.000 -from [get_pins -compatibility_mode {*|adc_inst|adcblock_instance|primitive_instance|dout[6]}]
set_net_delay -min 0.000 -from [get_pins -compatibility_mode {*|adc_inst|adcblock_instance|primitive_instance|dout[7]}]
set_net_delay -min 0.000 -from [get_pins -compatibility_mode {*|adc_inst|adcblock_instance|primitive_instance|dout[8]}]
set_net_delay -min 0.000 -from [get_pins -compatibility_mode {*|adc_inst|adcblock_instance|primitive_instance|dout[9]}]
set_net_delay -min 0.000 -from [get_pins -compatibility_mode {*|adc_inst|adcblock_instance|primitive_instance|dout[10]}]
set_net_delay -min 0.000 -from [get_pins -compatibility_mode {*|adc_inst|adcblock_instance|primitive_instance|dout[11]}]
set_net_delay -max 5.000 -from [get_pins -compatibility_mode {*|u_control_fsm|chsel[*]|q}]
set_net_delay -min 0.000 -from [get_pins -compatibility_mode {*|u_control_fsm|chsel[*]|q}]
set_net_delay -max 5.000 -from [get_pins -compatibility_mode {*|u_control_fsm|soc|q}]
set_net_delay -min 0.000 -from [get_pins -compatibility_mode {*|u_control_fsm|soc|q}]

# Clock-in watch (serialprocessor.v): clock_in, the internal test signal, and the flags between the clk_50 and
# clk_mainadc domains all go into two-flop synchronizers.
set_false_path -to [get_registers {processor:inst|clkin_s[0]}]
set_false_path -to [get_registers {processor:inst|clkwatch_test_s[0]}]
set_false_path -to [get_registers {processor:inst|clkin_ok_s[0]}]
# synchronizers: the trigger rate counter's reset (into clk_mainadc), and the PLL's locked (asynchronous)
set_false_path -to [get_registers {oscillo:inst1|trigratecountreset_s[0]}]
set_false_path -to [get_registers {processor:inst|pll_locked_s[0]}]
