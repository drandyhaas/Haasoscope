// from http://www.sparxeng.com/blog/software/communicating-with-your-cyclone-ii-fpga-over-serial-port-part-3-number-crunching

module processor_slave(clk, rxReady, rxData, txBusy, txStart, txData, readdata, newgotdata, gotdata);
  input clk;
  input[7:0] rxData;
  input rxReady;
  input txBusy;
  output reg txStart;
  output reg[7:0] txData;
  output reg[7:0] readdata;//first byte we got
  input newgotdata;//from other processor
  input[7:0] gotdata;
  
  // Passes the command bytes the processor hands over (newgotdata, gotdata) on to the next board, in order. They wait
  // in an 8-byte FIFO while the transmitter is busy: it held one byte, and a byte that came in while it waited was
  // dropped. The forwarding falls behind by a few clocks per byte of a burst (both ends send 11 bits per byte), so a
  // few bytes are plenty. A byte is taken when newgotdata rises (it is high for one clock per byte).
  // (rxReady/rxData, from the next board's direction, aren't used. The memory blocks are all taken.)
  reg [7:0] fifo [0:7];
  reg [2:0] wp=0, rp=0; // write and read pointers; empty when equal (it can hold 7)
  reg newgotdata_prev=0;
  reg sending=0; // a byte was just handed to the transmitter, which isn't busy yet

  initial begin
    txStart = 0;
    readdata = 0;
  end

  always @(posedge clk) begin
    newgotdata_prev <= newgotdata;
    if (newgotdata && !newgotdata_prev && (wp+3'd1)!=rp) begin
      fifo[wp] <= gotdata;
      wp <= wp+3'd1;
    end
    if (sending) begin
      txStart <= 0;
      sending <= 0;
    end
    else if (!txBusy && wp!=rp) begin
      txData <= fifo[rp];
      txStart <= 1;
      rp <= rp+3'd1;
      sending <= 1;
    end
    if (rxReady) readdata <= rxData;
  end
endmodule
