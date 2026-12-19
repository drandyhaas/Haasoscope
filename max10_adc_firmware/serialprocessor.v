// from http://www.sparxeng.com/blog/software/communicating-with-your-cyclone-ii-fpga-over-serial-port-part-3-number-crunching

module processor(clk, rxReady, rxData, txBusy, txStart, txData, readdata, get_ext_data, ext_data_ready, wraddress_triggerpoint, rden, rdaddress, ram_output1, ram_output2, ram_output3, ram_output4,
newcomdata,comdata,debug3,debug4,spare,serial_passthrough,master_clock, imthelast,imthefirst,rollingtrigger,trigDebug, 
adcdata,adcready,getadcdata,getadcadr,adcvalid,adcreset,adcramdata,writesamp,writeadc,adctestout,
triggerpoint,downsample, screendata,screenwren,screenaddr,screenreset,trigthresh,trigchannels,triggertype,triggertot,
SPIsend,SPIsenddata,delaycounter,carrycounter,usb_siwu,SPIstate,offset,gainsw,do_usb,
i2c_ena,i2c_addr,i2c_rw,i2c_datawr,i2c_datard,i2c_busy,i2c_ackerror,   usb_clk60,usb_dataio,usb_txe_busy,usb_wr,
rdadtwo,trigthreshtwo, debug1,debug2,chip_id, highres,  use_ext_trig,  digital_buffer1, nsmp, outputclk,
phasecounterselect,phaseupdown,phasestep,scanclk,
ext_trig_delay, noselftrig, usb_oe, usb_rd, usb_rxf, usb_pwrsv, clk_rd,
nselftrigcoincidentreq, selftrigtempholdtime, allowsamechancoin,
trigratecounter,trigratecountreset,
clock_in, clk_adc, pll_locked, displayin);
   input clk;
   input pll_locked; // the PLL that makes clk (and every other clock) is locked
   input clock_in; // the clock from the neighbouring board, this board's PLL reference when it is a clock slave
   input clk_adc; // 125 MHz, to watch clock_in with
	input[7:0] rxData;
   input rxReady;
   input txBusy;
   output wire txStart; // (to the serial transmitter: a reply to a command that came from the USB2 hat goes to the hat instead)
   reg txStartR=0; // set for one clock to send txData, to wherever the command came from (fromhat)
   output reg[7:0] txData;
   output reg[7:0] readdata;//first byte we got
   output wire spare,debug3,debug4;
	reg led1,led2,led3,led4;
	reg io1,io2,io3,io4;
  	output wire get_ext_data; // (the arm: get_ext_data_r, or arm_pulse for a board that isn't the last, v39)
	input ext_data_ready;
	parameter ram_width=12;//9 is 512 samples
	input wire[ram_width-1:0] wraddress_triggerpoint;
	output wire [ram_width-1:0] rdaddress;
	output wire [ram_width-1:0] rdadtwo;
	reg [ram_width-1:0] rdaddress_slow;
	reg [ram_width-1:0] rdadtwo_slow;
	reg [ram_width-1:0] rdaddress_fast;
	//reg [ram_width-1:0] rdadtwo_fast;//only for lockin stuff
	output reg [ram_width-1:0] triggerpoint;
	output reg rden=0;
	input wire [7:0] ram_output1;
	input wire [7:0] ram_output2;
	input wire [7:0] ram_output3;
	input wire [7:0] ram_output4;
	input wire [7:0] digital_buffer1;
	output reg serial_passthrough;
	output reg [1:0] master_clock;
	output reg[7:0] comdata;
	output reg newcomdata;
	output reg imthelast; // to remember if we're the last one in the chain
	output wire imthefirst; // to remember if we're the last one in the chain
	output reg rollingtrigger;
	input trigDebug;
	input [11:0] adcdata;
	input adcready;
	input adcvalid;
	output reg getadcdata;
	output reg [4:0] getadcadr;
	output reg adcreset;
	output reg [10:0] writesamp;
	output reg writeadc;
	output reg [11:0] adctestout;
	output reg [7:0] downsample;
	output wire [7:0] screendata; // (from screenwriter)
	output reg screenwren=0; // the screen memory's write enable, and the OLED shows it (not its start screen) once set
	output wire [9:0] screenaddr;
	output reg screenreset=0;
	output reg [7:0] trigthresh = 8'h80, trigthreshtwo=8'hff; // the normal and high trigger thresholds
	output reg [3:0] trigchannels = 4'b1111;
	output reg [3:0] triggertype = 4'b0001;//rising edge on, falling edge off, other off
   output reg [ram_width:0] triggertot;
	output reg [15:0] SPIsenddata;//the bits to send
	output reg SPIsend;//start sending
	input [7:0] delaycounter;
	input [7:0] carrycounter;
	input [3:0] SPIstate;
	output wire[3:0] offset;
	output reg[3:0] gainsw;
	reg[3:0] oversamp;
	output wire debug1,debug2;
	input [63:0] chip_id;
	output reg highres=0;
	output reg use_ext_trig=0;
	output reg outputclk=1;
	output reg[4:0] ext_trig_delay=0;
	output reg noselftrig=0;
	output reg[1:0] nselftrigcoincidentreq=0; // how many additional coincident channels to require for self trigger
	output reg[7:0] selftrigtempholdtime=10; // how long to fire a channel for, to use for coincidence (and now the trigger rate counter too)
	output reg allowsamechancoin=0; // whether to allow same channel, firing in the past, to count as coincidence
	
	input [31:0] trigratecounter;
	output reg trigratecountreset=0;
	
	output reg i2c_ena;
	output reg [6:0] i2c_addr;
	output reg i2c_rw;
	output reg [7:0] i2c_datawr;
	input [7:0] i2c_datard;
	input i2c_busy;
	input i2c_ackerror;
	reg [7:0] i2cdata[8];//up to 8 bytes of data to send
	reg [3:0] i2c_datacounttosend,i2c_datacount;
	reg i2cgo=0;
	reg i2cdoread=0;
	// A host I2C request (136 writes, e.g. the offset DACs, and 146 reads) waiting for the I2C engine to be free; see the
	// start of the main always block. (The host paces its 136s 20 ms apart, so one waiting request is enough.)
	reg i2cpend=0;
	reg [6:0] i2cpaddr;
	reg [7:0] i2cpdata[3];
	reg [3:0] i2cpcount;
	reg i2cpread;
	// The gain/oversampling relays (port A of the first MCP23017) need writing out: set by 134, 141 and 147, which change
	// gainsw/oversamp. Written with the values current when the write starts, after any waiting host request.
	reg gainportdirty=0;
	// The ADCs off at startup (power-up or a reload of the FPGA): their shutdown lines are on the first port expander's
	// port B, which keeps its state through a reload, and the ADCs were left on (heating the board) by a host program
	// that quit without its cleanup. 3 I2C writes, counted down here; the library's init turns the ADCs on.
	reg [1:0] startupi2c=2'd3;
	// An SPI write to the ADCs (131) for the SPI engine in oscillo (on its own clock), so the command decoder can go
	// straight back to reading commands while it is sent: see the start of the main always block. A 131 takes longer
	// to arrive over serial than the SPI write takes, so one waiting write is enough.
	reg spipend=0;
	reg [15:0] spipdata=0;
	reg [1:0] spiphase=0; // 0 idle, 1 SPIsend raised until the engine starts, 2 engine sending
	reg [3:0] spistate_s1=0, spistate_s2=0; // SPIstate, synchronized
	reg spiidle_prev=0;
	reg [11:0] spitimer=0;

  localparam READ=0, SOLVING=1, WAITING=2, WRITE_EXT1=3, WRITE_EXT2=4, WAIT_ADC1=5, WAIT_ADC2=6, WRITE_BYTE1=7, WRITE_BYTE2=8, READMORE=9,
	WRITE1=10, WRITE2=11,SPIWAIT=12,I2CWAIT=13,I2CSEND1=14,I2CSEND2=15,
	WRITE_USBFAST_EXT1=16, WRITE_USBFAST_EXT2=17,
	LOCKIN1=18,LOCKIN2=19,LOCKIN3=20,LOCKINWRITE1=21,LOCKINWRITE2=22,
	SETTINGS1=23, SETTINGS2=29,
	WRITE_USB_EXT1=24, WRITE_USB_EXT2=25, WRITE_USB_EXT3=26, WRITE_USB_EXT4=27, WRITE_USB_EXT5=28,
	PLLCLOCK=30,
	FLASHRX=31, FLASHGO=32, FLASHWAIT=33, FLASHRD1=34, FLASHRD2=35, FLASHRD3=36, FLASHRD4=37, FLASHSUM1=38, FLASHSUM2=39,
	FLASHST1=40, FLASHST2=41;
  reg[5:0] state;
  reg[4:0] i2cstate;

  // Firmware updates (160-164, firmware 34+): the board's flash and the choice of image at start-up are in
  // flashupdate.v; these are the commands' state. They act on the active board (the others pass them on).
  localparam FL_READ=3'd1, FL_WRITE=3'd2, FL_ERASE=3'd3, FL_REBOOT=3'd4;
  reg flgo=0;              // (one clock) start the operation in flop and fladdr (and the word in flframe, to write)
  reg [2:0] flop=0;
  reg [16:0] fladdr=0;
  wire flbusy, flok, flmarker, flstarted;
  wire [31:0] flrdata;
  wire [3:0] flmsm;
  wire [7:0] flprev1, flprev2;
  wire [1:0] flinreg;
  wire [9:0] flcsr;
  reg [67:0] flframe=0;    // 162's 17 nibbles: the address (20 bits), the word (32), and their Fletcher sum (16)
  reg [4:0] flnib=0;
  reg [7:0] fls1=0, fls2=0; // (the Fletcher sum of the nibbles so far)
  reg [15:0] flwrok=0;     // words written (and the flash said so), since power-up
  reg [15:0] flwrbad=0;    // 162s refused: a nibble lost, a wrong sum, or an address that isn't writable
  reg [7:0] flwrfail=0;    // writes the flash said failed (stops at 255)
  reg [1:0] flerase=0;     // the last erase: 0 none, 1 worked, 2 failed
  reg [6:0] flnwords=0;    // 163: words still to send
  // (flashupdate holds the word read in flrdata, and finishes each operation, or gives up, within a second)
  flashupdate flashupdate1(.clk(clk), .run(!pll_lost), .go(flgo), .op(flop), .addr(fladdr), .wdata(flframe[47:16]),
    .busy(flbusy), .rdata(flrdata), .ok(flok), .msm_now(flmsm), .prev1(flprev1), .prev2(flprev2), .inreg(flinreg),
    .markerok(flmarker), .started(flstarted), .csrstat(flcsr));

  reg [7:0] myid;
  assign imthefirst = (myid==0);
  reg [7:0] extradata[10];//to store command extra data, like arguemnts (up to 10 bytes)
  reg [ram_width+2:0] SendCount=0;
  reg [2:0] blockstosend=4; // will be 4 for normal, but 5 (or more) for sending logic analyzer stuff etc.
  reg [15:0] nsamp = 6;
  reg [15:0] cmdarg;//the 16 bit argument of 121 and 122, kept whole until it's clamped
  input [11:0] adcramdata;
  reg writebyte;//whether we're sending the first or second byte (since it's 12 bits from the Max10 ADC)
  reg[7:0] bytesread, byteswanted;
  reg thecounterbit, thecounterbitlockin;
  reg [7:0] clockbitstowait=5; //wait 2^clockbitstowait (8?) ticks before sending each data byte
  reg [3:0] sendincrement = 0; //skip 2**sendincrement bytes each time
  output reg [ram_width-1:0] nsmp = 0; // samplestosend
  reg [7:0] chanforscreen=0;
  reg autorearm=0;
  integer thecounter=0;
  reg [26:0] timeoutcounter=0; // (counts to 100000000)
  reg [21:0] serialdelaytimer=0, serialdelaytimerwait=0; // (up to 50*1000, see 135)
  reg [9:0] serialdelayarg=0; // the argument of 135 (for 157)
  reg[4:0] serialdelaycounter=0;
  // A byte that came in while waiting for a trigger (WAITING): the wait ends (the event can be asked for again), and
  // READ takes the byte as the next command. (Before v32 every byte was dropped then, for up to 2 s.)
  reg rxpend=0;
  reg [7:0] rxpenddata=0;
  reg rxpendhat=0; // (it came from the USB2 hat)
  // The USB2 hat as a second command link (firmware 35): see the hat link, after the fast USB2 writer.
  reg hatbyte; reg rxReadyE; reg [7:0] rxDataE; // (set at the top of the main block, each clock: a byte from either)
  reg fromhat=0; // the command being handled came from the hat: its replies go back to the hat
  reg hat_take_tgl=0; // toggled when the main block takes hat_rxdata
  reg hat_take_seen=0; // (the hat link's copy of it)
  reg hat_rxvalid=0; // hat_rxdata holds a byte from the hat that hasn't been taken
  reg [7:0] hat_rxdata=0;
  reg hat_txreq_r=0; reg [7:0] hat_txdata_r=0; // txStartR && fromhat and txData, as registers (set at the end of the
  // main block, whose assignments to them are blocking)
  // Each byte passed on to the next board (newcomdata, which processor_slave takes on its rising edge) waits in an
  // 8-byte FIFO there, and goes at 1.5 Mbaud: 369 clocks a byte. Serial bytes come no faster, but the hat holds the
  // host's bytes until they are read: so a board that isn't the last takes one only while fewer than 5 are counted
  // here as not sent yet, each counted for 384 clocks, a little longer than it takes (so never fewer than are there).
  // Before v38 a burst of more than 8 bytes into the hat lost bytes on the way down the chain.
  localparam FWD_CLOCKS = 9'd384;
  reg fwd_ncd=0, fwd_prev=0; reg [3:0] fwd_n=0; reg [8:0] fwd_t=FWD_CLOCKS; reg fwd_done, fwd_in;
  wire fwd_room = imthelast || fwd_n < 4'd5;
  // (newcomdata as the next board's link takes it at the next rising edge, read half a clock after it is set: the
  // main block sets it with blocking assignments, so a simulation would otherwise see this clock's value or the last)
  always @(negedge clk) fwd_ncd <= newcomdata;
  always @(posedge clk) begin
    fwd_prev <= fwd_ncd;
    fwd_in = fwd_ncd && !fwd_prev; // (a byte passed on: processor_slave takes it at this edge)
    fwd_done = fwd_n != 4'd0 && fwd_t == 9'd1; // (the byte being sent is out)
    if (fwd_n == 4'd0 || fwd_done) fwd_t <= FWD_CLOCKS; else fwd_t <= fwd_t - 9'd1;
    if (fwd_in && !fwd_done) begin if (fwd_n != 4'd15) fwd_n <= fwd_n + 4'd1; end
    else if (fwd_done && !fwd_in) fwd_n <= fwd_n - 4'd1;
  end
  // The arm (100), v39. Each board passes the 100 on down the chain at 1.5 Mbaud, so it reaches each board a hop
  // (7.4 us) after the one before, and a board's trigger goes to its neighbours whether they are armed or not: a board
  // armed first could take a trigger that the others, not armed yet, missed, and they then took a later one. The
  // boards' events were of different moments whenever a trigger came within about 7 us a hop of the arm (a signal of
  // a MHz or so, nearly always). Now a board that isn't the last arms when the last one does: it follows its own copy
  // of the 100 through processor_slave and its transmitter (sh_*, a model of their timing, exact to the clock), and
  // counts from the clock that copy starts down the line, a hop's clocks for each board after the next. The last board
  // arms as it decodes the 100, as every board did before; the next board's receiver sees a start bit within one of its
  // ticks (4.2 clocks), so the boards arm within about 2 clocks of each other. A board that hasn't armed yet doesn't
  // send its last event (WAITING): a request right after the 100 (through a hat, at once) would get the old one.
  localparam TX_CLOCKS = 9'd367;  // the transmitter is busy 367 clocks a byte (11 ticks of BaudTickGen at 1.5 Mbaud)
  localparam ARM_FIRST = 10'd342; // clocks from the 100's pop to the next board's arm, when that one is the last
  localparam ARM_HOP = 10'd346;   // and from one board's pop to the next one's (sim/armsync)
  reg [7:0] lastid=0;             // the last board's ID (20-29, 52)
  wire [7:0] hops_after = (lastid > myid && myid < 8'd10) ? lastid - myid : 8'd0; // (boards after this one)
  reg arm_req=0, arm_req_n=0;     // the main block passes on a 100 to arm by (read half a clock later, as fwd_ncd)
  reg [2:0] sh_q=0; reg sh_send=0; reg [8:0] sh_t=0; // processor_slave's bytes waiting, its sending flag, and the
  // transmitter's busy clocks left
  reg arm_track=0; reg [2:0] arm_ahead=0; // following the 100 through the FIFO: the bytes ahead of it
  reg [9:0] arm_cnt=0; reg [3:0] arm_hops=0; reg arm_pulse=0; reg [2:0] arm_settle=0;
  reg [12:0] arm_age=0; // (how long the 100 has been followed: it goes in 7 bytes' time, 2.6k clocks, at most; past 8k,
  // arm anyway, so a board can't wait for it for ever)
  wire arm_wait = arm_track || arm_cnt!=0 || arm_pulse || arm_settle!=0; // (the arm hasn't reached the trigger logic)
  wire fwd_rise = fwd_ncd && !fwd_prev; // (a byte passed on: processor_slave takes it at this edge, if it has room)
  wire fwd_push = fwd_rise && sh_q!=3'd7;
  wire sh_pop = !sh_send && sh_t==9'd0 && sh_q!=3'd0; // (and hands one to the transmitter)
  always @(negedge clk) arm_req_n <= arm_req;
  always @(posedge clk) begin
    sh_send <= sh_pop;
    if (sh_send) sh_t <= TX_CLOCKS; else if (sh_t != 9'd0) sh_t <= sh_t - 9'd1;
    sh_q <= sh_q + {2'd0, fwd_push} - {2'd0, sh_pop};
    arm_pulse <= 0;
    if (arm_settle != 3'd0) arm_settle <= arm_settle - 3'd1;
    if (arm_track) arm_age <= arm_age + 13'd1; else arm_age <= 0;
    if (fwd_push && arm_req_n && !arm_wait) begin arm_track <= 1; arm_ahead <= sh_q - {2'd0, sh_pop}; end
    else if (fwd_rise && arm_req_n && !arm_wait) begin arm_pulse <= 1; arm_settle <= 3'd4; end // (no room for the 100:
    // the boards after this one won't get it, so arm now, as before v39, rather than send the last event again)
    else if (arm_track && arm_age == 13'h1fff) begin arm_track <= 0; arm_pulse <= 1; arm_settle <= 3'd4; end
    else if (arm_track && sh_pop) begin
      if (arm_ahead == 3'd0) begin // the 100 goes to the transmitter: it starts at the next edge
        arm_track <= 0; arm_cnt <= ARM_FIRST; arm_hops <= (hops_after > 8'd15) ? 4'd14 : hops_after[3:0] - 4'd1;
      end
      else arm_ahead <= arm_ahead - 3'd1;
    end
    if (arm_cnt == 10'd1) begin
      if (arm_hops != 4'd0) begin arm_cnt <= ARM_HOP; arm_hops <= arm_hops - 4'd1; end
      else begin arm_cnt <= 0; arm_pulse <= 1; arm_settle <= 3'd4; end
    end
    else if (arm_cnt != 10'd0) arm_cnt <= arm_cnt - 10'd1;
  end
  reg get_ext_data_r=0;
  assign get_ext_data = get_ext_data_r | arm_pulse;
  reg hat_txpend=0; reg [7:0] hat_txbyte=0; // a reply byte the hat link hasn't sent yet
  reg slowev=0; // the main block is sending an event over slow USB2 (WRITE_USB_EXT*): its writer has the hat's pins
  reg hs_active=0; // the hat link is reading a command byte or sending a reply byte in slow mode: it has the pins
  reg hatsync=0; // the hat's clock runs (a change of c60div[1] in the last 64 clocks): it is in its synchronous FIFO mode
  reg tx60req=0, tx60ack=0, rx60tgl=0, rx60ack=0; // the hat link's handshakes with the fast USB2 writer (usb_clk60)
  reg [1:0] tx60ack_s=0, rx60tgl_s=0; // (synchronized to clk)
  wire hat_txbusy = hat_txreq_r || hat_txpend || (tx60req!=tx60ack_s[1]);
  wire txBusyE = fromhat ? hat_txbusy : txBusy;
  assign txStart = txStartR && !fromhat;
  // Cycles since the last received byte. The host streams the bytes of a command
  // back-to-back, so a long gap part-way through a multi-byte command means a byte
  // was lost or corrupted (the UART drops framing-error bytes). Used to resync the
  // command FSM out of READMORE instead of swallowing the next command's bytes.
  reg [23:0] rxgapcounter=0; // (counts to READMORE_IDLE_TIMEOUT)
  localparam READMORE_IDLE_TIMEOUT = 12500000; // 0.25 s at 50 MHz - far longer than any
                                               // valid inter-byte gap, much shorter than a hang
  // Cycles spent waiting on the FT232H USB2 hat during an event write. With no hat attached
  // (or nothing reading it on the PC) TXE# never signals ready and the fast-USB 60 MHz clock
  // never runs, so without a limit the FSM would wait forever and ignore all serial commands
  // until reset. After USB_WAIT_TIMEOUT the write is abandoned and the FSM returns to READ.
  reg [23:0] usbwaitcounter=0; // (counts to USB_WAIT_TIMEOUT)
  localparam USB_WAIT_TIMEOUT = 12500000; // 0.25 s at 50 MHz - a working hat drains in microseconds
  // Event readout with command 153 (instead of 51) appends a 16-bit sum of all the event's bytes, so the
  // host can verify every event it gets over serial and simply re-request it (153 again, without
  // re-priming, re-sends the same event) if a byte was lost or corrupted on the way.
  reg sendcrc=0;          // the event being sent was requested with 153
  reg [15:0] evsum=0;     // running sum of the event bytes sent so far
  reg [7:0] txbyte;       // the event byte being handed to the UART
  reg rearmaftercrc=0;    // autorearm the trigger once the checksum has gone out
  // The sample RAMs' read port registers its address, read enable and output, so ram_outputN shows the sample at a
  // new read address only a few clocks after it is set. Clocks since the readout started (saturating): the first
  // byte of an event (serial or slow USB2) is not sent before it is valid. Later bytes are always far enough apart.
  reg [3:0] ramsettle=0;
  localparam RAM_SETTLE = 8;

  // Clock-in watch. An ID of 1-9 (a bare byte 1-9, or command 50) also makes the board take its clock from clock_in,
  // the neighbouring board's clock, as a clock slave. With no clock coming in there (a lone board, given that byte
  // because the byte of the command it belonged to was lost) the PLL would lose its reference and the board would
  // stop until power-cycled. So it only switches when a clock is actually coming in on clock_in.
  // A 50 MHz clock_in sampled at 125 MHz changes on about 80% of the samples (also once this board is locked to it);
  // a missing or floating input hardly changes. clkin_ok: the last window of 2^16 samples (0.5 ms) had >= 2^14 changes.
  reg [2:0] clkin_s=0; // clock_in synchronizer, and the sample before
  reg [15:0] clkin_win=0, clkin_changes=0;
  reg clkin_ok=0;
  reg clkwatch_test=0; // (command 155) watch an internal 25 MHz signal instead of clock_in, to test the watch itself
  reg [1:0] clkwatch_test_s=0;
  reg testclk25=0;
  always @(posedge clk) testclk25 <= ~testclk25;
  always @(posedge clk_adc) begin
    clkwatch_test_s <= {clkwatch_test_s[0], clkwatch_test};
    clkin_s <= {clkin_s[1:0], (clkwatch_test_s[1] ? testclk25 : clock_in)};
    clkin_win <= clkin_win + 1'b1;
    if (clkin_win == 16'hffff) begin
      clkin_ok <= (clkin_changes >= 16'h4000);
      clkin_changes <= 0;
    end
    else if (clkin_s[2] != clkin_s[1]) clkin_changes <= clkin_changes + 1'b1;
  end
  reg [1:0] clkin_ok_s=0;
  always @(posedge clk) clkin_ok_s <= {clkin_ok_s[0], clkin_ok};

  // While the PLL is not locked (at power-up, or when it lost its reference, e.g. a clock slave whose clock_in went
  // away), its clocks may run fast or glitch, and a state machine can end up anywhere. Hold the command and I2C
  // state machines and the SPI handshake idle until it is locked again. Settings are kept. (Quartus' safe state
  // machines, in serial1.qsf, also bring a state machine back from an illegal state.)
  reg [2:0] pll_locked_s=0;
  always @(posedge clk) pll_locked_s <= {pll_locked_s[1:0], pll_locked};
  wire pll_lost = !pll_locked_s[2];

  // For checking the board's clock (156): a free-running count of clk's cycles (the host compares it with its own
  // clock), and how many times the PLL has lost lock since power-up (stops at 255; the lock at power-up isn't
  // counted). A flaky oscillator (e.g. a bad solder joint) makes the PLL lose lock, or its clocks wander.
  // clk comes from that PLL and can stop while it is unlocked (it resets itself on a loss of lock), so a loss of lock
  // sets unlock_flag at once, without clk; once the PLL is locked again it is counted and cleared. (Several losses
  // while clk is stopped count as one.) It powers up set, and that first one, the lock at power-up, isn't counted.
  reg [31:0] clkcycles=0;
  reg [7:0] pll_unlocks=0;
  reg unlock_flag=1'b1, unlock_clr=1'b0;
  always @(posedge clk or negedge pll_locked)
    if (!pll_locked) unlock_flag <= 1'b1;
    else if (unlock_clr) unlock_flag <= 1'b0;
  reg [2:0] unlock_s=0;
  reg [2:0] unlock_hold=0; // clocks until the cleared flag has come through unlock_s
  reg powerup_lock=1'b1;
  always @(posedge clk) begin
    clkcycles <= clkcycles+1;
    unlock_s <= {unlock_s[1:0], unlock_flag};
    unlock_clr <= 1'b0;
    if (unlock_hold!=0) unlock_hold <= unlock_hold-1'b1;
    else if (unlock_s[2] && !pll_lost) begin
      if (!powerup_lock && pll_unlocks!=8'hff) pll_unlocks <= pll_unlocks+1'b1;
      powerup_lock <= 1'b0;
      unlock_clr <= 1'b1;
      unlock_hold <= 3'd6;
    end
  end

  // The trigger rate counter counts at 125 MHz: copy it into this clock domain register to register (the clocks are
  // from the same PLL), so the path into the byte mux below is all in clk's domain.
  reg [31:0] trigratecounter_s=0;
  always @(posedge clk) trigratecounter_s <= trigratecounter;
  wire clockin_alive = clkin_ok_s[1] && !clkwatch_test; // (never switch on the strength of the self-test)
  reg addonetoextradata=0;
  
  output wire clk_rd;
  reg [7:0] usb2counter;
  output reg do_usb=0;
  input usb_clk60;
  inout wire [7:0] usb_dataio; // (bits 3-7 also drive the OLED, from displayin, while the hat isn't using them)
  input [4:0] displayin; // the OLED's SPI signals
  reg [7:0] usb_dataio_slow;
  reg [7:0] usb_dataio_fast;

  input usb_txe_busy;
  reg usb_txe_not_busy, usb_txe_not_busy_s; // (TXE# synchronized to clk, through two flops: it's asynchronous in slow mode)
  output wire usb_oe, usb_rd;
  input usb_rxf;
  output reg usb_pwrsv=1;
  output wire usb_wr, usb_siwu;
  reg usb_wr_slow, usb_siwu_slow;
  reg usb_wr_fast, usb_siwu_fast;
  reg checkfastusbwriting=0;
  
  reg scrreq=0; // toggled to have screenwriter draw column scrcol of the OLED's waveform with height scrh
  reg [6:0] scrcol=0;
  reg [5:0] scrh=0;
  reg [ram_width-1:0] screenoffset; // a sample's column on the screen, from 64 samples before the trigger (0-127 is on screen)
  
  //For writing out data in WRITE1,2
  reg[7:0] ioCount, ioCountToSend;
  reg[7:0] data[0:15];
  
  //For lockin calculations
  reg [7:0] numlockinbytes=16;//number of bytes of info to send for lockin info
  integer lockinresult1;
  integer lockinresult2;
  reg [15:0] lockinnumtoshift = 0;
  reg [20:0] chan2mean, chan3mean; // the sums of the (up to 8192) 8-bit samples (21 bits), then the means
  reg signed [8:0] lockind2, lockind3; // a sample minus its channel's mean
  reg signed [17:0] lockinprod; // and their product: a 9x9 multiply (it was 32x32, in logic elements)
  reg calcmeans;
  // The lock-in sums over the event's samples: nsmp of them from the event's start (all 2**ram_width if nsmp is 0),
  // rounded down to a power of 2 so the means are a shift. Pipelined: LOCKIN1 takes the differences from the means,
  // LOCKIN2 multiplies them, LOCKIN3 adds the product to the sum lockinacc says (1: lockinresult2, 2: lockinresult1).
  reg [3:0] lockinbits=0; // log2 of the number of samples summed
  reg [ram_width:0] lockinN=0; // the number of samples summed
  reg [ram_width-1:0] lockinstart=0; // the event's first sample
  reg [1:0] lockinacc=0;
  reg [15:0] lockinsum=0; // the sum of the 16 lock-in bytes, sent after them when the event was asked for with 153
  reg lockin_reading=0; // the lock-in reads the RAMs on clk with the slow address, also when fast USB2 is on
  function [3:0] floorlog2; // the index of the highest bit set (0 for 0)
    input [ram_width-1:0] v;
    integer k;
    begin
      floorlog2=0;
      for (k=0; k<ram_width; k=k+1) if (v[k]) floorlog2=k;
    end
  endfunction
  
  //for clock phase
  reg[7:0] pllclock_counter=0;
  reg[7:0] scanclk_cycles=0;
  output reg[2:0] phasecounterselect; // Dynamic phase shift counter Select. 000:all 001:M 010:C0 011:C1 100:C2 101:C3 110:C4. Registered in the rising edge of scanclk.
  output reg phaseupdown=1; // Dynamic phase shift direction; 1:UP, 0:DOWN. Registered in the PLL on the rising edge of scanclk.
  output reg phasestep=0;
  output reg scanclk=0;
  
  initial begin
    state<=READ;
	 i2cstate<=READ;
	 usb2state<=USBFAST_IDLE;
	 myid<=200;
	 master_clock<=2'b00;//start as my own master
	 imthelast<=0;//probably not last
	 rollingtrigger<=1;
	 triggerpoint<=(2**(ram_width-2));// 1/4 of the screen
	 downsample<=1;
	 serial_passthrough<=0;
	 usb_siwu_slow<=1;
	 usb_wr_slow<=1;//not writing: low from power-up until the first READ state could write a junk byte into the USB2 hat
	 gainsw<=4'b0000;//1 is for 1k resistor (gain 2), 0 is for 100 Ohm resistor (gain .2)
	 oversamp<=4'b0011;//1 is for _no_ oversampling (and only matters for bits 0 and 1)
	 led1<=1; //on
	 led2<=1; //on
	 led3<=1; //on
	 led4<=1; //on
	 io1<=0; //off
	 io2<=0; //off
	 io3<=0; //off
	 io4<=0; //off
  end
  
  //set the LEDs to indicate my ID
  always @(posedge clk) begin
	thecounter<=thecounter+1;
   if (thecounter[26]==1'b1 ) begin //flash every few seconds
		if (imthelast) begin
			led1<=0;		led2<=0;		led3<=0;//all off
		end
		else if (myid==0) begin
			led1<=0;		led2<=0;
		end
		else begin
			led1<=0;
		end
	end
	else begin
		if (imthelast) begin
			led1<=1;		led2<=1;		led3<=1;//all on
		end
		else if (myid==0) begin
			led1<=1;		led2<=1;
		end
		else begin
			led1<=1;
		end
	end
	if (thecounter[24]==1'b1 ) begin //pulse faster
		io3 <= 0;
	end
	else begin
		io3 <= 1;
	end
  end
  reg oldled1,oldled2,oldled3,oldled4,oldio1,oldio2,oldio3,oldio4;
  
//	reg [7:0] PWMoffset0 = 58; //22.7% *256;
//	reg [7:0] PWMoffset1 = 58; //22.7% *256;
//	reg [7:0] PWMoffset2 = 58; //22.7% *256;
//	reg [7:0] PWMoffset3 = 58; //22.7% *256;
//	reg [7:0] pwmcounter;
//	//For 1k and 0.1uF, freq=1.6kHz
//	//For 1k and 1uF, freq=160Hz
//	integer PWMratecounter=0;
//	integer PWMrate=2;//how fast we count the pwm clock
//   always @(posedge clk) begin
//		if (PWMratecounter>=PWMrate) begin
//			pwmcounter <= pwmcounter + 1'b1;  // free-running counter
//			PWMratecounter=0;
//		end
//		else PWMratecounter=PWMratecounter+1;
//	end
//	assign offset[0] = (PWMoffset0 > pwmcounter);  // comparators
//	assign offset[1] = (PWMoffset1 > pwmcounter);  // comparators
//	assign offset[2] = (PWMoffset2 > pwmcounter);  // comparators
//	assign offset[3] = (PWMoffset3 > pwmcounter);  // comparators
  
  always @(posedge clk) begin
    flgo<=0; // (a one-clock pulse, from the states below; non-blocking, as flashupdate reads it)
    usb_txe_not_busy_s <= ~usb_txe_busy; usb_txe_not_busy <= usb_txe_not_busy_s;
    usback_s <= {usback_s[0], usback}; // (the fast USB2 writer's acknowledge, synchronized to clk)
    // A command byte from the USB2 hat (the hat link holds one, in hat_rxdata) is taken like one from the serial
    // receiver, in the states that read bytes, in a clock without a serial byte. It is taken only then: the hat keeps
    // the host's bytes until they are read, while a serial byte is there for one clock only.
    hatbyte = hat_rxvalid && (hat_take_tgl==hat_take_seen) && !rxReady && fwd_room &&
      ((state==READ && !rxpend) || state==READMORE || state==FLASHRX || state==WAITING);
    if (hatbyte) hat_take_tgl <= ~hat_take_tgl;
    rxReadyE = rxReady || hatbyte;
    rxDataE = rxReady ? rxData : hat_rxdata;
    // Idle-gap detector (equivalent to the UART's RxD_endofpacket, derived here from
    // rxReady so no extra port/schematic wiring is needed): reset on every byte, and
    // saturate at the timeout so the integer can't run away.
    if (rxReadyE) rxgapcounter = 0;
    else if (rxgapcounter < READMORE_IDLE_TIMEOUT) rxgapcounter = rxgapcounter + 1;
    if (ramsettle!=RAM_SETTLE) ramsettle=ramsettle+1;
    // Hand I2C requests to the I2C engine (the always block further down), one at a time and only while it is idle:
    // it reads i2c_addr, i2cdata etc. while it works, so they must not change then. A host request that came while
    // it was busy (e.g. with an LED update) waits in i2cp* instead of being dropped; the LEDs and ios only update
    // when no host request is waiting, and their change is only marked done once it was actually sent.
    if (i2cstate!=READ) i2cgo=0; // the engine took the request
    else if (!i2cgo) begin
      if (startupi2c!=0) begin // (first, before any host request)
        i2c_addr=8'h20; // the first mcp io expander
        i2c_datacounttosend=2;
        case (startupi2c)
          // IOCONA in the expander's other register layout (BANK=1), which a stray write can leave until a power cycle:
          // back to the usual layout (where 0x05 is GPINTENB, 0 as at power-up), as the library's resetchips does
          2'd3: begin i2cdata[0]=8'h05; i2cdata[1]=8'h00; end
          2'd2: begin i2cdata[0]=8'h13; i2cdata[1]=8'hff; end // port B high: the ADCs' shutdown lines on (and DC coupling), as the library's cleanup leaves it
          default: begin i2cdata[0]=8'h01; i2cdata[1]=8'h00; end // then port B as outputs (they're inputs at power-up)
        endcase
        i2cdata[2]=0;
        i2cdoread=0;
        startupi2c=startupi2c-2'd1;
        i2cgo=1;
      end
      else if (i2cpend) begin
        i2c_addr=i2cpaddr;
        i2cdata[0]=i2cpdata[0]; i2cdata[1]=i2cpdata[1]; i2cdata[2]=i2cpdata[2];
        i2c_datacounttosend=i2cpcount;
        i2cdoread=i2cpread;
        i2cpend=0;
        i2cgo=1;
      end
      else if (gainportdirty) begin
        gainportdirty=0;
        i2c_datacounttosend=2;//how many bytes of info to send (not counting address)
        i2c_addr=8'h20; // the first mcp io expander
        i2cdata[0]=8'h12; // port a
        i2cdata[1][3:0]=gainsw; // set the low 4 bits to be correct for the gain
        i2cdata[1][7:4]=oversamp; // set the high 4 bits to be correct for the oversampling
        i2cdata[2]=0; // not used for mcp io expanders
        i2cdoread = 0;
        i2cgo=1;
      end
      else if (oldled1!=led1 || oldled2!=led2 || oldled3!=led3 || oldled4!=led4 || oldio1!=io1 || oldio2!=io2 || oldio3!=io3 || oldio4!=io4) begin
        oldled1=led1; oldled2=led2; oldled3=led3; oldled4=led4;
        oldio1=io1; oldio2=io2; oldio3=io3; oldio4=io4;
        i2c_datacounttosend=2;//how many bytes of info to send (not counting address)
        i2c_addr=8'h21; // the second mcp io expander
        i2cdata[0]=8'h12; // port a
        i2cdata[1][0]=led1; i2cdata[1][1]=led2; i2cdata[1][2]=led3; i2cdata[1][3]=led4; // set the low 4 bits to be correct for the leds
        i2cdata[1][4]=io1; i2cdata[1][5]=io2; i2cdata[1][6]=io3; i2cdata[1][7]=io4; // set the high 4 bits to be correct for the ios
        i2cdata[2]=0; // not used for mcp io expanders
        i2cdoread = 0;
        i2cgo=1;
      end
    end
    // Hand a waiting SPI write (131) to the SPI engine: hold SPIsend until the engine has left its idle state, then
    // wait until it is idle again (twice in a row, since a multi-bit SPIstate can be caught mid-change) before the
    // next one. The timeouts (82 us; a write takes about 14 us) keep a stuck engine from blocking later writes.
    spistate_s1 <= SPIstate; spistate_s2 <= spistate_s1;
    spiidle_prev <= (spistate_s2==0);
    case (spiphase)
      0: if (spipend) begin SPIsenddata=spipdata; SPIsend=1; spipend=0; spitimer=0; spiphase=1; end
      1: begin
        spitimer=spitimer+1'b1;
        if (spistate_s2!=0 || spitimer==12'hfff) begin SPIsend=0; spitimer=0; spiphase=2; end
      end
      default: begin
        spitimer=spitimer+1'b1;
        if ((spistate_s2==0 && spiidle_prev) || spitimer==12'hfff) spiphase=0;
      end
    endcase
    case (state)
	 
      READ: begin
		  get_ext_data_r<=0;
		  arm_req<=0;
		  adcreset<=1;
		  txStartR=0;
		  getadcdata<=0;
		  bytesread<=0;
		  byteswanted<=0;
		  newcomdata<=0;
		  usb_wr_slow<=1;
        ioCount = 0;
		  addonetoextradata=0;
		  serialdelaycounter=0;
		  trigratecountreset=0;
		  lockin_reading=0;
        if (rxReadyE || rxpend) begin
			 readdata = rxpend ? rxpenddata : rxDataE; // (a byte that ended a WAITING, or a new one)
			 fromhat <= rxpend ? rxpendhat : hatbyte; // (replies go back the way the command came)
			 // A command from this board's own hat is for this board, whatever the chain's last selection was
			 if (rxpend ? rxpendhat : hatbyte) serial_passthrough=0;
			 rxpend=0;
          state = SOLVING;
        end
      end
		
		READMORE: begin
			newcomdata=0;
			if (rxReadyE) begin
				extradata[bytesread] = rxDataE;
				if (addonetoextradata) comdata=rxDataE+1;//for propogating the board ID
				else comdata=rxDataE;
				newcomdata=1; //pass it on
				bytesread = bytesread+1;
				if (bytesread>=byteswanted) state=SOLVING;
			end
			else if (rxgapcounter>=READMORE_IDLE_TIMEOUT) begin
				// The host paused part-way through a command (an argument byte was lost
				// or corrupted). Abandon the partial command and resync to the idle READ
				// state, rather than consuming the next command's bytes as arguments -
				// which would silently misframe the whole command stream until reset.
				state=READ;
			end
		end

      SOLVING: begin
			if (readdata < 10) begin // got character "0-9"
				myid=readdata;//remember my ID
				if (readdata==0) begin
					master_clock=2'b00; //remain my own master
				end
				else if (clockin_alive) master_clock=2'b01; //now a slave!
				else if (!clkwatch_test) master_clock=2'b00; // no clock coming in on clock_in: stay my own master (see the clock-in watch)
				comdata=(readdata+1); // give the next one an ID one larger
				newcomdata=1; //pass it on
				state=READ;
			end
			else if (readdata > 9 && readdata < 20) begin // got character "10-19"
				if (myid==(readdata-10)) begin
					//read me out
					sendcrc=0;
					serial_passthrough=0;
					timeoutcounter=0;//start the clock
					state=WAITING;
				end
				else begin
					//pass it on, and set serial to "passthrough mode"
					serial_passthrough=1;
					comdata=readdata;
					newcomdata=1; //pass it on
					state=READ;
				end
			end
			else if (readdata > 19 && readdata < 30) begin // got character "20-29"
				lastid=readdata-8'd20;
				if (myid==(readdata-20)) begin
					imthelast=1; // I'm the last one
					outputclk=0;
				end
				else begin
					imthelast=0;
					outputclk=1;
				end
				comdata=readdata;
				newcomdata=1; //pass it on
				state=READ;
			end
			else if (readdata > 29 && readdata < 40) begin // got character "30-39"
				if (myid==(readdata-30)) begin
					//make me active
					serial_passthrough=0;
				end
				else begin
					//pass it on, and set serial to "passthrough mode"
					serial_passthrough=1;
					comdata=readdata;
					newcomdata=1; //pass it on
				end
				state=READ;
			end
			
			// 40 is reserved for doing nothing, to check timing
			
			else if (readdata==50) begin
				byteswanted=1;//wait for next byte which is the ID to take (replacing 0-9)
				comdata=readdata;	
				newcomdata=1; //pass it on
				addonetoextradata=1;// give the next one an ID one larger
				if (bytesread<byteswanted) state=READMORE;
				else begin
					myid=extradata[0];//remember my ID
					if (extradata[0]==0) begin
						master_clock=2'b00; //remain my own master
					end
					else if (clockin_alive) master_clock=2'b01; //now a slave!
					else if (!clkwatch_test) master_clock=2'b00; // no clock coming in on clock_in: stay my own master (see the clock-in watch)
					state=READ;
				end
			end
			else if (readdata==51 || readdata==153) begin // 153: same, but append a 16-bit checksum (serial only)
				byteswanted=1;//wait for next byte which is the board to read out (replacing 10-19)
				comdata=readdata;
				newcomdata=1; //pass it on
				if (bytesread<byteswanted) state=READMORE;
				else begin
					if (myid==extradata[0] || extradata[0]==255) begin // if 255 all boards read out with one command
						//read me out
						sendcrc=(readdata==153);
						serial_passthrough=0;
						timeoutcounter=0;//start the clock
						state=WAITING;
					end
					else begin
						//if (myid<extradata[0]) begin
							//pass it on, and set serial to "passthrough mode"
							serial_passthrough=1;
						//end
						state=READ;
					end
				end
			end
			else if (readdata==52) begin
				byteswanted=1;//wait for next byte which is the board id that's the last one (replacing 20-29)
				comdata=readdata;	
				newcomdata=1; //pass it on
				if (bytesread<byteswanted) state=READMORE;
				else begin
					lastid=extradata[0];
					if (myid==extradata[0]) begin
						imthelast=1; // I'm the last one
						outputclk=0;
					end
					else begin
						imthelast=0;
						outputclk=1;
					end
					state=READ;
				end
			end
			else if (readdata==53) begin
				byteswanted=1;//wait for next byte which is the board to not set to serial passthrough, but all others go into serial passthough (replacing 30-39)
				comdata=readdata;	
				newcomdata=1; //pass it on
				if (bytesread<byteswanted) state=READMORE;
				else begin
					if (myid==extradata[0]) begin
						//make me active
						serial_passthrough=0;
					end
					else begin
						//if (myid<extradata[0]) begin
							//pass it on, and set serial to "passthrough mode"
							serial_passthrough=1;
						//end
					end
					state=READ;
				end
			end
			
			else if (54==readdata) begin
				if (imthelast) outputclk = ~outputclk; //tell the last one to toggle outputting the clock on the left
				comdata=readdata;
				newcomdata=1; //pass it on
				state=READ;
			end
			else if (55==readdata) begin //adjust clock phases, if I'm the active one
				if (serial_passthrough) begin
					comdata=readdata;
					newcomdata=1; //pass it on
					state=READ;
				end
				else begin
					phasecounterselect=3'b000; // all clocks - see https://www.intel.com/content/dam/www/programmable/us/en/pdfs/literature/hb/cyc3/cyc3_ciii51006.pdf table 5-10
					//phaseupdown=1'b1; // up
					scanclk=1'b0; // start low
					phasestep=1'b1; // assert!
					pllclock_counter=0;
					scanclk_cycles=0;
					state=PLLCLOCK;
				end
			end
			
			else if (readdata==56) begin
				byteswanted=1;//wait for next byte which is the ext_trig_delay
				comdata=readdata;	
				newcomdata=1; //pass it on
				if (bytesread<byteswanted) state=READMORE;
				else begin
					ext_trig_delay = extradata[0];
					state=READ;
				end
			end
			else if (57==readdata) begin // tell them all toggle just taking triggers in towards the right
				noselftrig=~noselftrig;
				comdata=readdata;
				newcomdata=1; //pass it on
				state=READ;
			end
			else if (58==readdata) begin // tell them all toggle fast usb2 (sync 245 fifo)
				do_fast_usb=~do_fast_usb;
				comdata=readdata;
				newcomdata=1; //pass it on
				state=READ;
			end
			else if (59==readdata) begin // tell them all toggle fast usb2 write cross-checking
				checkfastusbwriting=~checkfastusbwriting;
				comdata=readdata;
				newcomdata=1; //pass it on
				state=READ;
			end			
			
			else if (100==readdata) begin
				//tell them all to prime the trigger (one that isn't the last arms when the last one does: see arm_req)
				if (hops_after==8'd0 || imthelast) get_ext_data_r=1;
				else if (!arm_wait) arm_req=1;
				comdata=readdata;
				newcomdata=1; //pass it on
				state=READ;
			end
			
			else if (101==readdata) begin
				//tell them all to roll the trigger
				io1=1;
				rollingtrigger=1;
				comdata=readdata;
				newcomdata=1; //pass it on
				state=READ;
			end
			else if (102==readdata) begin
				//tell them all to not roll the trigger
				io1=0;
				rollingtrigger=0;
				comdata=readdata;
				newcomdata=1; //pass it on
				state=READ;
			end
			
			else if (readdata>109 && readdata<120) begin // 110 to 119
				if (serial_passthrough) begin
					comdata=readdata;
					newcomdata=1; //pass it on
					state=READ;
				end
				else begin
					if (readdata==119) getadcadr<=17;//send the data from the temp sensor
					else getadcadr<=(readdata-110);//send the data from adc, so 110->0 (pin AIN1), 111->1 (pin 6), up to 118->8 (pin 14)
					writesamp<=0;
					timeoutcounter=0;
					state=WAIT_ADC1;
				end
			end
			else if (readdata==120) begin
				byteswanted=2;//wait for next bytes which are the number of samples to read from max10 adc
				comdata=readdata;
				newcomdata=1; //pass it on
				if (bytesread<byteswanted) state=READMORE;
				else begin
					nsamp=256*extradata[0]+extradata[1];
					// 1 to 2047: the slow ADC RAM holds 2048 samples (11 bit writesamp address); 0, or more than it holds, would
					// never end the sampling loop below (WAIT_ADC), and the board would be deaf until power-cycled
					if (nsamp>2047) nsamp=2047;
					else if (nsamp==0) nsamp=1;
					state=READ;
				end
			end
			else if (readdata==121) begin
				byteswanted=2;//wait for next bytes which are the trigger point
				comdata=readdata;
				newcomdata=1; //pass it on
				if (bytesread<byteswanted) state=READMORE;
				else begin
					cmdarg={extradata[0],extradata[1]};//(triggerpoint has only ram_width bits: 8192 would become 0, 9000 808...)
					// 4 to 16 before the end of the samples sent (122): further on, the readout window would hold no trigger
					if (nsmp!=0 && nsmp<20) triggerpoint=nsmp/2;
					else if (cmdarg+16>((nsmp==0) ? (2**ram_width) : nsmp)) triggerpoint=((nsmp==0) ? (2**ram_width) : nsmp)-16;
					else if (cmdarg<4) triggerpoint=4;
					else triggerpoint=cmdarg[ram_width-1:0];
					state=READ;
				end
			end
			else if (readdata==122) begin
				byteswanted=2;//wait for next bytes which are the number of samples to send
				comdata=readdata;	
				newcomdata=1; //pass it on
				if (bytesread<byteswanted) state=READMORE;
				else begin
					cmdarg={extradata[0],extradata[1]};
					if (cmdarg>=2**ram_width) nsmp=0;//all of the RAM, as 0 asks (and as 8192 used to give by wrapping to 0)
					else nsmp=cmdarg[ram_width-1:0];
					if (nsmp!=0 && triggerpoint+5>nsmp) triggerpoint=nsmp/2; // (nsmp-5 wrapped for nsmp 1-4, so it wasn't moved)
					state=READ;
				end
			end
			else if (readdata==123) begin
				byteswanted=1;//wait for next byte which is the number of bytes to skip after each send, log2
				comdata=readdata;	
				newcomdata=1; //pass it on
				if (bytesread<byteswanted) state=READMORE;
				else begin
					sendincrement = (extradata[0]>ram_width-1) ? ram_width-1 : extradata[0]; // (13+ moved a whole channel per byte)
					state=READ;
				end
			end
			else if (readdata==124) begin
				comdata=readdata;	newcomdata=1; //pass it on
				byteswanted=1;//wait for next byte which is the number of samples to skip in the ADC, log2
				if (bytesread<byteswanted) state=READMORE;
				else begin
					if (extradata[0]>22) extradata[0]=22;
					downsample=extradata[0];
					state=READ;
				end
			end
			else if (readdata==125) begin
				comdata=readdata;	newcomdata=1; //pass it on
				byteswanted=1;//wait for next byte which is the number of clock ticks to wait between sending bytes, log2
				if (bytesread<byteswanted) state=READMORE;
				else begin
					if (extradata[0]>30) extradata[0]=30;
					clockbitstowait=extradata[0];
					state=READ;
				end
			end
			else if (readdata==126) begin
				comdata=readdata;	newcomdata=1; //pass it on
				byteswanted=1;//wait for next byte which is the channel to draw on the mini-display
				if (bytesread<byteswanted) state=READMORE;
				else begin
					chanforscreen=extradata[0];
					state=READ;
				end
			end
			
			else if (readdata==127) begin
				comdata=readdata;	newcomdata=1; //pass it on
				byteswanted=1;//wait for next byte which is the trigger threshold
				if (bytesread<byteswanted) state=READMORE;
				else begin
					trigthresh=extradata[0];
					state=READ;
				end
			end
			else if (readdata==128) begin
				comdata=readdata;	newcomdata=1; //pass it on
				byteswanted=1;//wait for next byte which is the trigger type: rising, falling, either, ...
				if (bytesread<byteswanted) state=READMORE;
				else begin
					triggertype=extradata[0];
					state=READ;
				end
			end
			else if (readdata==129) begin
				byteswanted=2;//wait for next bytes which are the trigger time over/under threshold required
				comdata=readdata;	
				newcomdata=1; //pass it on
				if (bytesread<byteswanted) state=READMORE;
				else begin
					triggertot=256*extradata[0]+extradata[1];
					state=READ;
				end
			end
			else if (readdata==130) begin
				comdata=readdata;	newcomdata=1; //pass it on
				byteswanted=1;//wait for next byte which is whether to trigger or not trigger on a given channel
				if (bytesread<byteswanted) state=READMORE;
				else begin
					if (extradata[0]/4 ==myid) begin //I have this channel
						trigchannels[extradata[0]%4]=~trigchannels[extradata[0]%4];//invert previous value
					end
					state=READ;
				end
			end
			else if (readdata==131) begin
				byteswanted=2;//wait for next bytes which are the data to send to SPI on the ADCs
				comdata=readdata;
				newcomdata=1; //pass it on
				if (bytesread<byteswanted) state=READMORE;
				else begin
					// (queued for the SPI engine: see the start of the always block)
					spipdata[15:8]=extradata[0];//0 (write) and the 7 bit address
					spipdata[7:0]=extradata[1];//the bits to write to that address
					spipdata[15]=1'b0;//write is 0
					spipend=1;
					state=READ;
				end
			end
			else if (readdata==132) begin // send the delaycounter TDC data, if I'm the board being read out
				if (serial_passthrough) begin
					comdata=readdata;
					newcomdata=1; //pass it on
					state=READ;
				end
				else begin
					ioCountToSend = 1;
					data[0]=delaycounter;
					state=WRITE1;
				end
			end
			else if (readdata==133) begin // send the carrycounter TDC data, if I'm the board being read out
				if (serial_passthrough) begin
					comdata=readdata;
					newcomdata=1; //pass it on
					state=READ;
				end
				else begin
					ioCountToSend = 1;
					data[0]=carrycounter;
					state=WRITE1;
				end
			end
			else if (readdata==134) begin
				byteswanted=1;//wait for next byte which is the channel
				comdata=readdata;
				newcomdata=1; //pass it on
				if (bytesread<byteswanted) state=READMORE;
				else begin
					if (extradata[0]/4 ==myid) begin //I have this channel
						gainsw[extradata[0]%4]=~gainsw[extradata[0]%4];//switch the gain of the channel
					end
					gainportdirty=1; // write them out to the relays (queued for the I2C engine: see the start of the always block)
					state=READ;
				end
			end
			else if (readdata==135) begin
				byteswanted=2;//wait for next bytes which are the serialdelaytimerwait
				comdata=readdata;
				newcomdata=1; //pass it on
				if (bytesread<byteswanted) state=READMORE;
				else begin
					// 50 * amount given, so amount given in microseconds (20ns*50=1us) (except for the flipping clockbitstowait, so
					// actually 2 us steps!). At most 1000: more kept the board deaf for minutes per event (the host uses up to 400).
					if (256*extradata[0]+extradata[1]>1000) serialdelayarg=1000;
					else serialdelayarg=256*extradata[0]+extradata[1];
					serialdelaytimerwait=50*serialdelayarg;
					state=READ;
				end
			end
			else if (readdata==136) begin
				byteswanted=6;//wait for next bytes which are the stuff to send over i2c
				comdata=readdata;
				newcomdata=1; //pass it on
				if (bytesread<byteswanted) state=READMORE;
				else begin
					//i2c_addr = 7'b0100000;// 0x20 // for all 3 pins of (last 3 digits) to GND of MCP23017
					//i2c_addr = 7'b0100001;// 0x21 // for all a pin to VCC of MCP23017
					//i2c_addr = 7'b1100000;// 0x60 // for MCP4728
					// only pay attention if the board is broadcast (id 200) or for my id! And only to 1-3 bytes: more would send
					// zeros (i2cdata[3-7] aren't set) into the following registers, 0 a lone address byte (a garbled command)
					if ((extradata[5]==myid || extradata[5]==200) && extradata[0]>=1 && extradata[0]<=3) begin
						// (queued for the I2C engine: see the start of the always block)
						i2cpcount=extradata[0];//how many bytes of info to send (not counting address)
						i2cpaddr=extradata[1]; // get address to write to
						i2cpdata[0]=extradata[2];
						i2cpdata[1]=extradata[3];
						i2cpdata[2]=extradata[4];
						i2cpread=0;
						i2cpend=1;
					end
					state=READ;
				end
			end
			else if (137==readdata) begin
				//tell them to send over FT232H USB
				do_usb=~do_usb;
				comdata=readdata;
				newcomdata=1; //pass it on
				state=READ;
			end
			else if (readdata==138) begin
				byteswanted=2;//wait for next bytes which are the lockinnumtoshift
				comdata=readdata;
				newcomdata=1; //pass it on
				if (bytesread<byteswanted) state=READMORE;
				else begin
					lockinnumtoshift = 256*extradata[0]+extradata[1];
					state=READ;
				end
			end
			else if (139==readdata) begin
				//tell them to toggle automatic rearm of the trigger
				autorearm=~autorearm;
				comdata=readdata;
				newcomdata=1; //pass it on
				state=READ;
			end
			else if (readdata==140) begin
				byteswanted=1;//wait for next byte which is the high trigger threshold (must be below this to trigger)
				comdata=readdata;
				newcomdata=1; //pass it on
				if (bytesread<byteswanted) state=READMORE;
				else begin
					trigthreshtwo = extradata[0];
					state=READ;
				end
			end
			else if (readdata==141) begin
				byteswanted=1;//wait for next byte which is the channel to toggle oversampling for
				comdata=readdata;
				newcomdata=1; //pass it on
				if (bytesread<byteswanted) state=READMORE;
				else begin
					if (extradata[0]/4 ==myid) begin //I have this channel
						oversamp[extradata[0]%4]=~oversamp[extradata[0]%4];//switch the oversampling of the channel
					end
					gainportdirty=1; // write them out to the relays (queued for the I2C engine: see the start of the always block)
					state=READ;
				end
			end			
			else if (readdata==142) begin // send the uniqueID
				if (serial_passthrough) begin
					comdata=readdata;
					newcomdata=1; //pass it on
					state=READ;
				end
				else begin
					data[0]=chip_id[7+8*0:8*0];
					data[1]=chip_id[7+8*1:8*1];
					data[2]=chip_id[7+8*2:8*2];
					data[3]=chip_id[7+8*3:8*3];
					data[4]=chip_id[7+8*4:8*4];
					data[5]=chip_id[7+8*5:8*5];
					data[6]=chip_id[7+8*6:8*6];
					data[7]=chip_id[7+8*7:8*7];
					ioCountToSend = 8; // send 8 bytes
					state=WRITE1;
				end
			end
			else if (143==readdata) begin
				//tell them to toggle highres mode
				highres=~highres;
				comdata=readdata;
				newcomdata=1; //pass it on
				state=READ;
			end
			else if (144==readdata) begin
				//tell them to toggle using ext_trig_in
				use_ext_trig=~use_ext_trig;
				comdata=readdata;
				newcomdata=1; //pass it on
				state=READ;
			end
			else if (readdata==145) begin
				byteswanted=1;//wait for next byte which is the number of blocks to send out (for fast adc data, digitial logic analyzer data, etc.)
				comdata=readdata;
				newcomdata=1; //pass it on
				if (bytesread<byteswanted) state=READMORE;
				else begin
					if (extradata[0]>=1 && extradata[0]<=5) blockstosend = extradata[0]; // (4 channels, and the logic analyzer; 0, 6 and 7 sent a stale byte, 8+ wrapped)
					state=READ;
				end
			end
			else if (readdata==146) begin // send out a byte read from i2c
				byteswanted=3;//wait for next bytes which are the chip/address to read from and the board id (or all)
				comdata=readdata;
				newcomdata=1; //pass it on
				if (bytesread<byteswanted) state=READMORE;
				else begin
					if (extradata[2]==myid || extradata[2]==200) begin // only pay attention if the board is broadcast (id 200) or for my id!
						// (queued for the I2C engine: see the start of the always block)
						i2cpaddr=extradata[0]; // get chip to read from
						i2cpcount=2;
						i2cpdata[0]=extradata[1]; // get address to read from
						i2cpdata[1]=0; // dummy
						i2cpdata[2]=0;
						i2cpread=1;
						i2cpend=1;
						//send message with read info (note - it won't be correct yet, since it takes time to read, so check back a little later!)
						ioCountToSend = 1;
						data[0] = i2c_datard;
						state=WRITE1;
					end
					else state=READ;
				end
			end
			else if (readdata==147) begin // send the firmware version
				if (serial_passthrough) begin
					comdata=readdata;
					newcomdata=1; //pass it on
					state=READ;
				end
				else begin
					ioCountToSend = 1;
					data[0]=39; // this is the firmware version (28: 147 also resets the gain relays, SPI writes queued, slow ADC readout fixed, ext trigger delays up to 31, 4-channel coincidence; 29: 121/122 clamp their whole argument, USB2 hat write line idle from power-up, spare pins locked; 30: idle state machines while the PLL is unlocked, safe state machines, cleaner clock crossings; 31: ADC data captured in the I/O registers, narrower counters, 9x9 lock-in multiplies, 156 clock check; 32: a command ends the wait for a trigger, lock-in over the event's samples in 3 ms with a checksum, 157 settings readback, arguments checked, the ADCs off at startup; 33: trigger board support removed (trigout[0] pulses on each trigger in noselftrig mode too), OLED columns updated with the trigger anywhere in memory and drawn as they're read out (1,282 fewer LEs), pong start screen, fast USB2 events handed over with a request/acknowledge toggle, fast USB2 registers next to their pins; 34: firmware updates over serial, 160-164, with the factory image kept as a fallback; 35: commands and replies over the USB2 hat as well, so a board with a hat needs no serial cable; 36: SIWU# held low for 250 ns and never while a byte is written to the hat, which lost a reply byte about every 50 million; built with the hat pins' load and OE# timed over two clocks, issue 87; 37: with averaging on, an acquisition's first sample is no longer a partial sum (a quarter of the signal at downsample 2), which it was in an event triggered at once; 38: a board that isn't the last takes bytes from its hat only as fast as it can pass them on down the chain (a burst of more than 8 lost bytes on the way), and an event of the whole sample memory is in order and whole (its first sample was overwritten by a newer one, and in 1 event in 2^downsample it was the newest); 39: in a chain, every board arms when the last one does (each armed a hop, 7.4 us, after the one before, so a trigger then could be taken by some boards and not others, which took a later one), and doesn't send its last event for a request before it has armed)
					state=WRITE1;
				end
				
				//reset stuff!				
				rden=0;
				trigthresh = 8'h80;
				trigthreshtwo=8'hff;
				trigchannels = 4'b1111;
				triggertype = 4'b0001;   
				highres=0;
				use_ext_trig=0;
				ext_trig_delay=0;
				noselftrig=0;
				SendCount=0;
				blockstosend=4;
				nsamp = 6;
				clockbitstowait=5;
				sendincrement = 0;
				nsmp = 0;
				chanforscreen=0;
				autorearm=0;
				do_usb=0;
				checkfastusbwriting=0;
				rollingtrigger=1;
				triggerpoint=(2**(ram_width-2));
				downsample=1;
				gainsw=4'b0000;
				oversamp=4'b0011;
				gainportdirty=1; // and set the relays to match
				do_fast_usb=0;
				lockinnumtoshift=0; // (a stale one sent lock-in bytes ahead of every event)
				triggertot=0;
				serialdelayarg=0; serialdelaytimerwait=0;
				clkwatch_test=0;
				nselftrigcoincidentreq=0;
				selftrigtempholdtime=10;
				allowsamechancoin=0;
			end
			else if (readdata==148) begin
				byteswanted=1;//wait for next byte which is the number of coincident channels to require for the self trigger
				comdata=readdata;
				newcomdata=1; //pass it on
				if (bytesread<byteswanted) state=READMORE;
				else begin
					nselftrigcoincidentreq = extradata[0];
					state=READ;
				end
			end
			else if (readdata==149) begin
				byteswanted=1;//wait for next byte which is how long to hold the self trigger active for (for coincidence purposes, and now trigger rate counter deadtime too)
				comdata=readdata;
				newcomdata=1; //pass it on
				if (bytesread<byteswanted) state=READMORE;
				else begin
					selftrigtempholdtime = extradata[0];
					state=READ;
				end
			end
			else if (150==readdata) begin
				//tell them to toggle allow same channel coincidence
				allowsamechancoin=~allowsamechancoin;
				comdata=readdata;
				newcomdata=1; //pass it on
				state=READ;
			end
			else if (readdata==151) begin // send the number of triggers, and reset
				if (serial_passthrough) begin
					comdata=readdata;
					newcomdata=1; //pass it on
					state=READ;
				end
				else begin
					data[0]=trigratecounter_s[7+8*0:8*0];
					data[1]=trigratecounter_s[7+8*1:8*1];
					data[2]=trigratecounter_s[7+8*2:8*2];
					data[3]=trigratecounter_s[7+8*3:8*3];
					ioCountToSend = 4; // send 4 bytes
					trigratecountreset=1;
					state=WRITE1;
				end
			end
			else if (readdata==154) begin // send the clock-in watch status
				if (serial_passthrough) begin
					comdata=readdata;
					newcomdata=1; //pass it on
					state=READ;
				end
				else begin
					// bit 0: a clock is coming in on clock_in (or, in the self-test, on the internal test signal)
					// bit 1: this board takes its clock from clock_in (clock slave); bit 2: the self-test is on
					data[0]={5'b00000, clkwatch_test, (master_clock==2'b01), clkin_ok_s[1]};
					ioCountToSend = 1;
					state=WRITE1;
				end
			end
			else if (readdata==156) begin // send the clock check: clk's cycle count (4 bytes, low byte first), the PLL's
				// loss-of-lock count, and a check byte (the sum of those 5 bytes)
				if (serial_passthrough) begin
					comdata=readdata;
					newcomdata=1; //pass it on
					state=READ;
				end
				else begin
					data[0]=clkcycles[7:0];
					data[1]=clkcycles[15:8];
					data[2]=clkcycles[23:16];
					data[3]=clkcycles[31:24];
					data[4]=pll_unlocks;
					data[5]=clkcycles[7:0]+clkcycles[15:8]+clkcycles[23:16]+clkcycles[31:24]+pll_unlocks;
					ioCountToSend = 6;
					state=WRITE1;
				end
			end
			else if (readdata==157) begin // send the settings, for the host to check them (see SETTINGS1), and their 16-bit sum
				if (serial_passthrough) begin
					comdata=readdata;
					newcomdata=1; //pass it on
					state=READ;
				end
				else begin
					ioCount=0;
					evsum=0;
					state=SETTINGS1;
				end
			end
			else if (155==readdata) begin
				//tell them to toggle the clock-in watch self-test (it then watches an internal 25 MHz signal instead of clock_in)
				clkwatch_test=~clkwatch_test;
				comdata=readdata;
				newcomdata=1; //pass it on
				state=READ;
			end

			// Firmware updates (firmware 34+; see flashupdate.v and commands.md). The active board acts on them; the
			// others pass them on, like the board's replies.
			else if (readdata==160) begin // the updater's status: 12 bytes, then their 16-bit sum
				if (serial_passthrough) begin
					comdata=readdata;
					newcomdata=1; //pass it on
					state=READ;
				end
				else begin
					ioCount=0;
					evsum=0;
					state=FLASHST1;
				end
			end
			else if (readdata==161 || readdata==164) begin // erase a sector (1-4) / reboot into an image (0 or 1): the
				byteswanted=2;                               // number, then 255 minus it (a garbled byte can't do either)
				comdata=readdata;
				newcomdata=1; //pass it on
				if (bytesread<byteswanted) state=READMORE;
				else if (serial_passthrough) state=READ;
				else if (extradata[1]!=~extradata[0]) begin
					if (readdata==161) begin data[0]=8'd2; ioCount=0; ioCountToSend=1; state=WRITE1; end // (refused)
					else state=READ;
				end
				else if (readdata==161) begin
					if (extradata[0]>=1 && extradata[0]<=4) begin
						flop=FL_ERASE; fladdr={14'd0, extradata[0][2:0]}; flgo<=1; state=FLASHWAIT;
					end
					else begin data[0]=8'd2; ioCount=0; ioCountToSend=1; state=WRITE1; end
				end
				else begin
					if (extradata[0]<=1) begin flop=FL_REBOOT; fladdr={16'd0, extradata[0][0]}; flgo<=1; state=FLASHWAIT; end
					else state=READ;
				end
			end
			else if (readdata==162) begin // write a word: 17 bytes follow (see FLASHRX)
				comdata=readdata;
				newcomdata=1; //pass it on
				flnib=0; fls1=0; fls2=0;
				state=FLASHRX;
			end
			else if (readdata==163) begin // read words: the first's address (3 bytes, high first), and how many (1-64)
				byteswanted=4;
				comdata=readdata;
				newcomdata=1; //pass it on
				if (bytesread<byteswanted) state=READMORE;
				else if (serial_passthrough) state=READ;
				else begin
					fladdr={extradata[0][0], extradata[1], extradata[2]};
					flnwords=(extradata[3]==0 || extradata[3]>64) ? 7'd64 : extradata[3][6:0];
					evsum=0;
					state=FLASHRD1;
				end
			end

			else state=READ; // if we got some other command, just ignore it
			// Pass each byte on once. A command with arguments comes through here twice; the second time, READMORE has
			// just passed its last argument byte on, so it doesn't pass its own byte on again: newcomdata stayed high
			// for a second clock with the command byte in comdata, which the next board got instead of the argument
			// whenever its forwarder was busy on the first clock.
			if (bytesread!=0) newcomdata=0;
      end
		
		// 162's 17 bytes, each 64-79 carrying 4 bits (high first): the word address (5), the word (8), then the Fletcher
		// sum of those 13 nibbles (s2 then s1, 8 bits each; s1 sums the nibbles, s2 sums s1 after each). 64-79 aren't
		// commands, so if the 162 is lost its bytes do nothing, and a lost byte here only loses this word: the host
		// reads the flash back. (The host follows each 162 with bytes 40, which do nothing, while the flash writes.)
		FLASHRX: begin
			newcomdata=0;
			if (rxReadyE) begin
				if (rxDataE[7:4]==4'h4) begin
					comdata=rxDataE;
					newcomdata=1; //pass it on
					flframe={flframe[63:0], rxDataE[3:0]};
					if (flnib<13) begin fls1=fls1+rxDataE[3:0]; fls2=fls2+fls1; end
					flnib=flnib+1'b1;
					if (flnib==17) state=FLASHGO;
				end
				else begin // a byte was lost: drop the word, and take this byte as a command
					if (!serial_passthrough) flwrbad=flwrbad+1'b1;
					rxpenddata=rxDataE; rxpendhat=hatbyte; rxpend=1;
					state=READ;
				end
			end
			else if (rxgapcounter>=READMORE_IDLE_TIMEOUT) begin
				if (!serial_passthrough) flwrbad=flwrbad+1'b1;
				state=READ;
			end
		end
		FLASHGO: begin
			if (serial_passthrough) state=READ;
			else if (flframe[15:0]=={fls2, fls1} && flframe[67:48]<20'd44032) begin // (image 0 isn't writable)
				flop=FL_WRITE; fladdr=flframe[64:48]; flgo<=1; // (flframe[47:16], the word, stays until it's written)
				state=FLASHWAIT;
			end
			else begin flwrbad=flwrbad+1'b1; state=READ; end
		end
		FLASHWAIT: begin // until the operation is done: a write takes up to 305 us, an erase up to 350 ms (bytes that
			if (!flbusy) begin // come meanwhile are dropped: the host waits)
				if (flop==FL_WRITE) begin
					if (flok) flwrok=flwrok+1'b1;
					else if (flwrfail!=8'hff) flwrfail=flwrfail+1'b1;
					state=READ;
				end
				else if (flop==FL_ERASE) begin // the reply: 1 erased, 0 failed
					flerase = flok ? 2'd1 : 2'd2;
					data[0]={7'd0, flok}; ioCount=0; ioCountToSend=1; state=WRITE1;
				end
				else state=READ; // (a reboot that didn't happen)
			end
		end
		// 163: the words, 4 bytes each (low byte first), then the 16-bit sum of the bytes (low byte first)
		FLASHRD1: begin
			flop=FL_READ; flgo<=1;
			state=FLASHRD2;
		end
		FLASHRD2: begin
			if (!flbusy) begin ioCount=0; state=FLASHRD3; end
		end
		FLASHRD3: begin
			if (!txBusyE) begin
				case (ioCount[1:0])
					2'd0: txData=flrdata[7:0];
					2'd1: txData=flrdata[15:8];
					2'd2: txData=flrdata[23:16];
					default: txData=flrdata[31:24];
				endcase
				evsum=evsum+txData;
				txStartR=1;
				state=FLASHRD4;
			end
		end
		FLASHRD4: begin
			txStartR=0;
			if (ioCount!=3) begin ioCount=ioCount+1'b1; state=FLASHRD3; end
			else begin
				fladdr=fladdr+1'b1;
				flnwords=flnwords-1'b1;
				if (flnwords!=0) state=FLASHRD1;
				else begin ioCount=0; state=FLASHSUM1; end
			end
		end
		FLASHSUM1: begin
			if (!txBusyE) begin
				txData = ioCount[0] ? evsum[15:8] : evsum[7:0];
				txStartR=1;
				state=FLASHSUM2;
			end
		end
		FLASHSUM2: begin
			txStartR=0;
			if (ioCount==0) begin ioCount=1; state=FLASHSUM1; end
			else state=READ;
		end
		// 160: the updater's status (see commands.md), then the 16-bit sum of the 12 bytes (low byte first)
		FLASHST1: begin
			if (!txBusyE) begin
				case (ioCount)
					0: txData = 8'd1; // (the updater's version)
					1: txData = {flstarted, flmarker, 2'b00, flmsm};
					2: txData = flprev1;
					3: txData = flprev2;
					4: txData = {6'd0, flinreg};
					5: txData = flcsr[7:0];
					6: txData = {6'd0, flerase};
					7: txData = flwrok[7:0];
					8: txData = flwrok[15:8];
					9: txData = flwrbad[7:0];
					10: txData = flwrbad[15:8];
					11: txData = flwrfail;
					12: txData = evsum[7:0];
					default: txData = evsum[15:8];
				endcase
				if (ioCount<12) evsum = evsum + txData;
				txStartR = 1;
				state = FLASHST2;
			end
		end
		FLASHST2: begin
			txStartR = 0;
			if (ioCount<13) begin
				ioCount = ioCount + 1;
				state = FLASHST1;
			end
			else state = READ;
		end

		PLLCLOCK: begin // to step the clock phase, you have to toggle scanclk a few times
			pllclock_counter=pllclock_counter+1;
			if (pllclock_counter[4]) begin
				scanclk = ~scanclk;
				pllclock_counter=0;
				scanclk_cycles=scanclk_cycles+1;
				if (scanclk_cycles>5) phasestep=1'b0; // deassert!
				if (scanclk_cycles>7) state=READ;
			end
		end
		
		WAITING: begin
			newcomdata<=0; //set this back, to just send out data once
			timeoutcounter=timeoutcounter+1;
			if (rxReadyE) begin // a new command: stop waiting (the event stays, for the next request), and take it
				rxpenddata=rxDataE; rxpendhat=hatbyte;
				rxpend=1;
				state=READ;
			end
			else if (ext_data_ready && !arm_wait) begin // can read out (once armed: until then it's the last event)
				SendCount= 0;
				evsum=0;
				timeoutcounter=0; // the readout gets its own timeout, however late in the wait the trigger came
				ramsettle=0; // the read address is set just below
				rdaddress_slow = wraddress_triggerpoint - triggerpoint;// - 1;
				rdadtwo_slow = rdaddress_slow;
				thecounterbit=thecounter[clockbitstowait];
				thecounterbitlockin=thecounter[0];
				if (lockinnumtoshift>0) begin
					lockinresult1=0;
					lockinresult2=0;
					chan2mean=0;
					chan3mean=0;
					calcmeans=0;
					lockinacc=0;
					lockinstart=rdaddress_slow;
					lockinbits = (nsmp==0) ? ram_width : floorlog2(nsmp);
					lockinN = 1; lockinN = lockinN << lockinbits;
					lockin_reading=1; // (the RAMs' read clock and address switch to these: ramsettle gives them time)
					state=LOCKIN1;
				end
				else begin
					if (do_usb) begin
						if (do_fast_usb) begin
							if (checkfastusbwriting) begin
								do_usb<=0;
								state=WRITE_EXT1;
							end
							else state=WRITE_USBFAST_EXT1;
						end
						else state=WRITE_USB_EXT1;
					end
					else state=WRITE_EXT1;
				end
			end
			if ( timeoutcounter > 100000000 ) begin
				state=READ;//timeout!
				//ioCountToSend = 1;
				//data[0] = 8'hfb;//send message indicating timeout
				//state=WRITE1;
			end
		end
		LOCKIN1: begin
			rden = 1;
			timeoutcounter=timeoutcounter+1;
			if ( (thecounter[0]!=thecounterbitlockin) && ramsettle==RAM_SETTLE ) begin // a sample every 4 clocks (and the first sample has come out of the RAM)
			lockinacc=0;
			case(SendCount[ram_width+1:ram_width]) // we go through the samples 4 times
				0: begin
					// first time through we calculate the means
					chan2mean = chan2mean + ram_output3;
					chan3mean = chan3mean + ram_output4;
				end
				1: begin
					// next time through we calculate c2 * offset c3 (rdadtwo is shifted below)
					if (SendCount[ram_width-1:0]>lockinnumtoshift && SendCount[ram_width-1:0]<(lockinN-lockinnumtoshift)) begin
						lockind2 = {1'b0,ram_output3} - {1'b0,chan2mean[7:0]}; lockind3 = {1'b0,ram_output4} - {1'b0,chan3mean[7:0]};
						lockinacc=1; // into lockinresult2: the vector of channel 2 * shifted channel 3
					end
				end
				2: begin
					// next time through we calculate c2*c3
					if (SendCount[ram_width-1:0]>lockinnumtoshift && SendCount[ram_width-1:0]<(lockinN-lockinnumtoshift)) begin
						lockind2 = {1'b0,ram_output3} - {1'b0,chan2mean[7:0]}; lockind3 = {1'b0,ram_output4} - {1'b0,chan3mean[7:0]}; // (the means are < 256 now)
						lockinacc=2; // into lockinresult1: the vector of channel 2 * channel 3
					end
				end
				3: begin
						
				end
			endcase
			if (SendCount[ram_width-1:0]==lockinN-1) begin // the last sample of this time through: back to the event's start
				if (SendCount[ram_width+1:ram_width]==0) calcmeans=1; // (the means are divided in LOCKIN2)
				SendCount[ram_width-1:0]=0;
				SendCount[ram_width+1:ram_width]=SendCount[ram_width+1:ram_width]+1'b1;
				rdaddress_slow = lockinstart;
			end
			else begin
				SendCount = SendCount + 1;
				rdaddress_slow = rdaddress_slow + 1;
			end
			if (SendCount[ram_width+1:ram_width]==1) rdadtwo_slow=rdaddress_slow-lockinnumtoshift;
			else rdadtwo_slow=rdaddress_slow;
			state=LOCKIN2;
			end // the counter
		end
		LOCKIN2: begin
			lockinprod = lockind2*lockind3;
			if (calcmeans) begin // do this just once - divide by the number of samples to get the average
				calcmeans=0;
				chan2mean = (chan2mean >> lockinbits) & 21'hff; // (a mean is < 256: only those 8 bits of the shift are made)
				chan3mean = (chan3mean >> lockinbits) & 21'hff;
			end
			state=LOCKIN3;
		end
		LOCKIN3: begin
			timeoutcounter=timeoutcounter+1;
			if (lockinacc==1) lockinresult2 = lockinresult2 + lockinprod;
			else if (lockinacc==2) lockinresult1 = lockinresult1 + lockinprod;
			lockinacc=0;
			if ( (thecounter[0]==thecounterbitlockin) ) begin
			if(SendCount[ram_width+1:0]==0) begin // we're done
				ioCount = 0;
				SendCount = 0; // have to reset that top bit
				lockinsum = 0;
				state=LOCKINWRITE1;
			end
			else begin
				state=LOCKIN1;
			end
			end // the counter
			if ( timeoutcounter > 100000000 ) begin rden=0; state=READ; end // (it takes about 3 ms)
		end
		LOCKINWRITE1: begin
       if (!txBusyE) begin
          if (ioCount==0) txData = lockinresult1[7+8*0:0+8*0];
          else if (ioCount==1) txData = lockinresult1[7+8*1:0+8*1];
          else if (ioCount==2) txData = lockinresult1[7+8*2:0+8*2];
          else if (ioCount==3) txData = lockinresult1[7+8*3:0+8*3];
          else if (ioCount==4) txData = lockinresult2[7+8*0:0+8*0];
          else if (ioCount==5) txData = lockinresult2[7+8*1:0+8*1];
          else if (ioCount==6) txData = lockinresult2[7+8*2:0+8*2];
          else if (ioCount==7) txData = lockinresult2[7+8*3:0+8*3];			 
			 else if (ioCount==8) txData = chan2mean[7+8*0:0+8*0];
          else if (ioCount==9) txData = chan2mean[7+8*1:0+8*1];
          else if (ioCount==10) txData = {3'b0,chan2mean[20:16]};
          else if (ioCount==11) txData = 0;
			 else if (ioCount==12) txData = chan3mean[7+8*0:0+8*0];
          else if (ioCount==13) txData = chan3mean[7+8*1:0+8*1];
          else if (ioCount==14) txData = {3'b0,chan3mean[20:16]};
          else if (ioCount==15) txData = 0;
          else if (ioCount==16) txData = lockinsum[7:0]; // (with 153: the 16-bit sum of the 16 bytes, low byte first)
          else if (ioCount==17) txData = lockinsum[15:8];
			 else txData = 0;
          if (ioCount<16) lockinsum = lockinsum + txData;
          txStartR = 1;
          state = LOCKINWRITE2;
        end
      end
      LOCKINWRITE2: begin
        txStartR = 0;
        if (ioCount < numlockinbytes-1+(sendcrc ? 2 : 0)) begin
          ioCount = ioCount + 1;
          state = LOCKINWRITE1;
        end
		  else begin
				lockin_reading=0; // (back to the fast USB2 writer's read clock and address, if it is on)
				rdaddress_slow = wraddress_triggerpoint - triggerpoint;// - 1;
				rdadtwo_slow = rdaddress_slow;
				ramsettle=0;
				thecounterbit=thecounter[clockbitstowait];
				if (do_usb) begin
					if (do_fast_usb) begin
						state=WRITE_USBFAST_EXT1;
					end
					else state=WRITE_USB_EXT1;
				end
				else state=WRITE_EXT1;
        end
      end
		WRITE_EXT1: begin
			timeoutcounter=timeoutcounter+1;
			rden = 1;
			//rotate through the outputs
			case(SendCount[ram_width+2:ram_width])
			0: txbyte=ram_output1;
			1: txbyte=ram_output2;
			2: txbyte=ram_output3;
			3: txbyte=ram_output4;
			4: txbyte=digital_buffer1; // the digital logic analyzer buffer
			endcase
			txData=txbyte;
			if( (!txBusyE) && (thecounter[clockbitstowait]!=thecounterbit) && ramsettle==RAM_SETTLE) begin // wait a few clock cycles
				txStartR= 1;
				evsum = evsum + txbyte; // the byte the UART latches on the next clock (txData=txbyte above)
				serialdelaycounter=serialdelaycounter+1;
				SendCount = SendCount + (2**sendincrement);
				rdaddress_slow = rdaddress_slow + (2**sendincrement);
				rdadtwo_slow = rdaddress_slow;
				if (nsmp>0 && SendCount[ram_width-1:0]>=nsmp) begin
					SendCount[ram_width-1:0]=0;
					SendCount[ram_width+2:ram_width] = (SendCount[ram_width+2:ram_width] + 1);
					rdaddress_slow = wraddress_triggerpoint - triggerpoint;// - 1;
					rdadtwo_slow = rdaddress_slow;
				end
				state=WRITE_EXT2;
			end
			if ( timeoutcounter > 100000000 ) begin
				rden = 0;
				state=READ;//timeout!
			end
		end
		WRITE_EXT2: begin
			txStartR= 0; // one clock is enough for the UART; held for 2^clockbitstowait clocks (125 with 9+ is longer than a
			             // byte takes to send) the UART saw it still high when done, and sent the byte again
			if( thecounter[clockbitstowait]==thecounterbit ) begin
				if(SendCount[ram_width+2:ram_width]==blockstosend) begin // it's 5 (or more) blocks including the logic analyzer info
					if (!checkfastusbwriting) begin
						rden = 0;
						if (sendcrc) begin
							// requested with 153: append the 16-bit sum of the event bytes, low byte first
							data[0]=evsum[7:0];
							data[1]=evsum[15:8];
							ioCount=0;
							ioCountToSend=2;
							rearmaftercrc=autorearm; // re-prime only once the checksum is out (see WRITE2)
							state=WRITE1;
						end
						else begin
							if (autorearm) begin
								//tell them all to prime the trigger
								get_ext_data_r=1;
							end
							state=READ;
						end
					end
					else begin
						do_usb<=1;
						state=WRITE_USBFAST_EXT1;
					end
				end
				else begin					
					if(serialdelaycounter==0 && serialdelaytimer<serialdelaytimerwait) begin // every 32 bytes, 50000 is 1 ms
						serialdelaytimer=serialdelaytimer+1;
					end
					else begin
						// (at the address width, so it wraps with the sample memory: before v33 it was done in 32 bits, and the
						// columns past the end of the memory weren't updated when the trigger was near it)
						screenoffset = rdaddress_slow - wraddress_triggerpoint + 7'd64;
						if ( screenoffset<128 && (!SendCount[ram_width+2]) ) begin //update display // ignore logic analyzer info
							if (SendCount[ram_width+1:ram_width]==chanforscreen) begin // draw it (from the most significant 6 bits)
								scrcol=screenoffset[6:0]; scrh=(63-txData[7:2]); scrreq=~scrreq; // (bytes go out at least 7 us apart: screenwriter needs 9 clocks)
							end
							screenwren = 1;
						end
						serialdelaytimer=0;
						state=WRITE_EXT1;
					end
				end
			end
		end
		
		WRITE_USB_EXT1: begin
			//debug2<=1;
			rden = 1;
			if (usb_txe_not_busy && !hs_active) begin // (and the hat link isn't reading a command or sending a reply)
				usbwaitcounter = 0;
				thecounterbit=thecounter[clockbitstowait];
				usb2counter<=0;
				state=WRITE_USB_EXT2;
			end
			else if (usbwaitcounter >= USB_WAIT_TIMEOUT) begin
				// The hat never became ready (none attached, or not being read): give up on
				// this event and go back to accepting commands, rather than hanging forever.
				usbwaitcounter = 0;
				rden = 0;
				state=READ;
			end
			else usbwaitcounter = usbwaitcounter + 1;
		end
		WRITE_USB_EXT2: begin
			//debug2<=0;
			usb2counter<=usb2counter+1;
			//rotate through the outputs
			case(SendCount[ram_width+2:ram_width])
				0: usb_dataio_slow<=ram_output1;
				1: usb_dataio_slow<=ram_output2;
				2: usb_dataio_slow<=ram_output3;
				3: usb_dataio_slow<=ram_output4;
				4: usb_dataio_slow<=digital_buffer1; // the digital logic analyzer buffer
			endcase
			if( (usb2counter>clockbitstowait) && (thecounter[clockbitstowait]!=thecounterbit) && ramsettle==RAM_SETTLE) begin // wait a few clock cycles (usb2counter was set to 0 in last state)
				SendCount = SendCount + (2**sendincrement);
				rdaddress_slow = rdaddress_slow + (2**sendincrement);
				rdadtwo_slow = rdaddress_slow;
				if (nsmp>0 && SendCount[ram_width-1:0]>=nsmp) begin
					SendCount[ram_width-1:0]=0;
					SendCount[ram_width+2:ram_width] = (SendCount[ram_width+2:ram_width] + 1);
					rdaddress_slow = wraddress_triggerpoint - triggerpoint;// - 1;
					rdadtwo_slow = rdaddress_slow;
				end
				state=WRITE_USB_EXT3;
			end
		end
		WRITE_USB_EXT3: begin
			usb_wr_slow<= 0;
			usb2counter<=0;
			state=WRITE_USB_EXT4;
		end
		WRITE_USB_EXT4: begin
			usb2counter=usb2counter+1;
			if( (usb2counter>clockbitstowait) && (thecounter[clockbitstowait]==thecounterbit) ) begin // wait a few clock cycles (usb2counter was set to 0 in last state)
				usb_wr_slow<= 1;	
				if(SendCount[ram_width+2:ram_width]==blockstosend) begin // it's 5 (or more) blocks including the logic analyzer info
					rden = 0;
					usb2counter = 0; // (times SIWU# in WRITE_USB_EXT5)
					if (autorearm) begin
						//tell them all to prime the trigger
						get_ext_data_r=1;
					end
					state=WRITE_USB_EXT5;
				end
				else begin
					usb2counter=0;
					state=WRITE_USB_EXT1;
				end
			end
		end
		WRITE_USB_EXT5: begin
			usb_siwu_slow=0;//this sends out the data to the PC immediately, without waiting for the latency timer (16 ms by default!)
			usb2counter<=usb2counter+1;
			if( (usb2counter>13) ) begin // SIWU# low for 14 clocks, 280 ns (the FT232H needs 250 ns: see siwu60)
				state=READ;
				usb_siwu_slow=1;
			end
		end

		// The slow ADC RAM (ram1) registers writesamp, adctestout and writeadc on the clock after they are set, so the
		// address only moves on after that clock (in WAIT_ADC1, and for the last sample in WRITE_BYTE1): sample k is
		// stored at address k, and the readout starts with sample 0.
		WAIT_ADC1: begin
			newcomdata<=0; //set this back, to just send out data once
			if (writeadc) writesamp<=writesamp+1'b1; // the previous sample has just been stored
			writeadc<=0;
			getadcdata<=1;
			//if (adcready) begin
				state=WAIT_ADC2;
			//end
		end
		WAIT_ADC2: begin
			timeoutcounter=timeoutcounter+1;
			if (timeoutcounter>12500000) state=READ; // no sample from the slow ADC for 0.25 s: give up (it takes microseconds)
			else if (adcvalid) begin
				timeoutcounter=0;
				adctestout<=adcdata;
				writeadc<=1;
				getadcdata<=0;
				if (writesamp>=(nsamp-1)) begin
					writebyte<=0;
					thecounterbit=thecounter[clockbitstowait];
					state=WRITE_BYTE1;
				end
				else state=WAIT_ADC1;
			end
		end
		WRITE_BYTE1: begin
			newcomdata<=0; //set this back, to just send out data once
			if (writeadc) begin // the last sample has just been stored: read out from the start
				writesamp<=0;
				ramsettle=0;
			end
			writeadc<=0;
			if(!txBusyE && (thecounter[clockbitstowait]!=thecounterbit) && ramsettle==RAM_SETTLE) begin // (and the RAM shows the sample at writesamp)
				if (writebyte) txData=adcramdata[11:8];
				else txData=adcramdata[7:0];
				txStartR=1;
				serialdelaycounter=serialdelaycounter+1;
				state=WRITE_BYTE2;
			end
		end
		WRITE_BYTE2: begin
			txStartR=0;
			if(serialdelaycounter==0 && serialdelaytimer<serialdelaytimerwait) begin // every 32 bytes, 50000 is 1 ms
				serialdelaytimer=serialdelaytimer+1;
			end
			else begin
				serialdelaytimer=0;
				if (writebyte && writesamp>=(nsamp-1)) state=READ; // both bytes of the last sample sent
				else begin
					if (writebyte) begin writesamp=writesamp+1'b1; ramsettle=0; end
					writebyte = ~writebyte;
					state=WRITE_BYTE1;
				end
			end
		end
		
		//just writng out some data bytes over serial
		WRITE1: begin
       newcomdata<=0; //set this back, to just send out data once
       if (!txBusyE) begin
          txData = data[ioCount];
          txStartR = 1;
          state = WRITE2;
        end
      end
      WRITE2: begin
        txStartR = 0;
        if (ioCount < ioCountToSend-1) begin
          ioCount = ioCount + 1;
          state = WRITE1;
        end else begin
          if (rearmaftercrc) begin
            //tell them all to prime the trigger (autorearm, deferred until the event checksum was sent)
            get_ext_data_r=1;
            rearmaftercrc=0;
          end
          state = READ;
        end
      end
		
		// 157: the settings, 24 bytes, then their 16-bit sum (low byte first). (A garbled or lost command byte can change
		// a setting without the host knowing: a toggle flips, or an argument is taken as a command.)
		SETTINGS1: begin
			if (!txBusyE) begin
				case (ioCount)
					0: txData = myid;
					1: txData = trigthresh;
					2: txData = trigthreshtwo;
					3: txData = {trigchannels, triggertype};
					4: txData = triggertot[7:0];
					5: txData = triggertot[ram_width:8];
					6: txData = triggerpoint[7:0];
					7: txData = triggerpoint[ram_width-1:8];
					8: txData = nsmp[7:0];
					9: txData = nsmp[ram_width-1:8];
					10: txData = downsample;
					11: txData = {sendincrement, 1'b0, blockstosend};
					12: txData = clockbitstowait;
					13: txData = serialdelayarg[7:0];
					14: txData = serialdelayarg[9:8];
					15: txData = {highres, use_ext_trig, noselftrig, autorearm, do_usb, do_fast_usb, checkfastusbwriting, rollingtrigger};
					16: txData = {gainsw, oversamp};
					17: txData = lockinnumtoshift[7:0];
					18: txData = lockinnumtoshift[15:8];
					19: txData = {ext_trig_delay, allowsamechancoin, nselftrigcoincidentreq};
					20: txData = selftrigtempholdtime;
					21: txData = chanforscreen;
					22: txData = {imthelast, outputclk, master_clock, clkwatch_test, nsamp[10:8]};
					23: txData = nsamp[7:0];
					24: txData = evsum[7:0];
					25: txData = evsum[15:8];
					default: txData = 0;
				endcase
				if (ioCount<24) evsum = evsum + txData;
				txStartR = 1;
				state = SETTINGS2;
			end
		end
		SETTINGS2: begin
			txStartR = 0;
			if (ioCount<25) begin
				ioCount = ioCount + 1;
				state = SETTINGS1;
			end
			else state = READ;
		end

		 //writing out over fast usb2
		 // A request to the writer (in usb_clk60) is a toggle of usbreq; the writer toggles usback when it has sent the
		 // event, so the request is done when usback (synchronized) equals usbreq again. Neither side has to catch the
		 // other's pulse, and nothing crosses unsynchronized (before v33 they were pulses of about 3 clocks, used
		 // straight in the other clock's state machine).
		 WRITE_USBFAST_EXT1: begin
			rden=1;
			usbwaitcounter = 0;
			// (if the last request is still outstanding, i.e. it timed out with the writer stalled, this event goes out
			// with it: the writer reads the RAMs as it sends)
			if (usback_s[1]==usbreq) usbreq=~usbreq;
			state=WRITE_USBFAST_EXT2;
		 end
		 WRITE_USBFAST_EXT2: begin
			if (usback_s[1]==usbreq) begin
				rden=0;
				state=READ;
			end
			else if (usbwaitcounter >= USB_WAIT_TIMEOUT) begin
				// The fast-USB writer (clocked by the hat's 60 MHz clock) never finished: no hat,
				// or not being read. Give up on this event and go back to accepting commands.
				usbwaitcounter = 0;
				rden=0;
				state=READ;
			end
			else usbwaitcounter = usbwaitcounter + 1;
		 end
		
    endcase
    if (pll_lost) begin // (see pll_locked_s)
      state=READ;
      SPIsend=0; spiphase=0;
    end
    // (for the hat link: this block's assignments to these are blocking, so it gets them as they are set)
    hat_txreq_r <= txStartR && fromhat;
    hat_txdata_r <= txData;
    slowev <= (state==WRITE_USB_EXT1 || state==WRITE_USB_EXT2 || state==WRITE_USB_EXT3 || state==WRITE_USB_EXT4 || state==WRITE_USB_EXT5);
	 
  end

//for debugging
assign debug1=usbreq;//state[0];
assign debug2=usback;//state[1];
assign debug3=(usb2state[0]);
assign debug4=(usb2state[1]);

//for fast usb2
reg usbreq=0; // (clk) toggled to ask the writer to send an event
reg usback=0; // (usb_clk60) toggled by the writer when it has sent it
reg [1:0] usback_s=0; // usback synchronized to clk
reg [1:0] usbreq_s=0; // usbreq synchronized to usb_clk60
reg do_fast_usb=0;
reg[3:0] usbdonecounterfast=0;
reg [ram_width:0] SendCount_fast=0;
reg[3:0] usb2state;
localparam USBFAST_IDLE=0, USBFAST_BUSY=1, USBFAST_WRITE=2, USBFAST_DONE=3,
  USBFAST_TX0=4, USBFAST_TX1=5, USBFAST_RD1=6, USBFAST_RD2=7, USBFAST_RD3=8, USBFAST_RD4=9, USBFAST_RD5=10, USBFAST_RD6=11;
// (the hat link's byte transfers in fast mode, see the hat link below)
reg [1:0] tx60req_s=0, rx60ack_s=0; // (synchronized to usb_clk60)
reg [7:0] tx60byte=0; // (clk) a reply byte for the hat, stable while tx60req!=tx60ack
reg [7:0] rx60byte=0; // a command byte from the hat, stable while rx60tgl!=rx60ack
reg [20:0] tx60to=0;
// SIWU# (Send Immediate) flushes the hat's buffer to the PC. The FT232H needs it low for 250 ns, and only once writing
// has stopped (docs/USB2 FT232H.pdf, 4.12): a byte written while it is low can be lost (4 reply bytes in 204 million
// were, with 3 clocks and a write allowed meanwhile, before v36). siwu60 counts down after a reply byte: SIWU# is low
// for its last 16 clocks (267 ns), after 64 idle ones, and nothing is written (or read) meanwhile.
reg [6:0] siwu60=0;
wire siwu60low = (siwu60!=0 && siwu60<=7'd16);
reg drive60=1, rd60=1, oe60=1; // the data pins driven, RD#, OE#
reg [1:0] c60div=0; // (its bit 1 shows the hat link that this clock runs)
// hatsync (clk) in usb_clk60: the pins are this writer's (see the hat link). Cleared at once when hatsync goes low, so
// that when the hat's clock starts again after a stop these don't hold a stale 1: transfers only start two of its
// clocks after the pins are switched over, and the writer waits in IDLE until then.
reg [1:0] hatsync60=0;
always @(posedge usb_clk60 or negedge hatsync) if (!hatsync) hatsync60 <= 2'b00; else hatsync60 <= {hatsync60[0], 1'b1};
// The RAMs' read port: the fast USB2 writer's clock and address while it is on, except while the lock-in reads them
// (it read one stale address then, so its sums were wrong).
wire readfast = do_usb && do_fast_usb && !lockin_reading;
assign rdaddress = (readfast ? rdaddress_fast : rdaddress_slow);
assign rdadtwo = (readfast ? rdaddress_fast : rdadtwo_slow);
assign clk_rd = (readfast ? usb_clk60 : clk);
reg [ram_width:0] nsmp2 = 0; // for timing
reg [2:0] SendCount_fast_chan=0;
localparam fastusbpadding=3;
always @(posedge usb_clk60) begin
	usbreq_s <= {usbreq_s[0], usbreq};
	tx60req_s <= {tx60req_s[0], tx60req}; rx60ack_s <= {rx60ack_s[0], rx60ack};
	c60div <= c60div + 1'b1;
	case (usb2state)
		USBFAST_IDLE: begin
			usb_wr_fast<=1;
			usb_siwu_fast <= !siwu60low; // (flushes a reply's bytes to the PC: see USBFAST_TX1)
			if (siwu60!=0) siwu60<=siwu60-1'b1;
			if (nsmp>0) nsmp2<=nsmp+fastusbpadding;
			else nsmp2<=(2**ram_width)+fastusbpadding;
			SendCount_fast<=nsmp2-1;
			SendCount_fast_chan<=0;
			rdaddress_fast = wraddress_triggerpoint - triggerpoint - 2*(2**sendincrement);
			usbdonecounterfast<=0;
			if (!hatsync60[1]) ; // (the pins aren't this writer's yet)
			else if (siwu60low) ; // (a flush in progress: no transfer until SIWU# is high again)
			else if (usbreq_s[1]!=usback) begin // a request
				usb2state<=USBFAST_BUSY;
			end
			else if (tx60req_s[1]!=tx60ack) usb2state<=USBFAST_TX0; // a reply byte from the hat link
			else if (!usb_rxf && rx60tgl==rx60ack_s[1]) begin // a command byte from the PC, and the hat link took the last one
				drive60<=0; // (let go of the data pins: the hat drives them once it sees OE# low)
				usb2state<=USBFAST_RD1;
			end
		end
		USBFAST_BUSY: begin
			if (!usb_txe_busy) begin
				rdaddress_fast = rdaddress_fast + (2**sendincrement);
				if (usbdonecounterfast>1) begin //need time to get data from the rdaddress of the dp_ram!
					usb_wr_fast<=0;					
					usb2state<=USBFAST_WRITE;
					usbdonecounterfast<=0;
				end
				else usbdonecounterfast<=usbdonecounterfast+1;
			end
		end
		USBFAST_WRITE: begin
			if (!usb_txe_busy) begin
				if(SendCount_fast_chan==blockstosend) begin // it's 5 (or more) blocks including the logic analyzer info
					usb_wr_fast<=1;
					usback<=~usback; // done
					usb_siwu_fast<=0;//this sends out the data to the PC immediately, without waiting for the latency timer (16 ms by default!)
					usb2state<=USBFAST_DONE;
				end
				else if (SendCount_fast==0) begin
					usb_wr_fast<=0;
					SendCount_fast <= nsmp2;
					SendCount_fast_chan <= SendCount_fast_chan + 1;
					rdaddress_fast = wraddress_triggerpoint - triggerpoint;
				end
				else begin
					usb_wr_fast<=0;
					SendCount_fast <= SendCount_fast - (2**sendincrement);
					rdaddress_fast = rdaddress_fast + (2**sendincrement);
				end
			end
			else begin
				usb_wr_fast<=1;
				usb2state<=USBFAST_BUSY;
				rdaddress_fast = rdaddress_fast - 3*(2**sendincrement);
			end
		end
		USBFAST_DONE: begin
			if (usbdonecounterfast==4'd14) usb2state<=USBFAST_IDLE; // (holds SIWU# low for 16 clocks, 267 ns: see siwu60)
			else usbdonecounterfast<=usbdonecounterfast+1;
		end
		// A reply byte (tx60byte): on the pins with WR# high, then WR# low until the hat takes it (TXE# low at the same
		// clock edge, as in USBFAST_WRITE). SIWU# then sends it to the PC about 1 us after the reply's last byte.
		USBFAST_TX0: begin
			usb_wr_fast<=0; tx60to<=0;
			usb2state<=USBFAST_TX1;
		end
		USBFAST_TX1: begin
			if (!usb_txe_busy || tx60to[20]) begin // taken (or the PC hasn't read the hat for 17 ms: dropped)
				usb_wr_fast<=1;
				tx60ack<=~tx60ack;
				siwu60<=7'd80;
				usb2state<=USBFAST_IDLE;
			end
			else tx60to<=tx60to+1'b1;
		end
		// A command byte (docs/USB2 FT232H.pdf, 4.4.1): the pins let go (in IDLE), OE# low a clock later, and the byte
		// taken two clocks after that: the hat drives it from 9 ns after OE# low until the clock after it sees RD# low.
		// RD# is low for one clock edge, at which the hat moves on to its next byte; then OE# high, and the pins driven
		// again a clock later.
		USBFAST_RD1: begin oe60<=0; usb2state<=USBFAST_RD2; end
		USBFAST_RD2: usb2state<=USBFAST_RD3;
		USBFAST_RD3: begin rx60byte<=usb_dataio; rd60<=0; usb2state<=USBFAST_RD4; end
		USBFAST_RD4: begin rd60<=1; oe60<=1; rx60tgl<=~rx60tgl; usb2state<=USBFAST_RD5; end
		USBFAST_RD5: usb2state<=USBFAST_RD6;
		USBFAST_RD6: begin drive60<=1; usb2state<=USBFAST_IDLE; end
		default: begin usb_wr_fast<=1; rd60<=1; oe60<=1; drive60<=1; usb2state<=USBFAST_IDLE; end
	endcase
	case(SendCount_fast_chan) //rotate through the outputs
		0: usb_dataio_fast=ram_output1;
		1: usb_dataio_fast=ram_output2;
		2: usb_dataio_fast=ram_output3;
		3: usb_dataio_fast=ram_output4;
		4: usb_dataio_fast=digital_buffer1; // the digital logic analyzer buffer
	endcase
	if (usb2state==USBFAST_TX0 || usb2state==USBFAST_TX1) usb_dataio_fast=tx60byte; // (a reply byte)
end

// The USB2 hat as a command link (firmware 35). The host can send commands to the hat as it would to the serial
// port: they are taken like serial bytes (hatbyte, in the main block), and each reply goes back the way its command
// came (fromhat). So a board with a hat needs no serial cable (the hat can power it too). The hat holds the host's
// bytes until they're read, so none are lost while the board is busy; one at a time waits in hat_rxdata. The hat's
// clock shows which of its modes it is in: it only runs in the synchronous FIFO mode (fast USB2), and then the fast
// writer (above, in usb_clk60) reads and writes the bytes. Otherwise (the asynchronous FIFO mode, which the PC's
// serial port driver uses: slow USB2) this block does, with RD# and WR# (docs/USB2 FT232H.pdf, 4.5).
reg [2:0] c60s=0;
reg [6:0] c60idle=7'h7f;
localparam HS_IDLE=4'd0, HS_R1=4'd1, HS_R2=4'd2, HS_R3=4'd3, HS_R4=4'd4, HS_R5=4'd5, HS_W1=4'd6, HS_W2=4'd7, HS_W3=4'd8,
  HS_W4=4'd9, HS_SIWU=4'd10;
reg [3:0] hs_st=HS_IDLE; // (slow mode)
reg hs_rdbus=0; // the data pins let go, for the hat to drive
reg hs_owns=0; // the data pins carry hs_dout
reg hs_rd=1, hs_wr=1, hs_siwu=1;
reg [7:0] hs_dout=0;
reg [3:0] hs_cnt=0;
reg [4:0] hs_idle=0;
reg hs_sent=0; // a reply byte went to the hat since the last SIWU#
reg [21:0] hs_to=0;
reg rxf_s0=1, rxf_s=1; // RXF#, synchronized
reg [2:0] hs_rxflow=0; // clocks RXF# has been low (a byte is only read after 7: by then a clock from the hat would have
                       // shown, so a byte the PC sent just after putting it in its synchronous mode isn't read the slow way)
always @(posedge clk) begin
	c60s <= {c60s[1:0], c60div[1]};
	if (c60s[2]!=c60s[1]) c60idle<=0;
	else if (!c60idle[6]) c60idle<=c60idle+1'b1;
	hatsync <= !c60idle[6];
	rxf_s0 <= usb_rxf; rxf_s <= rxf_s0;
	if (rxf_s) hs_rxflow<=0; else if (hs_rxflow!=3'd7) hs_rxflow<=hs_rxflow+1'b1;
	tx60ack_s <= {tx60ack_s[0], tx60ack}; rx60tgl_s <= {rx60tgl_s[0], rx60tgl};
	if (hat_take_tgl!=hat_take_seen) begin hat_take_seen<=hat_take_tgl; hat_rxvalid<=0; end // (taken by the main block)
	if (hat_txreq_r) begin hat_txbyte<=hat_txdata_r; hat_txpend<=1; hs_to<=0; end // (it waits for !hat_txbusy before the next)
	if (hatsync) begin // fast mode: the bytes go through the fast writer
		hs_st<=HS_IDLE; hs_active<=0; hs_rdbus<=0; hs_owns<=0; hs_rd<=1; hs_wr<=1; hs_siwu<=1; hs_sent<=0; hs_cnt<=0;
		if (hat_txpend && tx60req==tx60ack_s[1]) begin tx60byte<=hat_txbyte; tx60req<=~tx60req; hat_txpend<=0; end
		if (rx60tgl_s[1]!=rx60ack && !hat_rxvalid) begin hat_rxdata<=rx60byte; hat_rxvalid<=1; rx60ack<=rx60tgl_s[1]; end
	end
	else begin
		tx60req<=tx60ack_s[1]; rx60ack<=rx60tgl_s[1]; // (nothing goes through the fast writer without its clock)
		case (hs_st)
		HS_IDLE: begin
			hs_rd<=1; hs_wr<=1; hs_siwu<=1; hs_owns<=0; hs_rdbus<=0; hs_active<=0;
			if (hat_txpend || !hs_sent) hs_idle<=0; else if (hs_idle!=5'd31) hs_idle<=hs_idle+1'b1;
			if (hs_cnt!=0) hs_cnt<=hs_cnt-1'b1; // (after a transfer: RXF# and TXE# through their synchronizers aren't current yet)
			else if (slowev) ; // (an event is going out over slow USB2: its writer has the pins)
			else if (!c60idle[6]) ; // (the hat's clock has just started: the PC has put it in its synchronous mode)
			else if (hat_txpend) begin
				if (usb_txe_not_busy) begin hs_dout<=hat_txbyte; hs_owns<=1; hs_active<=1; hs_st<=HS_W1; end
				else if (hs_to[21]) hat_txpend<=0; // (the PC hasn't read the hat for 42 ms: dropped)
				else hs_to<=hs_to+1'b1;
			end
			else if (hs_rxflow==3'd7 && !hat_rxvalid) begin hs_rdbus<=1; hs_active<=1; hs_st<=HS_R1; end
			else if (hs_idle==5'd31) begin hs_siwu<=0; hs_cnt<=4'd13; hs_st<=HS_SIWU; end // (sends the reply to the PC now: SIWU# low for 14 clocks, 280 ns)
		end
		// a command byte: RD# low for 3 clocks (30 ns or more), the byte taken at the end (it is on the pins 14 ns after
		// RD# low), and the pins driven again a clock after RD# goes high
		HS_R1: begin hs_rd<=0; hs_st<=HS_R2; end
		HS_R2: hs_st<=HS_R3;
		HS_R3: hs_st<=HS_R4;
		HS_R4: begin hat_rxdata<=usb_dataio; hat_rxvalid<=1; hs_rd<=1; hs_st<=HS_R5; end
		HS_R5: begin hs_rdbus<=0; hs_cnt<=4'd4; hs_st<=HS_IDLE; end // (RXF# is high for 49 ns or more after RD# goes high)
		// a reply byte: on the pins a clock before WR# goes low (5 ns or more), WR# low for 2 clocks (30 ns or more), and
		// held for a clock after it goes high (5 ns or more)
		HS_W1: begin hs_wr<=0; hs_st<=HS_W2; end
		HS_W2: hs_st<=HS_W3;
		HS_W3: begin hs_wr<=1; hs_st<=HS_W4; end
		HS_W4: begin hat_txpend<=0; hs_sent<=1; hs_cnt<=4'd3; hs_st<=HS_IDLE; end
		HS_SIWU: begin
			if (hs_cnt!=0) hs_cnt<=hs_cnt-1'b1;
			else begin hs_siwu<=1; hs_sent<=0; hs_st<=HS_IDLE; end
		end
		default: hs_st<=HS_IDLE;
		endcase
	end
end
// The hat's pins. Data bits 3-7 also drive the OLED (from displayin) while the hat isn't using them: while USB2 is
// off, the hat's clock doesn't run, and the hat link isn't reading or writing (the schematic had this mux, on do_usb).
wire [7:0] hat_slowout = hs_owns ? hs_dout : usb_dataio_slow;
wire [7:0] hat_slowpins = {(do_usb || hs_active) ? hat_slowout[7:3] : displayin, hat_slowout[2:0]};
wire hat_drive = hatsync ? drive60 : !hs_rdbus;
assign usb_dataio = hat_drive ? (hatsync ? usb_dataio_fast : hat_slowpins) : 8'bz;
assign usb_wr = hatsync ? usb_wr_fast : (usb_wr_slow & hs_wr);
assign usb_siwu = hatsync ? usb_siwu_fast : (usb_siwu_slow & hs_siwu);
assign usb_rd = hatsync ? rd60 : hs_rd;
assign usb_oe = hatsync ? oe60 : 1'b1;
  
  //I2C, from https://eewiki.net/pages/viewpage.action?pageId=10125324
  // Requests come from the main always block through i2cgo (with i2c_addr, i2cdata etc. set, and left alone until
  // this is back in READ). i2c_master drops busy for one SCL period between the bytes of a transaction too, so a new
  // transaction only starts once busy has been low for I2C_QUIET clocks, i.e. the last one has really finished.
  // I2C_TIMEOUT: give up on a transaction (or on waiting for one to finish) that takes over 21 ms.
  localparam I2C_QUIET = 10'd600; // > 4 SCL periods at 400 kHz
  reg [9:0] i2cquiet=0;
  reg [19:0] i2ctimer=0;
  always @(posedge clk) begin
   if (i2c_busy) i2cquiet=0;
   else if (i2cquiet!=I2C_QUIET) i2cquiet=i2cquiet+1;
   if (i2cstate==READ) i2ctimer=0;
   else i2ctimer=i2ctimer+1;
   if (i2ctimer==20'hfffff || pll_lost) begin
		i2c_ena=0;
		i2cstate=READ; // (gave up, or the PLL is not locked)
   end
   else case (i2cstate)
		READ: begin
			i2c_ena<=0;
			if (i2cgo) begin
				i2cstate=I2CWAIT;
			end
		end
		I2CWAIT: begin
			if (i2cquiet==I2C_QUIET) begin
				//i2c_addr set elsewhere first
				i2c_rw=0;
				//i2c_datacounttosend set elsewhere first
				i2c_datawr = i2cdata[0];
				i2c_datacount=1;
				i2cstate=I2CSEND1;
			end
		end
		I2CSEND1: begin
			i2c_ena = 1;
			if (i2c_datacount >= i2c_datacounttosend) begin
				i2cstate=READ; //sets i2c_ena back to 0
			end
			else if (i2c_busy) begin
				i2c_datawr = i2cdata[i2c_datacount];
				if (i2cdoread) begin
					i2c_rw=1; // set to read for second byte 
				end
				i2cstate=I2CSEND2;
			end
		end
		I2CSEND2: begin
			if (~i2c_busy) begin
				//i2c_ackerror
				i2c_datacount = i2c_datacount+1;
				i2cstate=I2CSEND1;
			end
		end
	endcase
	end
  
  	// The OLED: the screen memory is written by screenwriter, a column as each on-screen sample of the chosen channel is
	// read out (see WRITE_EXT2); screenreset releases the OLED driver's reset after 1000 clocks.
	reg [9:0] screenstart = 10'd0;
	always @(posedge clk) begin
		if (screenstart>1000) screenreset<=1;
		else screenstart<=screenstart+10'd1;
	end
	screenwriter screenwriter1(.clk(clk), .req(scrreq), .col(scrcol), .h(scrh), .myid(myid), .active(screenwren),
		.addr(screenaddr), .data(screendata));
	
endmodule
