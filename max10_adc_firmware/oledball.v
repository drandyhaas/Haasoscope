// The OLED's start screen, shown until the first event is read out (it replaced the "Haasoscope" text in v33): a game
// of pong that plays itself. A 4x4 ball bounces between two paddles, which follow it, over a dashed centre line. It
// moves a pixel every 8 frames (the screen is redrawn about 500 times a second: about 60 steps a second), so it also
// shows that the FPGA is running.
// pix is the byte for screen address addr, in the layout SSD1306.vhd sends: addr[6:0] the column from the left,
// addr[9:7] the band of 8 rows from the top, bit 7 the band's top row. frameend: high for a clock after each frame.
module oledball(
	input clk,
	input [9:0] addr,
	input frameend,
	output reg [7:0] pix
);

reg [6:0] bx = 7'd40; // the ball's left column: 2-122 (the paddles are columns 0-1 and 126-127)
reg [5:0] by = 6'd10; // its top row: 0-60
reg dx = 1'b1, dy = 1'b1; // moving right, down
reg [2:0] frames = 3'd0;

always @(posedge clk) if (frameend) begin
	frames <= frames + 3'd1;
	if (frames == 3'd7) begin // a step; at an edge it turns round (and stays there for this step)
		if (dx) begin if (bx == 7'd122) dx <= 1'b0; else bx <= bx + 7'd1; end
		else begin if (bx == 7'd2) dx <= 1'b1; else bx <= bx - 7'd1; end
		if (dy) begin if (by == 6'd60) dy <= 1'b0; else by <= by + 6'd1; end
		else begin if (by == 6'd0) dy <= 1'b1; else by <= by - 6'd1; end
	end
end

// the paddles: 12 rows, centred on the ball, kept on the screen
wire [5:0] py = (by < 6'd4) ? 6'd0 : (by > 6'd56) ? 6'd52 : by - 6'd4;

wire [6:0] x = addr[6:0];
wire [6:0] xb = x - bx; // (wraps to a large number left of the ball)
wire inballx = xb < 7'd4;
wire inpaddlex = (x < 7'd2) || (x > 7'd125);
integer i;
reg [5:0] y, yb, yp;
always @(*) begin
	for (i = 0; i < 8; i = i + 1) begin
		y = {addr[9:7], 3'd7 - i[2:0]}; // the row of bit i
		yb = y - by;
		yp = y - py;
		pix[i] = (inballx && yb < 6'd4) || (inpaddlex && yp < 6'd12) || (x == 7'd63 && !y[2]); // ball, paddles, net
	end
end

endmodule
