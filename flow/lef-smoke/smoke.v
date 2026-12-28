// Pin-access smoke netlist for views/sg13g2_stdcells.lef (issue #510): four of
// each shipped cell, chained so that every signal pin of every cell sits on a
// net the router has to complete. Structural only: OpenROAD's Verilog reader
// takes no generate blocks, so the four chains are written out.
module smoke (
  input  wire [3:0] a,
  input  wire [3:0] b,
  output wire [7:0] y
);
  wire [3:0] w1, w2, w3;
  sg13g2_inv_1   u_inv1_0  (.A(a[0]),   .Y(w1[0]));
  sg13g2_inv_2   u_inv2_0  (.A(w1[0]),  .Y(w2[0]));
  sg13g2_inv_4   u_inv4_0  (.A(w2[0]),  .Y(w3[0]));
  sg13g2_nand2_1 u_nand2_0 (.A(w3[0]),  .B(b[0]), .Y(y[0]));
  sg13g2_inv_1   u_inv1_1  (.A(a[1]),   .Y(w1[1]));
  sg13g2_inv_2   u_inv2_1  (.A(w1[1]),  .Y(w2[1]));
  sg13g2_inv_4   u_inv4_1  (.A(w2[1]),  .Y(w3[1]));
  sg13g2_nand2_1 u_nand2_1 (.A(w3[1]),  .B(b[1]), .Y(y[2]));
  sg13g2_inv_1   u_inv1_2  (.A(a[2]),   .Y(w1[2]));
  sg13g2_inv_2   u_inv2_2  (.A(w1[2]),  .Y(w2[2]));
  sg13g2_inv_4   u_inv4_2  (.A(w2[2]),  .Y(w3[2]));
  sg13g2_nand2_1 u_nand2_2 (.A(w3[2]),  .B(b[2]), .Y(y[4]));
  sg13g2_inv_1   u_inv1_3  (.A(a[3]),   .Y(w1[3]));
  sg13g2_inv_2   u_inv2_3  (.A(w1[3]),  .Y(w2[3]));
  sg13g2_inv_4   u_inv4_3  (.A(w2[3]),  .Y(w3[3]));
  sg13g2_nand2_1 u_nand2_3 (.A(w3[3]),  .B(b[3]), .Y(y[6]));
  assign y[1] = w2[0];
  assign y[3] = w2[1];
  assign y[5] = w2[2];
  assign y[7] = w2[3];
endmodule
