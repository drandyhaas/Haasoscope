// Behavioural models of the dual boot IP (dualboot/) and the On-Chip Flash IP (ufmflash/), for tb_flash.v (see run.sh).
// Behavioural stand-ins for the encrypted dual boot IP and the On-Chip Flash IP, for simulating flashupdate.v and the
// decoder with Icarus. They follow the IPs' Avalon interfaces as generated (and the flash data controller's source):
// writes hold waitrequest until programmed, a write to a protected sector fails at once, an erase runs from a control
// register write with a sector number, and flash bits only go 1->0 when programmed.
`timescale 1ns/1ps
module ufmflash(input clock, input reset_n, input [16:0] avmm_data_addr, input avmm_data_read,
	input [31:0] avmm_data_writedata, input avmm_data_write, output reg [31:0] avmm_data_readdata,
	output avmm_data_waitrequest, output reg avmm_data_readdatavalid, input [3:0] avmm_data_burstcount,
	input avmm_csr_addr, input avmm_csr_read, input [31:0] avmm_csr_writedata, input avmm_csr_write,
	output [31:0] avmm_csr_readdata);
	reg [31:0] mem [0:79871];
	reg [4:0] wp = 5'b11111;
	reg [1:0] busy = 0; reg rpass=0, wpass=0, epass=0;
	reg ctrlacc=0;
	integer wcount=0, ecount=0, i;
	integer WRITE_CYCLES = 300, ERASE_CYCLES = 3000;
	reg [1:0] wst=0; reg [16:0] waddr; reg [31:0] wdat;
	reg [1:0] rst=0; reg [16:0] raddr;
	reg [2:0] esec=0;
	integer errors=0, nwrites=0, nerases=0;
	function [2:0] sectorof(input [16:0] a);
		sectorof = a<4096 ? 3'd1 : a<8192 ? 3'd2 : a<29184 ? 3'd3 : a<44032 ? 3'd4 : 3'd5;
	endfunction
	function [16:0] secstart(input [2:0] s);
		secstart = s==1 ? 0 : s==2 ? 4096 : s==3 ? 8192 : s==4 ? 29184 : 44032;
	endfunction
	function [16:0] secend(input [2:0] s);
		secend = s==1 ? 4095 : s==2 ? 8191 : s==3 ? 29183 : s==4 ? 44031 : 79871;
	endfunction
	initial for (i=0; i<79872; i=i+1) mem[i] = (i>=44032) ? (32'h0F1E2D3C ^ i) : 32'hffffffff;
	assign avmm_data_waitrequest = (avmm_data_write && wst!=2'd3) || (avmm_data_read && rst==2'd0);
	always @(posedge clock) begin
		// writes
		case (wst)
			0: if (avmm_data_write) begin
				waddr <= avmm_data_addr; wdat <= avmm_data_writedata;
				if (sectorof(avmm_data_addr)!=5 && !wp[sectorof(avmm_data_addr)-1] && busy==0) begin wst<=1; wcount<=WRITE_CYCLES; busy<=2; end
				else begin wst<=3; wpass<=0; end
			end
			1: begin
				if (avmm_data_addr!==waddr || avmm_data_writedata!==wdat || !avmm_data_write) begin
					errors=errors+1; $display("%t ufmflash: write changed or dropped while waitrequest", $time); end
				if (wcount==0) begin mem[waddr] <= mem[waddr] & wdat; wpass<=1; busy<=0; wst<=3; nwrites=nwrites+1; end
				else wcount<=wcount-1;
			end
			3: if (!avmm_data_write) wst<=0;
			default: wst<=0;
		endcase
		// reads
		avmm_data_readdatavalid <= 0;
		case (rst)
			0: if (avmm_data_read) begin raddr<=avmm_data_addr; rst<=1; end
			1: rst<=2;
			2: begin avmm_data_readdatavalid<=1; avmm_data_readdata<=mem[raddr]; rpass<=1; rst<=3; end
			3: if (!avmm_data_read) rst<=0;
		endcase
		// control register
		if (avmm_csr_read) ctrlacc <= avmm_csr_addr;
		if (avmm_csr_write && avmm_csr_addr) begin
			wp <= avmm_csr_writedata[27:23];
			if (avmm_csr_writedata[19:0]!=20'hfffff) begin errors=errors+1; $display("%t ufmflash: page erase asked", $time); end
			if (avmm_csr_writedata[31:28]!=4'hf) begin errors=errors+1; $display("%t ufmflash: control bits 31:28 not 1s", $time); end
			if (avmm_csr_writedata[22:20]!=3'd7 && busy==0) begin
				esec = avmm_csr_writedata[22:20];
				if (esec>=1 && esec<=4 && !avmm_csr_writedata[23+esec-1]) begin busy<=1; ecount<=ERASE_CYCLES; end
				else epass<=0;
			end
		end
		if (busy==1) begin
			if (ecount==0) begin
				for (i=secstart(esec); i<=secend(esec); i=i+1) mem[i] = 32'hffffffff;
				epass<=1; busy<=0; nerases=nerases+1;
			end
			else ecount<=ecount-1;
		end
	end
	assign avmm_csr_readdata = ctrlacc ? {2'b00, 2'b11, wp, 23'h7fffff} : {22'h3fffff, 5'b10000, epass, wpass, rpass, busy};
endmodule

module dualboot(input clk, input nreset, input [2:0] avmm_rcv_address, input avmm_rcv_read,
	input [31:0] avmm_rcv_writedata, input avmm_rcv_write, output reg [31:0] avmm_rcv_readdata);
	// As the IP declares its Avalon slave: a read has one wait state, and its data is there only in the read's second
	// clock (read held longer starts another read, whose first clock gives 0). Busy rises a few clocks after a write.
	reg [3:0] msm = 4'b0010;  // (set by the testbench)
	reg [7:0] p1 = 8'h00, p2 = 8'h00;
	reg [1:0] inreg = 0;
	integer busycnt = 0, ignored = 0, nreconfig = 0, startin = 0, startlen = 0;
	reg [1:0] reconfig_sel = 0;
	reg [31:0] r4=0, r5=0, r6=0, r7=0;
	reg rphase = 0;
	reg [3:0] pend = 0;
	always @(posedge clk) begin
		rphase <= avmm_rcv_read ? ~rphase : 1'b0;
		if (startin) begin startin <= startin-1; if (startin==1) begin busycnt <= startlen;
			if (pend[0]) r4 <= {15'd0, msm, 13'd0};
			if (pend[1]) r5 <= {24'd0, p1};
			if (pend[2]) r6 <= {24'd0, p2};
			if (pend[3]) r7 <= {30'd0, inreg};
		end end
		else if (busycnt) busycnt <= busycnt-1;
		if (avmm_rcv_write) case (avmm_rcv_address)
			3'd0: if (avmm_rcv_writedata[0]) begin
				if (busycnt || startin) ignored = ignored+1;
				else begin nreconfig = nreconfig+1; reconfig_sel = inreg; end
			end
			3'd1: if (busycnt==0 && startin==0) begin inreg <= avmm_rcv_writedata[1:0]; startin <= 6; startlen <= 30; pend <= 0; end
			      else ignored = ignored+1;
			3'd2: begin pend <= avmm_rcv_writedata[3:0]; startin <= 6; startlen <= 400; end
			default: ;
		endcase
	end
	always @* if (!(avmm_rcv_read && rphase)) avmm_rcv_readdata = 32'd0;
	else case (avmm_rcv_address)
		3'd3: avmm_rcv_readdata = {31'd0, busycnt!=0 || startin!=0};
		3'd4: avmm_rcv_readdata = r4;
		3'd5: avmm_rcv_readdata = r5;
		3'd6: avmm_rcv_readdata = r6;
		3'd7: avmm_rcv_readdata = r7;
		default: avmm_rcv_readdata = 32'd0;
	endcase
endmodule
