// Bind ABC's generic NAND / NOT primitives to this library's only two
// functional classes (views/sg13g2_stdcells_tt_1p20v_25c.lib).
module \$_NAND_ (A, B, Y);
  input A, B;
  output Y;
  sg13g2_nand2_1 _TECHMAP_REPLACE_ (.A(A), .B(B), .Y(Y));
endmodule
module \$_NOT_ (A, Y);
  input A;
  output Y;
  sg13g2_inv_1 _TECHMAP_REPLACE_ (.A(A), .Y(Y));
endmodule
