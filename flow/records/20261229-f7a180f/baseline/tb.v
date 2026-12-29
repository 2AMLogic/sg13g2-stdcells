`timescale 1ns/1ps
// Applies one vector per 10 ns cycle, 1000 cycles from t = 0. The first vector is
// applied at t = 0, so the recorded window starts in that vector's state: toggles cover the
// transitions between consecutive vectors, not the one from the all-zero declaration values.
module tb;
  reg clk = 0;
  reg [7:0] a = 0, b = 0;
  reg cin = 0;
  wire [7:0] sum;
  wire cout;
  add8 dut (.clk(clk), .a(a), .b(b), .cin(cin), .sum(sum), .cout(cout));
  always #5 clk = ~clk;
  integer f, n;
  initial begin
    f = $fopen("vectors.txt", "r");
    $dumpfile("tb.vcd");
    $dumpvars(0, tb);
    repeat (1000) begin
      n = $fscanf(f, "%h %h %h\n", a, b, cin);
      if (n != 3) begin $display("vector read failed"); $finish; end
      #10 ;
    end
    $display("ADD8_VECTORS_APPLIED %0d", 1000);
    $finish;
  end
endmodule
