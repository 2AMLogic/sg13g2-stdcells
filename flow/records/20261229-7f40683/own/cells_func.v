/* Zero-delay models generated from the Liberty `function` of each cell. */
module sg13g2_a21oi_1 (A1, A2, B1, Y);
  input A1;
  input A2;
  input B1;
  output Y;
  assign Y = ~((A1&A2)|B1);
endmodule
module sg13g2_inv_1 (A, Y);
  input A;
  output Y;
  assign Y = ~A;
endmodule
module sg13g2_inv_2 (A, Y);
  input A;
  output Y;
  assign Y = ~A;
endmodule
module sg13g2_inv_4 (A, Y);
  input A;
  output Y;
  assign Y = ~A;
endmodule
module sg13g2_nand2_1 (A, B, Y);
  input A;
  input B;
  output Y;
  assign Y = ~(A&B);
endmodule
module sg13g2_nor2_1 (A, B, Y);
  input A;
  input B;
  output Y;
  assign Y = ~(A|B);
endmodule
module sg13g2_o21ai_1 (A, B, C, Y);
  input A;
  input B;
  input C;
  output Y;
  assign Y = ~((A|B)&C);
endmodule
