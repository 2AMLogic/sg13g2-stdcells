/* Zero-delay models generated from the Liberty `function` of each cell. */
module sg13g2_a21oi_1 (A1, A2, B1, Y);
  input A1;
  input A2;
  input B1;
  output Y;
  assign Y = ~((A1&A2)|B1);
endmodule
module sg13g2_a221oi_1 (A1, A2, B1, B2, C1, Y);
  input A1;
  input A2;
  input B1;
  input B2;
  input C1;
  output Y;
  assign Y = ~((A1&A2)|(B1&B2)|C1);
endmodule
module sg13g2_and2_1 (A, B, X);
  input A;
  input B;
  output X;
  assign X = (A&B);
endmodule
module sg13g2_buf_4 (A, X);
  input A;
  output X;
  assign X = A;
endmodule
module sg13g2_inv_1 (A, Y);
  input A;
  output Y;
  assign Y = ~(A);
endmodule
module sg13g2_nand2_1 (A, B, Y);
  input A;
  input B;
  output Y;
  assign Y = ~(A&B);
endmodule
module sg13g2_nand2b_1 (A_N, B, Y);
  input A_N;
  input B;
  output Y;
  assign Y = ~(~A_N&B);
endmodule
module sg13g2_nor2_1 (A, B, Y);
  input A;
  input B;
  output Y;
  assign Y = ~(A|B);
endmodule
module sg13g2_nor2b_1 (A, B_N, Y);
  input A;
  input B_N;
  output Y;
  assign Y = ~(A|~B_N);
endmodule
module sg13g2_nor3_1 (A, B, C, Y);
  input A;
  input B;
  input C;
  output Y;
  assign Y = ~(A|B|C);
endmodule
module sg13g2_o21ai_1 (A1, A2, B1, Y);
  input A1;
  input A2;
  input B1;
  output Y;
  assign Y = ~((A1|A2)&B1);
endmodule
module sg13g2_or2_1 (A, B, X);
  input A;
  input B;
  output X;
  assign X = (A|B);
endmodule
module sg13g2_xnor2_1 (A, B, Y);
  input A;
  input B;
  output Y;
  assign Y = ~(A^B);
endmodule
module sg13g2_xor2_1 (A, B, X);
  input A;
  input B;
  output X;
  assign X = (A^B);
endmodule
