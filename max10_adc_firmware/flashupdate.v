// The board's own configuration flash, for firmware updates over serial (firmware 34+; commands 160-164, see
// commands.md), and the choice of image at start-up.
//
// The MAX10 holds two configuration images (Quartus' "dual compressed images" mode, serial1.qsf): image 0, the factory
// image in CFM0, is only written over JTAG; updates go to image 1 (CFM2 and CFM1). At power-up the chip loads image 0
// (CONFIG_SEL is tied low through RS6 on the boards), and image 0 reboots into image 1 when the update marker (the
// first word of UFM1) is set. The host sets it only after the new image has loaded once (see updatefirmware in the
// software). If image 1 doesn't load (blank or corrupt), the chip goes back to image 0 by itself, and image 0 then
// stays (it was loaded after image 1 failed).
//
// Flash word addresses (32-bit words, through the On-Chip Flash IP, ufmflash/): UFM1 0-4095 (the marker is word 0),
// UFM0 4096-8191, image 1 8192-44031 (CFM2 8192-29183, CFM1 29184-44031), image 0 44032-79871. The IP is generated
// with image 0 read-only: it can't write or erase it, whatever this logic asks.
//
// One operation at a time: the decoder (serialprocessor.v) raises go for a clock with op, addr and wdata, holds addr
// and wdata, and waits until busy is low again. ok then says whether it worked (and rdata has the word, for a read,
// until the next read).
module flashupdate(
	input clk,                  // 50 MHz (the IPs' timing counters are set for that)
	input run,                  // the PLL is locked (the IPs are held in reset until it is)
	input go,
	input [2:0] op,             // OP_READ, OP_WRITE, OP_ERASE, OP_REBOOT
	input [16:0] addr,          // word address (read, write), sector 1-4 (erase), image 0/1 (reboot)
	input [31:0] wdata,
	output busy,
	output reg [31:0] rdata=0,
	output reg ok=0,
	output reg [3:0] msm_now=0, // the remote update block's state: 0010 image 0, 0100 image 1, 0101 image 0 after image
	                            // 1 failed, 0011 image 1 after image 0 failed (0: not read)
	output reg [7:0] prev1=0,   // the previous states, "application 1" and "2": msm_cs (bits 7:4) and the
	output reg [7:0] prev2=0,   // reconfiguration source (3:0) (for the host to show; this logic only uses msm_now)
	output reg [1:0] inreg=0,   // the input register: config_sel (bit 1) and config_sel_overwrite (bit 0)
	output reg markerok=0,      // the update marker was set at start-up
	output started,             // the start-up checks are done
	output reg [9:0] csrstat=0  // the flash's status register after the last write or erase
);
	localparam OP_READ=3'd1, OP_WRITE=3'd2, OP_ERASE=3'd3, OP_REBOOT=3'd4;
	localparam [31:0] MARKER = 32'h48415353; // ("HASS")
	localparam [16:0] NWORDS = 17'd79872;
	localparam [16:0] FIRST_RO = 17'd44032;  // image 0's first word: not writable

	localparam S_START=0, S_DBREQ=1, S_DBBUSY=2, S_DBREAD=3, S_MARKER=4, S_IDLE=5, S_READWAIT=6, S_WRUNPROT=7,
		S_WRITE=8, S_ERASEWAIT=9, S_OPSTATUS=10, S_PROTECT=11, S_BOOTBUSY=12, S_BOOTSEL=13, S_BOOTBUSY2=14, S_BOOTGO=15,
		S_BOOTWAIT=16, S_BREAD=17, S_CREAD=18, S_RESTART=19;
	// (No flag here may rely on its power-up value alone: with Quartus' "Power-Up Don't Care" on, a register that is
	// only ever set is taken as always set. A "started" flag was, which made the start-up checks dead logic. The state
	// machine's own power-up state, S_START, is kept, and the checks start from there.)
	reg [4:0] st=S_START, ret=S_START; // (ret: where the register read sub-states S_BREAD and S_CREAD go back to)
	reg [25:0] cnt=0;    // delays and timeouts
	reg [1:0] rc=0;      // the clocks of a register read
	reg [2:0] dbreg=0;   // the dual boot register being read at start-up (4-7)
	reg seenbusy=0;      // the flash took the write, or started the erase (its pass bits are otherwise left from before)
	reg [2:0] curop=0;
	reg bootimg=0;       // the image to reboot into
	reg [16:0] regval=0; // (the bits of a register read that are used)

	// The IPs' buses (Avalon-MM). The flash's control register (c_addr 1) is bits 31:28 1s, 27:23 the write protection
	// of sectors 5-1 (1: protected), 22:20 the sector to erase (7: none), 19:0 the page to erase (all 1s: none).
	reg [2:0] b_addr=0; reg b_read=0, b_write=0; reg [3:0] b_wd=0; wire [31:0] b_rdata;
	reg c_addr=0; reg c_read=0, c_write=0; reg [4:0] c_wp=5'b11111; reg [2:0] c_sec=3'd7; wire [31:0] c_rdata;
	reg d_read=0, d_write=0; wire [31:0] d_rdata; wire d_wait, d_valid;

	dualboot dualboot1(.clk(clk), .nreset(run), .avmm_rcv_address(b_addr), .avmm_rcv_read(b_read),
		.avmm_rcv_writedata({28'd0, b_wd}), .avmm_rcv_write(b_write), .avmm_rcv_readdata(b_rdata));
	ufmflash ufmflash1(.clock(clk), .reset_n(run),
		.avmm_data_addr(st==S_MARKER ? 17'd0 : addr), .avmm_data_read(d_read), .avmm_data_writedata(wdata),
		.avmm_data_write(d_write), .avmm_data_readdata(d_rdata), .avmm_data_waitrequest(d_wait),
		.avmm_data_readdatavalid(d_valid), .avmm_data_burstcount(4'd1),
		.avmm_csr_addr(c_addr), .avmm_csr_read(c_read), .avmm_csr_writedata({4'hf, c_wp, c_sec, 20'hfffff}),
		.avmm_csr_write(c_write), .avmm_csr_readdata(c_rdata));

	assign busy = go || (st!=S_IDLE);
	assign started = !(st==S_START || st==S_RESTART || st==S_DBREQ || st==S_DBBUSY || st==S_DBREAD || st==S_MARKER ||
		(st==S_BREAD && (ret==S_DBBUSY || ret==S_DBREAD)));

	always @(posedge clk) begin
		b_write <= 1'b0; c_write <= 1'b0; // (one-clock writes)
		if (!run) begin // (the PLL lost lock: nothing is reliable; start again, without the checks if they were done)
			st <= S_RESTART; cnt <= 0; rc <= 0; b_read <= 0; c_read <= 0; d_read <= 0; d_write <= 0;
		end
		else case (st)
			S_START: begin // (power-up) the start-up checks, once the clock has been steady for 1.3 ms
				cnt <= cnt+1'b1;
				if (cnt[16]) begin cnt <= 0; st <= S_DBREQ; end
			end
			S_RESTART: begin // after the PLL lost lock: again, if the checks didn't get as far as reading the state
				cnt <= cnt+1'b1;
				if (cnt[16]) begin cnt <= 0; st <= (msm_now==4'd0) ? S_DBREQ : S_IDLE; end
			end
			S_DBREQ: begin // ask the remote update block for its current state, previous states and input register
				b_addr <= 3'd2; b_wd <= 4'hf; b_write <= 1'b1;
				dbreg <= 3'd4; cnt <= 0;
				st <= S_DBBUSY;
			end
			S_DBBUSY: begin // then wait until it's no longer busy: at most 531 clocks, so poll for at least that long
				if (cnt>200 && !regval[0] || cnt[14]) st <= S_DBREAD; // (each poll takes 4 clocks; cnt[14]: it didn't say)
				else begin cnt <= cnt+1'b1; b_addr <= 3'd3; ret <= S_DBBUSY; st <= S_BREAD; end
			end
			S_DBREAD: begin // registers 4-7, one at a time (each read's value is taken in the next step)
				ret <= S_DBREAD;
				case (dbreg)
					3'd4: begin b_addr <= 3'd4; dbreg <= 3'd5; st <= S_BREAD; end
					3'd5: begin msm_now <= regval[16:13]; b_addr <= 3'd5; dbreg <= 3'd6; st <= S_BREAD; end
					3'd6: begin prev1 <= regval[7:0]; b_addr <= 3'd6; dbreg <= 3'd7; st <= S_BREAD; end
					3'd7: begin prev2 <= regval[7:0]; b_addr <= 3'd7; dbreg <= 3'd0; st <= S_BREAD; end
					default: begin inreg <= regval[1:0]; d_read <= 1'b1; cnt <= 0; st <= S_MARKER; end
				endcase
			end
			S_MARKER: begin // the update marker (a flash read, as in S_READWAIT)
				cnt <= cnt+1'b1;
				if (d_read && !d_wait) d_read <= 1'b0;
				if (d_valid || cnt[16]) begin
					d_read <= 1'b0;
					markerok <= d_valid && d_rdata==MARKER;
					// Image 0, loaded normally (at power-up, or by nCONFIG), with the marker set: boot image 1
					if (msm_now==4'b0010 && d_valid && d_rdata==MARKER) begin bootimg <= 1'b1; cnt <= 0; st <= S_BOOTBUSY; end
					else st <= S_IDLE;
				end
			end

			S_IDLE: begin
				if (go) begin
					curop <= op; ok <= 1'b0; cnt <= 0; seenbusy <= 1'b0;
					case (op)
						OP_READ: if (addr<NWORDS) begin d_read <= 1'b1; st <= S_READWAIT; end
						OP_WRITE: if (addr<FIRST_RO) begin c_addr <= 1'b1; c_wp <= 5'b10000; c_sec <= 3'd7; c_write <= 1'b1; st <= S_WRUNPROT; end
						OP_ERASE: if (addr>=17'd1 && addr<=17'd4) begin // the sector in 22:20, and only its protection off
							c_addr <= 1'b1; c_wp <= 5'b11111 & ~(5'b00001<<(addr[2:0]-3'd1)); c_sec <= addr[2:0]; c_write <= 1'b1;
							st <= S_ERASEWAIT;
						end
						OP_REBOOT: if (addr<=17'd1) begin bootimg <= addr[0]; st <= S_BOOTBUSY; end
						default: ;
					endcase
				end
			end

			// Read a word: hold read until the flash takes it, then wait for the data (a few clocks)
			S_READWAIT: begin
				cnt <= cnt+1'b1;
				if (d_read && !d_wait) d_read <= 1'b0;
				if (d_valid) begin d_read <= 1'b0; rdata <= d_rdata; ok <= 1'b1; st <= S_IDLE; end
				else if (cnt[16]) begin d_read <= 1'b0; st <= S_IDLE; end
			end

			// Write a word: sectors 1-4 writable, the write (the flash holds waitrequest until the word is programmed,
			// at most 305 us, and has its status by then), the status, and all sectors protected again
			S_WRUNPROT: begin // (a few clocks for the protection to reach the data controller)
				cnt <= cnt+1'b1;
				if (cnt==4) begin d_write <= 1'b1; cnt <= 0; st <= S_WRITE; end
			end
			S_WRITE: begin
				cnt <= cnt+1'b1;
				if (d_write && !d_wait) begin seenbusy <= 1'b1; d_write <= 1'b0; cnt <= 0; st <= S_OPSTATUS; end
				else if (cnt[16]) begin d_write <= 1'b0; cnt <= 0; st <= S_OPSTATUS; end // (1.3 ms: never taken)
			end

			// Erase a sector: wait until the flash has started (busy) and finished (at most 350 ms), then the status. (cnt
			// counts status reads, 5 clocks each: cnt[16] is 6.5 ms, for an erase that never starts, e.g. refused)
			S_ERASEWAIT: begin
				if (cnt>3 && regval[1:0]==2'd1) seenbusy <= 1'b1;
				if (cnt>3 && (seenbusy || cnt[16]) && regval[1:0]==2'd0 || cnt[23]) begin cnt <= 0; st <= S_OPSTATUS; end // (cnt[23]: 0.84 s)
				else begin cnt <= cnt+1'b1; c_addr <= 1'b0; ret <= S_ERASEWAIT; st <= S_CREAD; end
			end

			S_OPSTATUS: begin // the status register: the write (bit 3) or erase (bit 4) worked
				if (cnt==0) begin cnt <= 1; c_addr <= 1'b0; ret <= S_OPSTATUS; st <= S_CREAD; end
				else begin
					csrstat <= regval[9:0];
					ok <= seenbusy && ((curop==OP_WRITE) ? regval[3] : regval[4]);
					c_addr <= 1'b1; c_wp <= 5'b11111; c_sec <= 3'd7; c_write <= 1'b1;
					cnt <= 0; st <= S_PROTECT;
				end
			end
			S_PROTECT: begin
				cnt <= cnt+1'b1;
				if (cnt==4) st <= S_IDLE;
			end

			// Reboot into image bootimg: the input register (config_sel_overwrite, and config_sel), then trigger
			// reconfiguration, each once the remote update block isn't busy (it ignores writes while it is)
			S_BOOTBUSY: begin // (as in S_DBBUSY)
				if (cnt>200 && !regval[0] || cnt[14]) begin cnt <= 0; st <= S_BOOTSEL; end
				else begin cnt <= cnt+1'b1; b_addr <= 3'd3; ret <= S_BOOTBUSY; st <= S_BREAD; end
			end
			S_BOOTSEL: begin
				b_addr <= 3'd1; b_wd <= {2'b00, bootimg, 1'b1}; b_write <= 1'b1;
				cnt <= 0; st <= S_BOOTBUSY2;
			end
			S_BOOTBUSY2: begin
				if (cnt>200 && !regval[0] || cnt[14]) begin cnt <= 0; st <= S_BOOTGO; end
				else begin cnt <= cnt+1'b1; b_addr <= 3'd3; ret <= S_BOOTBUSY2; st <= S_BREAD; end
			end
			S_BOOTGO: begin
				b_addr <= 3'd0; b_wd <= 4'h1; b_write <= 1'b1;
				cnt <= 0; st <= S_BOOTWAIT;
			end
			S_BOOTWAIT: begin // the chip reconfigures now; if it hasn't after 0.67 s, carry on in this image
				cnt <= cnt+1'b1;
				if (cnt[25]) st <= S_IDLE;
			end

			// A register read of the remote update block: it has one wait state, and its data is there only in the read's
			// second clock (holding read longer starts another read, and the remote update block then gives 0s)
			S_BREAD: begin
				b_read <= 1'b1; rc <= rc+1'b1;
				if (rc==2'd2) begin regval <= b_rdata[16:0]; b_read <= 1'b0; rc <= 0; st <= ret; end
			end
			// A register read of the flash's control/status: these are there while read is held (3 clocks here)
			S_CREAD: begin
				c_read <= 1'b1; rc <= rc+1'b1;
				if (rc==2'd3) begin regval <= c_rdata[16:0]; c_read <= 1'b0; rc <= 0; st <= ret; end
			end
			default: st <= S_IDLE;
		endcase
	end
endmodule
