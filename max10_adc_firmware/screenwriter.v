// Draws the OLED's waveform straight into the screen memory (dpram2: 1024 bytes, address {band, column}: 8 bands of 8
// rows from the top, 128 columns), which writes data at addr on every clock once active is set (it is the memory's
// write enable, and also switches the OLED from its start screen to the memory). Each time req toggles, it draws
// column col for a height h (as the 128-column buffer before v33 held it: 63 minus the sample's top 6 bits), one band
// a clock. The board's ID marks (top band: 0xfa in the even columns c with c/2 <= myid) are drawn with each column, and
// in all their columns once active is set or myid changes. (Before v33 a 128 x 6 bit buffer held every column and was
// redrawn continuously: about 1,000 logic elements, as the FPGA has no M9K left for it.)
// Between draws addr and data stay put, so the memory just writes the same byte again.
module screenwriter(
	input clk,
	input req,          // toggled to draw a column
	input [6:0] col,    // which column (held until the next toggle)
	input [5:0] h,      // its height
	input [7:0] myid,   // the board's ID, for the marks
	input active,       // the memory is being written
	output reg [9:0] addr = 10'd0,
	output reg [7:0] data = 8'd0
);

reg ack = 0;            // req, once taken
reg [6:0] c = 0;        // the column being drawn
reg [5:0] hh = 0;       // its height
reg [3:0] band = 4'd8;  // the band being drawn, 8 when idle
reg markbusy = 0;       // drawing the ID marks
reg [6:0] markcol = 0;  // the next column for them
reg [7:0] lastid = 0;
reg lastactive = 0;

// a band's byte for height hb: rows (from the band's bottom) up to the height are lit (as before v33)
function [7:0] bandbyte(input [5:0] hb, input [2:0] row); // row: 7 for the top band, 0 for the bottom one
	integer b;
	begin
		bandbyte = 8'h00;
		if ({1'b0,hb} >= 7'd8*(row+7'd1)) bandbyte = 8'hff;
		else if ({1'b0,hb} >= 7'd8*row) begin
			for (b=0; b<8; b=b+1) if (hb[2:0] > b) bandbyte[b] = 1'b1;
		end
	end
endfunction

wire markhere = (myid >= {2'b00, c[6:1]}) && !c[0]; // c gets an ID mark in the top band

always @(posedge clk) begin
	if (band != 4'd8) begin // drawing a column, a band a clock
		addr <= {band[2:0], c};
		data <= (band == 4'd0 && markhere) ? 8'hfa : bandbyte(hh, 3'd7 - band[2:0]);
		band <= band + 4'd1;
	end
	else if (req != ack) begin // a new column
		ack <= req;
		c <= col;
		hh <= h;
		band <= 4'd0;
	end
	else if (markbusy) begin // the ID marks, between columns
		if (myid >= {2'b00, markcol[6:1]}) begin
			addr <= {3'd0, markcol};
			data <= 8'hfa;
		end
		if (markcol == 7'd126) markbusy <= 0;
		else markcol <= markcol + 7'd2;
	end
	lastactive <= active;
	lastid <= myid;
	if (active && (!lastactive || myid != lastid)) begin // (re)draw all the marks
		markbusy <= 1;
		markcol <= 7'd0;
	end
	if (!active) begin addr <= 10'd0; data <= 8'd0; end // (so the first write, once active, is a blank byte at 0)
end

endmodule
