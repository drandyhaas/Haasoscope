`timescale 1ns/1ps
// Simulates oscillo.v's writes to the sample RAM (firmware 38): each event, read from where serialprocessor.v starts
// (wraddress_triggerpoint - triggerpoint), must be in time order, and its last sample must be the acquisition's last
// write. The ADC inputs are an 8-bit ramp, one count a clock, and the RAM has 256 addresses (ram_width 8): every
// sample must be the ramp one step (2^downsample counts) on from the one before, and written one sample period later.
// Events of the whole RAM and of 200 samples, at each downsampling, the trigger coming at a random time after each
// start (at any phase of the downsample count). The RAM is modelled twice, taking its inputs on the falling edge of the
// ADC clock and on the rising one, so the check doesn't depend on which.
// Before v38: the RAM wrote once more after the last sample, at the next address, data one ADC clock newer (with the
// whole RAM read, the event's oldest sample); the count before the trigger went one over at downsample 0; and a trigger
// in a clock with a write wasn't counted (the acquisition then ran a sample longer than the event read out: with the
// whole RAM read, its first sample was its newest). Prints "errors: 0" when all is well.
module tb;
reg clk=0, clk_flash=0;
always #10 clk=~clk; // 50 MHz
always #4 clk_flash=~clk_flash; // 125 MHz (the ADCs' clock)
localparam RW=8;
reg [7:0] ramp=0; always @(posedge clk_flash) ramp<=ramp+1;
reg startTrigger=0;
reg [7:0] downsample=0;
reg [7:0] nsmp=0; // (0: the whole RAM)
reg trig=0;
wire [7:0] dout1, dout2, dout3, dout4;
wire [RW-1:0] wraddress, wtp;
wire Acquiring, data_ready;
oscillo #(.ram_width(RW)) dut(.clk(clk), .startTrigger(startTrigger), .clk_flash(clk_flash), .clk_flash2(clk_flash),
	.data_flash1(ramp), .data_flash2(ramp), .data_flash3(ramp), .data_flash4(ramp), .trig_in({trig, 1'b0}), .rden(1'b0), .rdaddress({RW{1'b0}}),
	.data_ready(data_ready), .wraddress_triggerpoint(wtp), .imthelast(1'b1), .imthefirst(1'b1), .rollingtrigger(1'b0),
	.triggerpoint(8'd4), .downsample(downsample), .trigthresh(8'd0), .trigthreshtwo(8'd0), .trigchannels(4'd0),
	.triggertype(4'd0), .triggertot({(RW+1){1'b0}}), .clk_spi(1'b0), .SPIsend(1'b0), .SPIsenddata(16'd0),
	.wraddress(wraddress), .Acquiring(Acquiring), .dout1(dout1), .dout2(dout2), .dout3(dout3), .dout4(dout4),
	.highres(1'b0), .ext_trig_in(1'b0), .use_ext_trig(1'b0), .nsmp(nsmp), .spareleft(1'b0), .ext_trig_delay(5'd0),
	.noselftrig(1'b1), .nselftrigcoincidentreq(2'd0), .selftrigtempholdtime(8'd0), .allowsamechancoin(1'b0),
	.trigratecountreset(1'b0)); // (noselftrig: the trigger is trig_in[1])

// The two RAM models: on the falling edge they take what the rising edge before set; on the rising edge, what was
// there just before it (the values the last rising edge set). Each keeps when each address was last written, and the
// last address written.
reg [7:0] memf[0:255], memr[0:255];
time tf[0:255], tr[0:255];
reg [RW-1:0] lastf, lastr;
reg [RW-1:0] a_r; reg [7:0] d_r; reg we_r=0;
always @(negedge clk_flash) if (Acquiring) begin memf[wraddress]=dout1; tf[wraddress]=$time; lastf=wraddress; end
always @(posedge clk_flash) begin
	if (we_r) begin memr[a_r]=d_r; tr[a_r]=$time; lastr=a_r; end
	#1 a_r=wraddress; d_r=dout1; we_r=Acquiring; // (after the rising edge's updates)
end

integer errors=0, nbad=0, nevbad=0, nacq=0;
integer i, n, dif, step, bad1;
reg [RW-1:0] st, ad, an;
time dt;
task checkevent(input integer which);
	begin
		bad1=0; st=(wtp-8'd4)&8'hff; // (the readout start)
		n = nsmp ? nsmp : 256;
		ad = st+n-1;
		if ((which ? lastr : lastf) != ad) begin
			bad1=bad1+1;
			if (nbad+bad1<=4) $display("  downsample %0d, %0d samples, RAM written on the %s edge: its last write was at %0d, not the event's last sample (%0d)",
				downsample, n, which ? "rising" : "falling", which ? lastr : lastf, ad);
		end
		for (i=0; i<n-1; i=i+1) begin
			ad=st+i; an=st+i+1;
			dif = which ? (memr[an] - memr[ad] + 256) % 256 : (memf[an] - memf[ad] + 256) % 256;
			dt = which ? tr[an] - tr[ad] : tf[an] - tf[ad];
			if (dif!=step || dt!=8*step) begin
				bad1=bad1+1;
				if (nbad+bad1<=4) $display("  downsample %0d, %0d samples, RAM written on the %s edge: sample %0d of the event (address %0d) is %0d on from the one before, written %0d ns later (one step: %0d, %0d ns)",
					downsample, n, which ? "rising" : "falling", i+1, an, dif, dt, step, 8*step);
			end
		end
		nbad=nbad+bad1; nevbad=nevbad+(bad1>0);
	end
endtask
always @(posedge data_ready) begin
	#20 step = 1<<downsample; // (the rising-edge model has taken its last write by then)
	checkevent(0); checkevent(1);
end
// Registers with no initial value power up as 0 in the FPGA; in the simulation they would stay X
initial begin
	dut.startAcquisition=0; dut.startAcquisition1=0; dut.startAcquisition2=0; dut.Acquiring=0;
	dut.wraddress=0; dut.downsamplecounter=0; dut.highrescounter=0; dut.highres1=0; dut.highres2=0; dut.highres3=0;
	dut.highres4=0; dut.dout1=0; dut.dout2=0; dut.dout3=0; dut.dout4=0; dut.downsample2=0; dut.nsmp2=0; dut.triggertype2=0;
end

integer d, k, w, nstart, ds[0:6];
initial begin
	ds[0]=0; ds[1]=1; ds[2]=2; ds[3]=3; ds[4]=5; ds[5]=6; ds[6]=7;
	for (w=0; w<2; w=w+1) for (d=0; d<7; d=d+1) begin
		downsample=ds[d]; nsmp = w ? 8'd200 : 8'd0;
		#5000; // (settings are changed well before an acquisition starts, as the software does)
		nbad=0; nevbad=0; nstart=(ds[d]>=5) ? 8 : 40;
		for (k=0; k<nstart; k=k+1) begin
			#($urandom%200); // (a start at any phase of the downsample count)
			@(posedge clk) startTrigger<=1; @(posedge clk) startTrigger<=0;
			#(100 + ($urandom % (8*(16<<ds[d])))) trig=1; // (the trigger: after the samples before it, at any phase)
			wait(!data_ready); wait(data_ready); #100 trig=0;
			nacq=nacq+1;
		end
		if (nbad) begin errors=errors+1; $display("FAIL downsample %0d, %0d samples: %0d samples out of place, in %0d checks of %0d acquisitions (each checked with both RAM models)", ds[d], nsmp ? nsmp : 256, nbad, nevbad, nstart); end
		else $display("ok   downsample %0d, %0d samples: every event in time order, its last sample the RAM's last write, in %0d acquisitions, with both RAM models", ds[d], nsmp ? nsmp : 256, nstart);
	end
	$display("%0d acquisitions, errors: %0d", nacq, errors);
	$finish;
end
initial begin #2000000000; $display("timeout, errors: 1"); $finish; end
endmodule
