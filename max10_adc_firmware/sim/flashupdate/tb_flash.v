// Simulation of the firmware update commands (see run.sh). Frames from the software are in pyframes.hex/.vh (gen_pyframes.py).
// Testbench: the decoder (serialprocessor.v) with flashupdate.v and models of the two flash IPs (flash_models.v),
// driven byte by byte as the host would over serial (1.5 Mbaud, 11 bits a byte: 367 clocks at 50 MHz).
`timescale 1ns/1ps
module tb;
	reg clk=0; always #10 clk=~clk;
	reg [7:0] rxData=0; reg rxReady=0;
	wire txStart; wire [7:0] txData;
	integer tbusy=0; wire txBusy = tbusy!=0;
	reg [7:0] rx [0:4095]; integer nrx=0;
	always @(negedge clk) begin // (between the decoder's clock edges, so there's no race with its blocking assignments)
		if (tbusy) tbusy <= tbusy-1;
		else if (txStart) begin rx[nrx] = txData; nrx = nrx+1; tbusy <= 360; end
	end
	wire serial_passthrough, newcomdata; wire [7:0] comdata;
	integer npassed=0;
	integer pbusy=0; // (the transmitter that passes bytes on: a start while it's sending is ignored)
	always @(negedge clk) begin
		if (pbusy) pbusy <= pbusy-1;
		else if (newcomdata) begin npassed = npassed+1; pbusy <= 360; end
	end
	reg pll=1;
	processor dut(.clk(clk), .pll_locked(pll), .clock_in(1'b0), .clk_adc(1'b0), .rxData(rxData), .rxReady(rxReady),
		.txBusy(txBusy), .txStart(txStart), .txData(txData), .ext_data_ready(1'b0), .wraddress_triggerpoint(12'd0),
		.ram_output1(8'd0), .ram_output2(8'd0), .ram_output3(8'd0), .ram_output4(8'd0), .digital_buffer1(8'd0),
		.trigDebug(1'b0), .adcdata(12'd0), .adcready(1'b0), .adcvalid(1'b0), .delaycounter(8'd0), .carrycounter(8'd0),
		.SPIstate(4'd0), .chip_id(64'd0), .trigratecounter(32'd0), .i2c_datard(8'd0), .i2c_busy(1'b0),
		.i2c_ackerror(1'b0), .adcramdata(12'd0), .usb_clk60(1'b0), .usb_txe_busy(1'b1), .usb_rxf(1'b1),
		.serial_passthrough(serial_passthrough), .newcomdata(newcomdata), .comdata(comdata));

	integer errors=0;
	task sendbyte(input [7:0] b); begin
		@(posedge clk); rxData <= b; rxReady <= 1; @(posedge clk); rxReady <= 0;
		repeat (365) @(posedge clk);
	end endtask
	task waitbytes(input integer n, input integer maxclocks); integer t; begin
		t=0; while (nrx<n && t<maxclocks) begin @(posedge clk); t=t+1; end
		repeat (2000) @(posedge clk);
	end endtask
	task check(input [8*90-1:0] what, input integer cond); begin
		if (!cond) begin errors=errors+1; $display("FAIL: %0s", what); end else $display("ok: %0s", what);
	end endtask
	// 162: the word address and word as 13 nibbles, then their Fletcher sum (s2, s1), as bytes 64-79, then pad bytes 40
	task sendframe(input [19:0] a, input [31:0] w, input integer corrupt, input integer pad, input integer nnib);
		reg [51:0] p; reg [7:0] s1, s2; reg [67:0] f; integer i; begin
		p = {a, w}; s1=0; s2=0;
		for (i=12; i>=0; i=i-1) begin s1 = s1 + p[i*4 +: 4]; s2 = s2 + s1; end
		f = {p, s2, s1};
		if (corrupt) f[20] = ~f[20];
		sendbyte(162);
		for (i=16; i>=17-nnib; i=i-1) sendbyte(8'h40 | f[i*4 +: 4]);
		for (i=0; i<pad; i=i+1) sendbyte(40);
	end endtask
	function integer sum16(input integer from, input integer n); integer i, s; begin
		s=0; for (i=from; i<from+n; i=i+1) s=s+rx[i]; sum16 = s & 16'hffff; end
	endfunction
	integer base, i;
	// Frames made by the software (libs/firmwareupdate.py frame()), to check it and the decoder agree
	reg [7:0] pybytes [0:4095]; reg [16:0] pyaddr [0:15]; reg [31:0] pyword [0:15];
	initial $readmemh("pyframes.hex", pybytes);
`include "pyframes.vh"
	task status; begin
		base=nrx; sendbyte(160); waitbytes(base+14, 200000);
		$display("  status: v%0d started %0d marker %0d msm %b prev %h %h inreg %b csr %h erase %0d wrok %0d wrbad %0d wrfail %0d",
			rx[base], rx[base+1][7], rx[base+1][6], rx[base+1][3:0], rx[base+2], rx[base+3], rx[base+4], rx[base+5],
			rx[base+6], rx[base+7]|(rx[base+8]<<8), rx[base+9]|(rx[base+10]<<8), rx[base+11]);
		check("status sum", nrx==base+14 && sum16(base,12)==(rx[base+12]|(rx[base+13]<<8)));
	end endtask
	function [31:0] word(input integer at); word = {rx[at+3], rx[at+2], rx[at+1], rx[at]}; endfunction
	task readwords(input [16:0] a, input integer n); begin
		base=nrx; sendbyte(163); sendbyte(a[16]); sendbyte(a[15:8]); sendbyte(a[7:0]); sendbyte(n);
		waitbytes(base+4*n+2, 4*n*400+200000);
		check("read reply length and sum", nrx==base+4*n+2 && sum16(base,4*n)==(rx[base+4*n]|(rx[base+4*n+1]<<8)));
	end endtask

	initial begin
		#1; // (after the flash model has set its contents)
`ifdef BOOTTEST
		dut.flashupdate1.ufmflash1.mem[0] = 32'h48415353; dut.flashupdate1.ufmflash1.mem[8192] = 32'h0;
		dut.flashupdate1.dualboot1.msm = `BOOTTEST; dut.flashupdate1.dualboot1.p1 = 8'h4c; dut.flashupdate1.dualboot1.p2 = 8'h21; dut.flashupdate1.dualboot1.inreg = 2'b10;
`endif
		dut.flashupdate1.ufmflash1.WRITE_CYCLES = 15250; // (305 us)
		dut.flashupdate1.ufmflash1.ERASE_CYCLES = 50000; // (1 ms, not 350: shorter for the simulation)
		repeat (70000) @(posedge clk);
		sendbyte(0); sendbyte(30); // (ID 0, active)
		check("active board", serial_passthrough===1'b0);
		status;
`ifdef BOOTTEST
		check("started, marker read", rx[base+1][7]==1 && rx[base+1][6]==1);
		check("the state, previous states and input register read", rx[base+1][3:0]==`BOOTTEST && rx[base+2]==8'h4c && rx[base+3]==8'h21 && rx[base+4]==2);
		if (`BOOTTEST==4'b0010) check("image 0 at power-up with the marker: rebooted into image 1", dut.flashupdate1.dualboot1.nreconfig==1 && dut.flashupdate1.dualboot1.reconfig_sel==2'b11);
		else check("image 0 after image 1 failed: stays", dut.flashupdate1.dualboot1.nreconfig==0);
		$display("errors: %0d (flash model %0d)", errors, dut.flashupdate1.ufmflash1.errors); $finish;
`endif
		check("version 1, started, no marker, msm 0010", rx[base]==1 && rx[base+1]==8'h82 && dut.flashupdate1.dualboot1.nreconfig==0);
		check("the input register read", rx[base+4]==0);
		// the PLL loses lock for a moment: no start-up checks again (they were done), and no reboot
		pll = 0; repeat (200) @(posedge clk); pll = 1; repeat (70000) @(posedge clk);
		sendbyte(30); status;
		check("after the PLL lost lock: started, msm still 0010, no reboot", rx[base+1]==8'h82 && dut.flashupdate1.dualboot1.nreconfig==0 && dut.flashupdate1.st==5);

		// erase
		base=nrx; sendbyte(161); sendbyte(3); sendbyte(252); waitbytes(base+1, 300000);
		check("erase sector 3 replies 1", nrx==base+1 && rx[base]==1 && dut.flashupdate1.ufmflash1.nerases==1);
		base=nrx; sendbyte(161); sendbyte(5); sendbyte(250); waitbytes(base+1, 300000);
		check("erase sector 5 refused (2)", nrx==base+1 && rx[base]==2 && dut.flashupdate1.ufmflash1.nerases==1);
		base=nrx; sendbyte(161); sendbyte(3); sendbyte(0); waitbytes(base+1, 300000);
		check("erase with a bad complement refused (2)", nrx==base+1 && rx[base]==2 && dut.flashupdate1.ufmflash1.nerases==1);
		dut.flashupdate1.ufmflash1.mem[29184] = 32'h0; // (sector 4 not erased yet)
		base=nrx; sendbyte(161); sendbyte(4); sendbyte(251); waitbytes(base+1, 300000);
		check("erase sector 4 replies 1", nrx==base+1 && rx[base]==1 && dut.flashupdate1.ufmflash1.nerases==2 && dut.flashupdate1.ufmflash1.mem[29184]==32'hffffffff);

		// writes, back to back with 44 pad bytes each
		for (i=0; i<6; i=i+1) sendframe(8192+i, 32'h12345678 ^ (i*32'h01010101), 0, 44, 17);
		check("6 words written", dut.flashupdate1.ufmflash1.nwrites==6);
		readwords(8192, 7);
		for (i=0; i<6; i=i+1) check("word read back", word(base+4*i)==(32'h12345678 ^ (i*32'h01010101)));
		check("unwritten word reads ffffffff", word(base+24)==32'hffffffff);
		// a corrupt frame, a frame for image 0, and a frame cut short (its last nibble lost: the 160 after it is a command)
		sendframe(8200, 32'h0, 1, 44, 17);
		sendframe(44032, 32'h0, 0, 44, 17);
		sendframe(8201, 32'h0, 0, 0, 16);
		status;
		check("those 3 refused, none written", rx[base+9]==3 && rx[base+7]==6 && dut.flashupdate1.ufmflash1.nwrites==6);
		readwords(8200, 2);
		check("still ffffffff", word(base)==32'hffffffff && word(base+4)==32'hffffffff);
		// too little padding: the next 162 comes while the flash writes, so it's dropped, and its nibbles do nothing
		sendframe(8210, 32'haaaa5555, 0, 5, 17);
		sendframe(8211, 32'h5555aaaa, 0, 44, 17);
		readwords(8210, 2);
		check("the first written, the one sent too soon lost (the host reads back)", word(base)==32'haaaa5555 && word(base+4)==32'hffffffff);
		// 64 words, the most for one read
		readwords(44032, 64);
		check("image 0 reads", word(base)==(32'h0F1E2D3C ^ 44032) && word(base+252)==(32'h0F1E2D3C ^ (44032+63)));
		// the software's frames
		for (i=0; i<NPY*18; i=i+1) begin sendbyte(pybytes[i]); if (i%18==17) repeat (48) sendbyte(40); end
		for (i=0; i<NPY; i=i+1) begin readwords(pyaddr[i], 1); check("the software's frame written", word(base)==pyword[i]); end
		// the marker, in UFM1 (sector 1)
		base=nrx; sendbyte(161); sendbyte(1); sendbyte(254); waitbytes(base+1, 300000);
		check("erase sector 1 replies 1", nrx==base+1 && rx[base]==1);
		sendframe(0, 32'h48415353, 0, 44, 17);
		readwords(0, 1);
		check("marker written", word(base)==32'h48415353);
		// not the active board: no replies, and no writes, but the bytes are passed on
		sendbyte(31);
		check("passthrough", serial_passthrough===1'b1);
		base=nrx; i=npassed; sendbyte(160); sendbyte(161); sendbyte(2); sendbyte(253); sendframe(8300, 32'h0, 0, 44, 17);
		sendbyte(163); sendbyte(0); sendbyte(8300>>8); sendbyte(8300&255); sendbyte(1); waitbytes(base+1, 100000);
		$display("  replies %0d writes %0d erases %0d passed on %0d", nrx-base, dut.flashupdate1.ufmflash1.nwrites, dut.flashupdate1.ufmflash1.nerases, npassed-i);
		check("no reply, nothing done, passed on", nrx==base && dut.flashupdate1.ufmflash1.nwrites==8+NPY && dut.flashupdate1.ufmflash1.nerases==3 && npassed-i==1+3+18+5);
		sendbyte(30);
		// reboot
		base=nrx; sendbyte(164); sendbyte(1); sendbyte(0); repeat(5000) @(posedge clk);
		check("reboot with a bad complement ignored", dut.flashupdate1.dualboot1.nreconfig==0);
		sendbyte(164); sendbyte(1); sendbyte(254); repeat(20000) @(posedge clk);
		check("reboot into image 1", dut.flashupdate1.dualboot1.nreconfig==1 && dut.flashupdate1.dualboot1.reconfig_sel==2'b11 && dut.flashupdate1.dualboot1.ignored==0 && nrx==base);
		$display("errors: %0d (flash model %0d)", errors, dut.flashupdate1.ufmflash1.errors);
		$finish;
	end
endmodule
