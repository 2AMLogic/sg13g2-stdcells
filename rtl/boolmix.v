// Irregular Boolean logic: two majority terms, a parity fold and a priority
// mux, so the cones differ in depth and shape. Benchmark design for the
// configured library comparisons (issue #518): purely combinational and
// clockless, unlike the carry chain of `mul4.v`.
module boolmix (
    input  wire [7:0] a,
    input  wire [2:0] sel,
    output wire [2:0] y
);
    wire m0 = (a[0] & a[1]) | (a[0] & a[2]) | (a[1] & a[2]);
    wire m1 = (a[3] & a[4]) | (a[3] & a[5]) | (a[4] & a[5]);
    wire par = ^a[7:4];
    wire [1:0] picked = sel[2] ? {m0, m1} : sel[1] ? {par, a[6]} : {a[7], par ^ a[6]};
    assign y = {par ^ (m0 & m1), picked};
endmodule
