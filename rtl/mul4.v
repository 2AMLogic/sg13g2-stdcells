// 4 x 4 unsigned multiplier. Benchmark design for the configured library
// comparisons (issue #518): purely combinational and clockless. Carry-heavy
// like an adder, but every product bit is a wide cone of partial products.
module mul4 (
    input  wire [3:0] a,
    input  wire [3:0] b,
    output wire [7:0] p
);
    assign p = a * b;
endmodule
