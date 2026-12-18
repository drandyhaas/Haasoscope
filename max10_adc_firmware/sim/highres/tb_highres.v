`timescale 1ns/1ps
// Simulates oscillo.v's averaging (highres) and downsampling as acquisitions start (firmware 37). With the same value
// on every ADC input, every sample written to the RAM while acquiring must be that value, with averaging on or off and
// any downsampling. The trigger comes at once (as with a high trigger rate), so each event's first sample is the first
// one written. Before v37, an acquisition that started in a cycle where the downsample count was due stored a partial
// sum there: one sample, shifted as 2^downsample (a quarter of the value at downsample 2). Prints "errors: 0" when
// all is well.
module tb;
reg clk=0, clk_flash=0;
always #10 clk=~clk; // 50 MHz
always #4 clk_flash=~clk_flash; // 125 MHz (the ADCs' clock)
localparam RW=8;
localparam [7:0] V=8'd200;
reg startTrigger=0;
reg [7:0] downsample=0;
reg highres=0;
wire [7:0] dout1, dout2, dout3, dout4;
wire [RW-1:0] wraddress, wtp;
wire Acquiring, data_ready;
oscillo #(.ram_width(RW)) dut(.clk(clk), .startTrigger(startTrigger), .clk_flash(clk_flash), .clk_flash2(clk_flash),
	.data_flash1(V), .data_flash2(V), .data_flash3(V), .data_flash4(V), .trig_in(2'b10), .rden(1'b0), .rdaddress({RW{1'b0}}),
	.data_ready(data_ready), .wraddress_triggerpoint(wtp), .imthelast(1'b1), .imthefirst(1'b1), .rollingtrigger(1'b0),
	.triggerpoint(8'd4), .downsample(downsample), .trigthresh(8'd0), .trigthreshtwo(8'd0), .trigchannels(4'd0),
	.triggertype(4'd0), .triggertot({(RW+1){1'b0}}), .clk_spi(1'b0), .SPIsend(1'b0), .SPIsenddata(16'd0),
	.wraddress(wraddress), .Acquiring(Acquiring), .dout1(dout1), .dout2(dout2), .dout3(dout3), .dout4(dout4),
	.highres(highres), .ext_trig_in(1'b0), .use_ext_trig(1'b0), .nsmp(8'd20), .spareleft(1'b0), .ext_trig_delay(5'd0),
	.noselftrig(1'b1), .nselftrigcoincidentreq(2'd0), .selftrigtempholdtime(8'd0), .allowsamechancoin(1'b0),
	.trigratecountreset(1'b0)); // (noselftrig: the trigger is trig_in[1], high throughout)

// The RAM takes dout and wraddress at each clk_flash edge while acquiring: look at them half a cycle before
integer errors=0, nbad=0, nwritten=0, nacq=0;
reg [RW-1:0] lastaddr;
always @(negedge clk_flash) if (Acquiring) begin
	nwritten=nwritten+1;
	if (dout1!==V || dout2!==V || dout3!==V || dout4!==V) begin
		nbad=nbad+1;
		if (nbad<=3) $display("  downsample %0d, averaging %0d: wrote %0d %0d %0d %0d at address %0d, not %0d", downsample,
			highres, dout1, dout2, dout3, dout4, wraddress, V);
	end
end

// Registers with no initial value power up as 0 in the FPGA; in the simulation they would stay X
initial begin
	dut.startAcquisition=0; dut.startAcquisition1=0; dut.startAcquisition2=0; dut.Acquiring=0; dut.PreOrPostAcquiring=0;
	dut.wraddress=0; dut.downsamplecounter=0; dut.highrescounter=0; dut.highres1=0; dut.highres2=0; dut.highres3=0;
	dut.highres4=0; dut.dout1=0; dut.dout2=0; dut.dout3=0; dut.dout4=0; dut.downsample2=0; dut.nsmp2=0; dut.triggertype2=0;
end

integer d, h, k, nstart, ds[0:6];
initial begin
	ds[0]=0; ds[1]=1; ds[2]=2; ds[3]=3; ds[4]=5; ds[5]=6; ds[6]=7;
	for (h=0; h<2; h=h+1) for (d=0; d<7; d=d+1) begin
		highres=h; downsample=ds[d];
		#5000; // (settings are changed well before an acquisition starts, as the software does)
		nbad=0; nwritten=0; nstart=ds[d]>=5 ? 400 : 40; // (enough starts to come at the count's every phase)
		for (k=0; k<nstart; k=k+1) begin
			#($urandom%200); // (a start at any phase of the downsample count)
			@(posedge clk) startTrigger<=1; @(posedge clk) startTrigger<=0;
			wait(!data_ready); wait(data_ready);
			nacq=nacq+1;
		end
		if (nbad) begin errors=errors+1; $display("FAIL downsample %0d, averaging %0d: %0d of %0d writes wrong in %0d acquisitions",
			ds[d], h, nbad, nwritten, nstart); end
		else $display("ok   downsample %0d, averaging %0d: %0d writes in %0d acquisitions", ds[d], h, nwritten, nstart);
	end
	$display("%0d acquisitions, errors: %0d", nacq, errors);
	$finish;
end
initial begin #100000000; $display("timeout, errors: 1"); $finish; end
endmodule
