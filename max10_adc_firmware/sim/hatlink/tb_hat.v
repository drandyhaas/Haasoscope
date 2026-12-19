// Simulation of the USB2 hat as a command link (firmware 35+; see run.sh): the decoder (serialprocessor.v, with
// flashupdate.v and models of the flash IPs) and a model of the hat's FT232H in its 245 FIFO modes, asynchronous (slow
// USB2: the PC's serial port driver) and synchronous (fast USB2, with its 60 MHz clock), checked against the
// datasheet's timings (docs/USB2 FT232H.pdf, tables 4.1 and 4.2, and SIWU# low for 250 ns with no byte written meanwhile, 4.12). The host's commands go to the hat as they would to the
// serial port, and the replies must come back from the hat (and those to serial commands from serial). The bytes the
// board passes on down the chain go through processor_slave and the 1.5 Mbaud transmitter, as on the board, and are
// decoded: a burst of commands into the hat must reach the next board whole (firmware 38).
`timescale 1ns/1ps
module tb;
	localparam VERSION = 39; // (147's answer)
	reg clk=0; always #10 clk=~clk;
	integer errors=0;
	task check(input [8*100-1:0] what, input integer cond); begin
		if (!cond) begin errors=errors+1; $display("FAIL: %0s", what); end else $display("ok: %0s", what);
	end endtask

	// ---- serial (as tb_flash.v)
	reg [7:0] rxData=0; reg rxReady=0;
	wire txStart; wire [7:0] txData;
	integer tbusy=0; wire txBusy = tbusy!=0;
	reg [7:0] srx [0:4095]; integer nsrx=0;
	always @(negedge clk) begin
		if (tbusy) tbusy <= tbusy-1;
		else if (txStart) begin srx[nsrx] = txData; nsrx = nsrx+1; tbusy <= 360; end
	end
	task sendbyte(input [7:0] b); begin
		@(posedge clk); rxData <= b; rxReady <= 1; @(posedge clk); rxReady <= 0;
		repeat (365) @(posedge clk);
	end endtask

	// ---- the hat's FT232H
	reg sync=0; // its synchronous FIFO mode, with CLKOUT
	reg clk60=0; always #8.333 if (sync) clk60=~clk60; else clk60=0;
	wire [7:0] d; // the data pins
	reg mdrive=0; reg [7:0] mdout=0; assign d = mdrive ? mdout : 8'bz;
	reg rxf_n=1, txe_n=0;
	wire usb_rd, usb_oe, usb_wr, usb_siwu;
	reg [7:0] rxq [0:65535]; integer rxh=0, rxt=0; // bytes from the PC, not yet read by the board
	reg [7:0] txq [0:65535]; integer ntx=0; // bytes the board sent to the PC
	integer nsiwu=0, perr=0, contention=0;
	reg rxhold=0; // (async) RXF# held high after a read
	reg txstall=0; // (sync) TXE# high now and then
	task pcsend(input [7:0] b); begin rxq[rxt]=b; rxt=rxt+1; if (!sync && !rxhold && !mdrive) #3 rxf_n=0; end endtask
	function integer hsum16(input integer from, input integer n); integer i, s; begin
		s=0; for (i=from; i<from+n; i=i+1) s=s+txq[i]; hsum16 = s & 16'hffff; end
	endfunction
	task waithat(input integer n, input integer maxclocks); integer t; begin
		t=0; while (ntx<n && t<maxclocks) begin @(posedge clk); t=t+1; end
		repeat (300) @(posedge clk);
	end endtask
	task perror(input [8*80-1:0] what); begin perr=perr+1; if (perr<20) $display("hat model: %0s at %0t", what, $time); end endtask
	always @(negedge usb_siwu) nsiwu=nsiwu+1;
	// SIWU# (4.12): low for 250 ns or more, and only once writing has stopped (no byte written while it is low)
	realtime siwufall=0; integer nsiwushort=0;
	always @(negedge usb_siwu) siwufall=$realtime;
	always @(posedge usb_siwu) if (siwufall>0) begin
		if ($realtime-siwufall < 250) begin nsiwushort=nsiwushort+1; perror("SIWU# low under 250 ns (4.12)"); end
		siwufall=0;
	end
	// contention: the board drives the data pins while the hat does
	always @(posedge clk) if (mdrive && dut.hat_drive) begin contention=contention+1; if (contention<5) $display("contention at %0t", $time); end
	always @(negedge clk60) if (mdrive && dut.hat_drive) begin contention=contention+1; if (contention<5) $display("contention at %0t", $time); end

	// asynchronous FIFO (table 4.2)
	realtime rdfall=0, wrfall=0, dchange=0;
	always @(d) dchange=$realtime;
	always @(negedge usb_rd) if (!sync) begin
		rdfall=$realtime;
		if (rxf_n) perror("RD# low with RXF# high");
		#1 mdrive=1; mdout=8'hxx; #12 mdout=rxq[rxh]; // (T3: data 1-14 ns after RD# low)
	end
	always @(posedge usb_rd) if (!sync && rdfall>0) begin
		if ($realtime-rdfall < 30) perror("RD# pulse under 30 ns (T4)");
		rxh=rxh+1; rdfall=0;
		rxhold=1; #3 mdrive=0; #5 rxf_n=1; // (T1: 1-14 ns)
		#55 rxhold=0; if (rxh!=rxt) rxf_n=0; // (T2: high 49 ns or more)
	end
	always @(negedge usb_wr) if (!sync) begin
		wrfall=$realtime;
		if (!usb_siwu) perror("WR# low while SIWU# is low (4.12)");
		if (txe_n) perror("WR# low with TXE# high");
		else if ($realtime-dchange < 5) perror("data changed under 5 ns before WR# low (T8)");
		else if (^d === 1'bx) perror("write data not driven");
		else begin txq[ntx]=d; ntx=ntx+1; end
		#8 txe_n=1; // (T6)
	end
	always @(posedge usb_wr) if (!sync && wrfall>0) begin
		if ($realtime-wrfall < 30) perror("WR# pulse under 30 ns (T10)");
		wrfall=0;
		fork begin #4.9 if ($realtime-dchange < 4.9) perror("write data held under 5 ns after WR# (T9)"); end join_none
		#60 txe_n=0; // (T7: 49 ns or more)
	end

	// synchronous FIFO (table 4.1): the board's pins sampled at CLKOUT's rising edges
	reg oe_was=1; integer stalln=0;
	always @(negedge usb_oe) if (sync) begin #1 mdrive=1; mdout=8'hxx; #6 mdout=(rxh<rxt) ? rxq[rxh] : 8'hee; end // (t6: 0-9 ns)
	always @(posedge usb_oe) if (sync) #2 mdrive=0;
	always @(posedge clk60) if (sync) begin
		if (!usb_rd && oe_was) begin perror("RD# low without OE# low the clock before"); $display("   hatsync %0d hatsync60 %b hs_st %0d hs_rd %0d rd60 %0d oe60 %0d usb2state %0d rxf %0d", dut.hatsync, dut.hatsync60, dut.hs_st, dut.hs_rd, dut.rd60, dut.oe60, dut.usb2state, rxf_n); end
		if (!usb_rd && !usb_oe && !rxf_n) begin
			rxh=rxh+1;
			fork begin #1 mdout=8'hxx; #6 mdout=(rxh<rxt) ? rxq[rxh] : 8'hee; end join_none // (the next byte, t5)
		end
		if (!usb_wr && !txe_n) begin
			if (!usb_siwu) perror("a byte written while SIWU# is low (4.12)");
			if (^d === 1'bx) perror("write data not driven"); else begin txq[ntx]=d; ntx=ntx+1; end
		end
		oe_was=usb_oe;
		stalln=stalln+1;
		#2 rxf_n=(rxh>=rxt); txe_n = txstall && (stalln%7==3 || stalln%11==5); // (t4, t11: 0-9 ns)
	end

	// ---- the board
	reg [7:0] r1=8'h11; reg ext_data_ready=0;
	wire serial_passthrough, newcomdata; wire [7:0] comdata;
	reg pll=1;
	processor dut(.clk(clk), .pll_locked(pll), .clock_in(1'b0), .clk_adc(1'b0), .rxData(rxData), .rxReady(rxReady),
		.txBusy(txBusy), .txStart(txStart), .txData(txData), .ext_data_ready(ext_data_ready), .wraddress_triggerpoint(12'd0),
		.ram_output1(r1), .ram_output2(8'h22), .ram_output3(8'h33), .ram_output4(8'h44), .digital_buffer1(8'h55),
		.trigDebug(1'b0), .adcdata(12'd0), .adcready(1'b0), .adcvalid(1'b0), .delaycounter(8'd0), .carrycounter(8'd0),
		.SPIstate(4'd0), .chip_id(64'd0), .trigratecounter(32'd0), .i2c_datard(8'd0), .i2c_busy(1'b0),
		.i2c_ackerror(1'b0), .adcramdata(12'd0), .serial_passthrough(serial_passthrough), .newcomdata(newcomdata), .comdata(comdata),
		.usb_clk60(clk60), .usb_dataio(d), .usb_txe_busy(txe_n), .usb_wr(usb_wr), .usb_siwu(usb_siwu), .usb_rd(usb_rd),
		.usb_oe(usb_oe), .usb_rxf(rxf_n), .displayin(5'b10101));

	// ---- the next board: what this one passes on (processor_slave's FIFO, the transmitter, and a receiver)
	wire fwd_start, fwd_busy, fwd_txd, fwd_ready; wire [7:0] fwd_data, fwd_rd, fwd_rx;
	// (newcomdata and comdata as the board's registers hold them at the next rising edge: the processor sets them with
	// blocking assignments, so another block reading them at that edge would see this clock's value or the last)
	reg ncd_r=0; reg [7:0] com_r=0; always @(negedge clk) begin ncd_r <= newcomdata; com_r <= comdata; end
	processor_slave fwd(.clk(clk), .rxReady(1'b0), .rxData(8'd0), .txBusy(fwd_busy), .txStart(fwd_start), .txData(fwd_data),
		.readdata(fwd_rd), .newgotdata(ncd_r), .gotdata(com_r));
	async_transmitter #(.ClkFrequency(50000000), .Baud(1500000)) fwdtx(.clk(clk), .TxD_start(fwd_start), .TxD_data(fwd_data),
		.TxD(fwd_txd), .TxD_busy(fwd_busy));
	async_receiver #(.ClkFrequency(50000000), .Baud(1500000)) fwdrx(.clk(clk), .RxD(fwd_txd), .RxD_data_ready(fwd_ready), .RxD_data(fwd_rx));
	reg [7:0] fwq [0:4095]; integer nfw=0;
	always @(posedge clk) if (fwd_ready) begin fwq[nfw]=fwd_rx; nfw=nfw+1; end

	integer base, sbase, i, s0, n;
	task hatcmd(input [7:0] b); pcsend(b); endtask
	// 30 settings (127 v: 60 bytes) into the hat at once: the next board must get every byte, in order. A board that isn't
	// the last takes them only as fast as it passes them on (369 clocks a byte); the last one takes them at once.
	integer fb, h0, k2; time t0, ttake;
	task burst_hat(input integer last); begin
		if (last) sendbyte(20); // (ID 0 is the last board)
		fb=nfw; h0=rxh; t0=$time;
		for (k2=0; k2<30; k2=k2+1) begin hatcmd(127); hatcmd(170+k2); end
		while (rxh<h0+60 && $time-t0<2_000_000) @(posedge clk);
		ttake=$time-t0;
		repeat (60*380+3000) @(posedge clk);
		n=0; for (k2=0; k2<30; k2=k2+1) if (fwq[fb+2*k2]==127 && fwq[fb+2*k2+1]==170+k2) n=n+1;
		if (last) check("the last board: a burst of 30 commands to the hat taken at once", ttake<40000);
		else check("not the last: 30 commands to the hat, taken as passed on; the next board gets all 60 bytes", nfw==fb+60 && n==30 && ttake>50*7300);
		if (!(nfw==fb+60 && n==30)) $display("   passed on %0d bytes of 60, %0d settings in order; taken in %0d us", nfw-fb, n, ttake/1000);
		else $display("   taken in %0d us", ttake/1000);
		if (last) sendbyte(21); // (not the last again)
	end endtask
	// As tests/hat_stress.py: batches of settings, each ending in a 157, all written to the hat at once (on a board that
	// isn't the last, so it takes them as it passes them on): every answer whole, with the batch's last threshold.
	integer sb, sk, sm, nans, nbad, seed=7; reg [7:0] want [0:255]; reg [7:0] tv;
	task stress_hat(input integer nbatch, input [8*30-1:0] what); begin
		base=ntx; nans=0;
		for (sb=0; sb<nbatch; sb=sb+1) begin
			sm = 1 + ({$random(seed)} % 12);
			for (sk=0; sk<sm; sk=sk+1) begin tv = 1 + ({$random(seed)} % 250); hatcmd(127); hatcmd(tv); end
			hatcmd(157); want[nans]=tv; nans=nans+1;
			if ({$random(seed)} % 4 == 0) begin hatcmd(157); want[nans]=tv; nans=nans+1; end
		end
		waithat(base+26*nans, 8000000);
		nbad=0; for (sk=0; sk<nans; sk=sk+1) if (!(hsum16(base+26*sk,24)==(txq[base+26*sk+24]|(txq[base+26*sk+25]<<8)) && txq[base+26*sk+1]==want[sk])) nbad=nbad+1;
		check({what, ": batches of settings and 157s, all at once: every answer whole and right"}, ntx==base+26*nans && nbad==0);
		$display("   %0d answers (%0d bytes of %0d), %0d wrong", nans, ntx-base, 26*nans, nbad);
	end endtask
	task version_hat; begin
		base=ntx; sbase=nsrx; s0=nsiwu; hatcmd(147); waithat(base+1, 20000);
		check("147 to the hat: the version back from the hat, nothing over serial", ntx==base+1 && txq[base]==VERSION && nsrx==sbase);
		check("  and SIWU# after it", nsiwu>s0);
	end endtask
	task version_serial; begin
		base=ntx; sbase=nsrx; sendbyte(147); repeat (2000) @(posedge clk);
		check("147 over serial: the version back over serial, nothing from the hat", nsrx==sbase+1 && srx[sbase]==VERSION && ntx==base);
	end endtask
	integer t157;
	task settings_hat; begin
		base=ntx; hatcmd(157); waithat(base+26, 50000);
		check("157 to the hat: 24 settings and their sum", ntx==base+26 && hsum16(base,24)==(txq[base+24]|(txq[base+25]<<8)));
		if (!(ntx==base+26)) begin $write("   157 got %0d bytes:", ntx-base); for (t157=base; t157<ntx; t157=t157+1) $write(" %0d", txq[t157]); $display(""); end
	end endtask
	task backtoback_hat; begin
		base=ntx; hatcmd(147); hatcmd(160); hatcmd(147); hatcmd(157); waithat(base+42, 100000);
		check("147 160 147 157 sent together: 1+14+1+26 bytes, in order", ntx==base+42 && txq[base]==VERSION && txq[base+15]==VERSION &&
			hsum16(base+1,12)==(txq[base+13]|(txq[base+14]<<8)) && hsum16(base+16,24)==(txq[base+40]|(txq[base+41]<<8)));
	end endtask
	// 162 frames (as tb_flash.v), sent to the hat back to back: no padding, as the hat holds the bytes while the flash writes
	task sendframe_hat(input [19:0] a, input [31:0] w); reg [51:0] p; reg [7:0] s1, s2; reg [67:0] f; integer k; begin
		p = {a, w}; s1=0; s2=0;
		for (k=12; k>=0; k=k-1) begin s1 = s1 + p[k*4 +: 4]; s2 = s2 + s1; end
		f = {p, s2, s1};
		hatcmd(162); for (k=16; k>=0; k=k-1) hatcmd(8'h40 | f[k*4 +: 4]);
	end endtask
	function [31:0] word(input integer at); word = {txq[at+3], txq[at+2], txq[at+1], txq[at]}; endfunction
	task flash_hat(input [16:0] a0, input [31:0] x); integer w0; begin
		w0=dut.flashupdate1.ufmflash1.nwrites;
		for (i=0; i<4; i=i+1) sendframe_hat(a0+i, x ^ (i*32'h01010101));
		base=ntx; hatcmd(163); hatcmd(a0[16]); hatcmd(a0[15:8]); hatcmd(a0[7:0]); hatcmd(4); waithat(base+18, 400000);
		check("4 frames to the hat back to back, no padding: all 4 written", dut.flashupdate1.ufmflash1.nwrites==w0+4);
		check("163 to the hat: the 4 words back, and their sum", ntx==base+18 && hsum16(base,16)==(txq[base+16]|(txq[base+17]<<8)) &&
			word(base)==x && word(base+12)==(x ^ (3*32'h01010101)));
	end endtask

	initial begin
		#1;
		dut.flashupdate1.ufmflash1.WRITE_CYCLES = 1525; // (30 us: shorter for the simulation)
		dut.flashupdate1.ufmflash1.ERASE_CYCLES = 5000;
		repeat (70000) @(posedge clk);
		sendbyte(0); sendbyte(30); // (ID 0, active)
		check("hat idle, USB2 off: data pins 3-7 are the OLED's", d[7:3]===5'b10101 && !dut.hatsync);

		$display("-- slow mode (the hat's asynchronous FIFO, no clock)");
		version_hat;
		version_serial;
		settings_hat;
		backtoback_hat;
		burst_hat(0);
		burst_hat(1);
		stress_hat(40, "slow");
		base=ntx; hatcmd(161); hatcmd(3); hatcmd(252); waithat(base+1, 300000);
		check("161 to the hat: erase sector 3 replies 1", ntx==base+1 && txq[base]==1);
		flash_hat(17'd8192, 32'h12345678);
		// an event over slow USB2, asked for over the hat: 16 samples of 4 channels
		hatcmd(122); hatcmd(0); hatcmd(16); hatcmd(137); // (16 samples, USB2 on)
		ext_data_ready=1; base=ntx; hatcmd(10); waithat(base+64, 200000); ext_data_ready=0;
		n=0; for (i=0; i<64; i=i+1) if (txq[base+i]==(8'h11*(1+i/16))) n=n+1;
		check("an event over slow USB2 (10 to the hat): 64 bytes, 16 from each channel", ntx==base+64 && n==64);
		version_hat;
		hatcmd(137); // (USB2 off)
		repeat (2000) @(posedge clk); // (the PC changes the hat's mode once the board has taken its bytes)

		$display("-- fast mode (the hat's synchronous FIFO, with its clock)");
		sync=1; #20; // a command at once: the board mustn't read it the slow way while it hasn't seen the clock yet
		version_hat;
		check("the hat's clock seen", dut.hatsync);
		check("  no timing or protocol errors so far", perr==0);
		version_serial;
		settings_hat;
		backtoback_hat;
		burst_hat(0);
		burst_hat(1);
		stress_hat(40, "fast");
		flash_hat(17'd8300, 32'h0badcafe);
		txstall=1;
		backtoback_hat;
		stress_hat(40, "fast, TXE# high at times");
		// a fast USB2 event: 4 channels of 16 samples and 3 padding bytes each
		hatcmd(122); hatcmd(0); hatcmd(16); hatcmd(137); hatcmd(58); // (16 samples again: 147 resets it; USB2 on, fast)
		ext_data_ready=1; base=ntx; hatcmd(10); waithat(base+80, 200000); ext_data_ready=0;
		check("a fast USB2 event (10 to the hat), TXE# high at times: 80 bytes (as v34)", ntx==base+80);
		version_hat;
		txstall=0;
		hatcmd(58); hatcmd(137); // (USB2 off)
		repeat (2000) @(posedge clk);

		$display("-- back to slow mode");
		sync=0; repeat (200) @(posedge clk);
		check("the hat's clock gone", !dut.hatsync);
		version_hat;
		backtoback_hat;
		repeat (1000) @(posedge clk);
		check("hat idle, USB2 off: data pins 3-7 are the OLED's again", d[7:3]===5'b10101);
		// the PC stops reading the hat (TXE# stays high): the reply is dropped after 42 ms, and the board carries on
		txe_n=1; base=ntx; s0=dut.state; hatcmd(147); repeat (100000) @(posedge clk);
		check("a reply the PC doesn't read: the board waits for it", ntx==base && dut.hat_txbusy);
		repeat (2100000) @(posedge clk);
		check("  and drops it after 42 ms", ntx==base && !dut.hat_txbusy && dut.state==0);
		txe_n=0; version_hat; version_serial;
		check("the hat model saw no timing or protocol errors", perr==0);
		check("the board and the hat never drove the data pins together", contention==0);
		$display("bytes from the hat %0d, to the hat %0d, SIWU# strobes %0d", rxh, ntx, nsiwu);
		$display("errors: %0d (flash model %0d)", errors, dut.flashupdate1.ufmflash1.errors);
		$finish;
	end
	initial begin #400_000_000; $display("FAIL: timeout"); $display("errors: %0d", errors+1); $finish; end
endmodule
