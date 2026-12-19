// Simulation of the arm (100) in a chain of boards (firmware 39; see run.sh): three boards' decoders (serialprocessor.v)
// on clocks of the same frequency and different phases, each passing its bytes on to the next through processor_slave
// and the 1.5 Mbaud transmitter, as on the boards, into the next one's receiver. The host's bytes go into board 0 over
// its serial port (1.5 Mbaud, 2 stop bits), or straight in as fast as a hat gives them (while fwd_room). Each board's trigger logic is
// a model of oscillo's: it takes the arm (get_ext_data) at a clock edge, and its event is ready 3000 clocks later.
// Checked: the boards arm within a few clocks of each other, every time; a board that isn't the last doesn't send its
// last event for a request that comes before it arms; the model of the forwarder in serialprocessor.v (sh_*) matches
// the real one at every clock.
`timescale 1ns/1ps
module tb;
	localparam NB = 3;
	parameter NSER = 40, NHAT = 12;
	reg [NB-1:0] clk = 0;
	initial begin #0; fork forever #10 clk[0]=~clk[0]; begin #7.3 forever #10 clk[1]=~clk[1]; end begin #13.1 forever #10 clk[2]=~clk[2]; end join end
	integer errors=0;
	task check(input [8*100-1:0] what, input integer cond); begin
		if (!cond) begin errors=errors+1; $display("FAIL: %0s", what); end else $display("ok: %0s", what);
	end endtask

	// the host's serial line into board 0 (2 stop bits, as the library opens it), or bytes straight in (as from a hat)
	reg hs_start=0; reg [7:0] hs_data=0; wire hs_txd, hs_busy;
	async_transmitter #(.ClkFrequency(50000000), .Baud(1500000)) hosttx(.clk(clk[0]), .TxD_start(hs_start), .TxD_data(hs_data), .TxD(hs_txd), .TxD_busy(hs_busy));
	wire room0; // (board 0's fwd_room: it takes a hat byte only then)
	reg flood=0; // (bytes straight in, without waiting for fwd_room: more than processor_slave's FIFO holds)
	reg direct=0; reg [7:0] dir_data=0; reg dir_ready=0;
	task hostbyte(input [7:0] b); begin
		if (direct) begin @(posedge clk[0]); while (!room0 && !flood) @(posedge clk[0]); dir_data <= b; dir_ready <= 1; @(posedge clk[0]); dir_ready <= 0; repeat (3) @(posedge clk[0]); end
		else begin
			@(posedge clk[0]); while (hs_busy) @(posedge clk[0]);
			hs_data <= b; hs_start <= 1; @(posedge clk[0]); hs_start <= 0; @(posedge clk[0]); while (hs_busy) @(posedge clk[0]);
		end
	end endtask

	// the boards
	wire [NB-1:0] rxd; wire [NB-1:0] rx_ready, fwd_start, fwd_busy, fwd_txd, arm, ncd, txStart, sp;
	wire [7:0] rx_data [NB]; wire [7:0] fwd_data [NB]; wire [7:0] fwd_rd [NB]; wire [7:0] comdata [NB]; wire [7:0] txData [NB];
	reg [NB-1:0] ncd_r=0; reg [7:0] com_r [NB];
	reg [NB-1:0] data_ready = {NB{1'b1}}; // (each board holds an old event)
	reg [NB-1:0] sa = 0; integer acq [NB]; realtime armt [NB]; integer narm [NB];
	integer tbusy [NB]; integer ntx [NB]; realtime firsttx [NB];
	genvar g;
	generate for (g=0; g<NB; g=g+1) begin : b
		wire usbd; wire [7:0] usb_d;
		if (g==0) assign rxd[g] = hs_txd; else assign rxd[g] = fwd_txd[g-1];
		async_receiver #(.ClkFrequency(50000000), .Baud(1500000)) rx(.clk(clk[g]), .RxD(rxd[g]), .RxD_data_ready(rx_ready[g]), .RxD_data(rx_data[g]));
		wire rr = (g==0 && direct) ? dir_ready : rx_ready[g];
		wire [7:0] rd = (g==0 && direct) ? dir_data : rx_data[g];
		wire tb_ = tbusy[g]!=0;
		processor dut(.clk(clk[g]), .pll_locked(1'b1), .clock_in(1'b0), .clk_adc(1'b0), .rxData(rd), .rxReady(rr),
			.txBusy(tb_), .txStart(txStart[g]), .txData(txData[g]), .get_ext_data(arm[g]), .ext_data_ready(data_ready[g]), .wraddress_triggerpoint(12'd0),
			.ram_output1(8'h11), .ram_output2(8'h22), .ram_output3(8'h33), .ram_output4(8'h44), .digital_buffer1(8'h55),
			.trigDebug(1'b0), .adcdata(12'd0), .adcready(1'b0), .adcvalid(1'b0), .delaycounter(8'd0), .carrycounter(8'd0),
			.SPIstate(4'd0), .chip_id(64'd0), .trigratecounter(32'd0), .i2c_datard(8'd0), .i2c_busy(1'b0),
			.i2c_ackerror(1'b0), .adcramdata(12'd0), .serial_passthrough(sp[g]), .newcomdata(ncd[g]), .comdata(comdata[g]),
			.usb_clk60(1'b0), .usb_dataio(usb_d), .usb_txe_busy(1'b1), .usb_rxf(1'b1), .displayin(5'b10101));
		always @(negedge clk[g]) begin ncd_r[g] <= ncd[g]; com_r[g] <= comdata[g]; end
		processor_slave fwd(.clk(clk[g]), .rxReady(1'b0), .rxData(8'd0), .txBusy(fwd_busy[g]), .txStart(fwd_start[g]), .txData(fwd_data[g]),
			.readdata(fwd_rd[g]), .newgotdata(ncd_r[g]), .gotdata(com_r[g]));
		async_transmitter #(.ClkFrequency(50000000), .Baud(1500000)) fwdtx(.clk(clk[g]), .TxD_start(fwd_start[g]), .TxD_data(fwd_data[g]),
			.TxD(fwd_txd[g]), .TxD_busy(fwd_busy[g]));
		// oscillo's arm: startAcquisition takes get_ext_data at a clock edge; the event is ready 3000 clocks later
		always @(posedge clk[g]) begin
			if (!sa[g] && arm[g]) begin sa[g] <= 1; acq[g] <= 3000; armt[g] = $realtime; narm[g] = narm[g]+1; end
			else if (sa[g]) begin if (acq[g]==0) sa[g] <= 0; else acq[g] <= acq[g]-1; end
			if (sa[g]) data_ready[g] <= 0; else if (acq[g]==0 && narm[g]>0) data_ready[g] <= 1;
		end
		// the board's own serial transmitter (its answers)
		always @(negedge clk[g]) begin
			if (tbusy[g]) tbusy[g] <= tbusy[g]-1;
			else if (txStart[g]) begin if (ntx[g]==0) firsttx[g] = $realtime; ntx[g] = ntx[g]+1; tbusy[g] <= 30; end
		end
		// the model of the forwarder (sh_*) against the real one
		integer nmis = 0;
		always @(negedge clk[g]) if (dut.sh_send !== fwd_start[g] || (dut.sh_t != 0) !== fwd_busy[g]) begin
			nmis = nmis+1; if (nmis < 4) $display("board %0d: the forwarder model differs at %0t: send %b/%b busy %b/%b", g, $time, dut.sh_send, fwd_start[g], dut.sh_t!=0, fwd_busy[g]);
		end
	end endgenerate
	assign room0 = b[0].dut.fwd_room;
	integer i, k, t, e, n, worst, bad, lo, hi;
	real d, dmin, dmax, dsum;
	initial begin
		for (i=0; i<NB; i=i+1) begin acq[i]=0; narm[i]=0; tbusy[i]=0; ntx[i]=0; armt[i]=0; firsttx[i]=0; com_r[i]=0; end
		repeat (50) @(posedge clk[0]);
		hostbyte(0); hostbyte(20+NB-1); // IDs 0.., the last one NB-1
		hostbyte(122); hostbyte(0); hostbyte(8); // (8-sample events: quick to send)
		repeat (2000) @(posedge clk[0]);
		check("IDs: board 1 has ID 1, board 2 is the last", b[1].dut.myid==1 && b[2].dut.myid==2 && b[2].dut.imthelast && !b[1].dut.imthelast && b[0].dut.lastid==2);
		// arms over serial, with a few settings bytes right before some (so the 100 waits in board 0's forwarder)
		dmin=1e9; dmax=-1e9; dsum=0; n=0; bad=0;
		for (e=0; e<NSER; e=e+1) begin
			for (i=0; i<NB; i=i+1) narm[i]=0;
			repeat ($urandom%97) @(posedge clk[0]);
			if (e%3==1) begin hostbyte(127); hostbyte(8'd120); end
			if (e%3==2) begin hostbyte(124); hostbyte(0); hostbyte(127); hostbyte(8'd120); hostbyte(102); end
			hostbyte(100);
			repeat (2*400*NB + 3200) @(posedge clk[0]);
			for (i=0; i<NB; i=i+1) if (narm[i]!=1) bad=bad+1;
			$display("  arm %0d at %0t: %.2f %.2f clocks from the last board's", e, $time, (armt[0]-armt[NB-1])/20.0, (armt[1]-armt[NB-1])/20.0);
			for (i=0; i<NB-1; i=i+1) begin
				d = (armt[i]-armt[NB-1])/20.0; // (clocks; each board's own clock edge)
				if (d<dmin) dmin=d; if (d>dmax) dmax=d; dsum=dsum+d; n=n+1;
			end
		end
		$display("over serial (%0d arms)", n/(NB-1)); $display("over serial: board 0 and 1's arm minus the last board's: %.2f to %.2f clocks (mean %.2f)", dmin, dmax, dsum/n);
		check("every board armed once for every 100", bad==0);
		check("the boards arm within 4.5 clocks of the last one", dmin>-4.5 && dmax<4.5);
		// through a hat: bytes straight in, at once, with a request for board 0's event right after the 100
		direct=1; bad=0; dmin=1e9; dmax=-1e9; dsum=0; n=0; worst=0;
		for (e=0; e<NHAT; e=e+1) begin
			for (i=0; i<NB; i=i+1) narm[i]=0;
			repeat ($urandom%97) @(posedge clk[0]);
			ntx[0]=0;
			if (e%2) begin hostbyte(127); hostbyte(8'd120); hostbyte(124); hostbyte(0); end
			hostbyte(100); hostbyte(53); hostbyte(0); hostbyte(153); hostbyte(0); // (board 0 selected, its event)
			repeat (2*400*NB + 3500) @(posedge clk[0]);
			for (i=0; i<NB; i=i+1) if (narm[i]!=1) bad=bad+1;
			if (ntx[0]==0 || firsttx[0] < armt[0] + 2900*20.0) begin worst=worst+1; $display("event %0d: board 0 answered %0d bytes, the first at %.0f ns, armed at %.0f ns", e, ntx[0], firsttx[0], armt[0]); end
			for (i=0; i<NB-1; i=i+1) begin
				d = (armt[i]-armt[NB-1])/20.0;
				if (d<dmin) dmin=d; if (d>dmax) dmax=d; dsum=dsum+d; n=n+1;
			end
			t=0; while (b[0].dut.state != 0 && t<200000) begin @(posedge clk[0]); t=t+1; end // (the event sent)
			repeat (500) @(posedge clk[0]);
		end
		$display("through a hat: board 0 and 1's arm minus the last board's: %.2f to %.2f clocks (mean %.2f)", dmin, dmax, dsum/n);
		check("every board armed once for every 100 (hat)", bad==0);
		check("the boards arm within 4.5 clocks of the last one (hat)", dmin>-4.5 && dmax<4.5);
		check("board 0 sent the new event, not the one before the arm", worst==0);
		// a flood: more bytes than the FIFO holds, a 100 among them (the FIFO drops some; nothing that fast reaches a
		// board, but board 0 mustn't then wait for its arm for ever)
		flood=1; for (i=0; i<NB; i=i+1) narm[i]=0;
		for (i=0; i<10; i=i+1) hostbyte(127); hostbyte(100); for (i=0; i<4; i=i+1) hostbyte(102);
		flood=0; repeat (12000) @(posedge clk[0]);
		check("after a flood, board 0 armed", narm[0]==1);
		ntx[0]=0; hostbyte(100); hostbyte(53); hostbyte(0); hostbyte(153); hostbyte(0); repeat (2*400*NB + 3500) @(posedge clk[0]);
		check("and then answers an event request as before", ntx[0]>0);
		check("the forwarder model matches processor_slave and the transmitter at every clock", b[0].nmis==0 && b[1].nmis==0 && b[2].nmis==0);
		$display("errors: %0d", errors);
		$finish;
	end
endmodule
