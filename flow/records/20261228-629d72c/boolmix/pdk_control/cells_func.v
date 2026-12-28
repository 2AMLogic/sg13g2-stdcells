/* Zero-delay models generated from the Liberty `function` of each cell. */
module sg13g2_a21o_1 (A1, A2, B1, X);
  input A1;
  input A2;
  input B1;
  output X;
  assign X = ((A1&A2)|B1);
endmodule
module sg13g2_a21o_2 (A1, A2, B1, X);
  input A1;
  input A2;
  input B1;
  output X;
  assign X = ((A1&A2)|B1);
endmodule
module sg13g2_a21oi_1 (A1, A2, B1, Y);
  input A1;
  input A2;
  input B1;
  output Y;
  assign Y = ~((A1&A2)|B1);
endmodule
module sg13g2_a21oi_2 (A1, A2, B1, Y);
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
module sg13g2_a22oi_1 (A1, A2, B1, B2, Y);
  input A1;
  input A2;
  input B1;
  input B2;
  output Y;
  assign Y = ~((A1&A2)|(B1&B2));
endmodule
module sg13g2_and2_1 (A, B, X);
  input A;
  input B;
  output X;
  assign X = (A&B);
endmodule
module sg13g2_and2_2 (A, B, X);
  input A;
  input B;
  output X;
  assign X = (A&B);
endmodule
module sg13g2_and3_1 (A, B, C, X);
  input A;
  input B;
  input C;
  output X;
  assign X = (A&B&C);
endmodule
module sg13g2_and3_2 (A, B, C, X);
  input A;
  input B;
  input C;
  output X;
  assign X = (A&B&C);
endmodule
module sg13g2_and4_1 (A, B, C, D, X);
  input A;
  input B;
  input C;
  input D;
  output X;
  assign X = (A&B&C&D);
endmodule
module sg13g2_and4_2 (A, B, C, D, X);
  input A;
  input B;
  input C;
  input D;
  output X;
  assign X = (A&B&C&D);
endmodule
module sg13g2_buf_1 (A, X);
  input A;
  output X;
  assign X = A;
endmodule
module sg13g2_buf_16 (A, X);
  input A;
  output X;
  assign X = A;
endmodule
module sg13g2_buf_2 (A, X);
  input A;
  output X;
  assign X = A;
endmodule
module sg13g2_buf_4 (A, X);
  input A;
  output X;
  assign X = A;
endmodule
module sg13g2_buf_8 (A, X);
  input A;
  output X;
  assign X = A;
endmodule
module sg13g2_dlygate4sd1_1 (A, X);
  input A;
  output X;
  assign X = A;
endmodule
module sg13g2_dlygate4sd2_1 (A, X);
  input A;
  output X;
  assign X = A;
endmodule
module sg13g2_dlygate4sd3_1 (A, X);
  input A;
  output X;
  assign X = A;
endmodule
module sg13g2_inv_1 (A, Y);
  input A;
  output Y;
  assign Y = ~(A);
endmodule
module sg13g2_inv_16 (A, Y);
  input A;
  output Y;
  assign Y = ~(A);
endmodule
module sg13g2_inv_2 (A, Y);
  input A;
  output Y;
  assign Y = ~(A);
endmodule
module sg13g2_inv_4 (A, Y);
  input A;
  output Y;
  assign Y = ~(A);
endmodule
module sg13g2_inv_8 (A, Y);
  input A;
  output Y;
  assign Y = ~(A);
endmodule
module sg13g2_mux2_1 (A0, A1, S, X);
  input A0;
  input A1;
  input S;
  output X;
  assign X = (~S&A0)|(S&A1);
endmodule
module sg13g2_mux2_2 (A0, A1, S, X);
  input A0;
  input A1;
  input S;
  output X;
  assign X = (~S&A0)|(S&A1);
endmodule
module sg13g2_mux4_1 (A0, A1, A2, A3, S0, S1, X);
  input A0;
  input A1;
  input A2;
  input A3;
  input S0;
  input S1;
  output X;
  assign X = (A0&(~S0&~S1))|(A1&(S0&~S1))|(A2&(~S0&S1))|(A3&(S0&S1));
endmodule
module sg13g2_nand2_1 (A, B, Y);
  input A;
  input B;
  output Y;
  assign Y = ~(A&B);
endmodule
module sg13g2_nand2_2 (A, B, Y);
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
module sg13g2_nand2b_2 (A_N, B, Y);
  input A_N;
  input B;
  output Y;
  assign Y = ~(~A_N&B);
endmodule
module sg13g2_nand3_1 (A, B, C, Y);
  input A;
  input B;
  input C;
  output Y;
  assign Y = ~(A&B&C);
endmodule
module sg13g2_nand3b_1 (A_N, B, C, Y);
  input A_N;
  input B;
  input C;
  output Y;
  assign Y = ~(~A_N&B&C);
endmodule
module sg13g2_nand4_1 (A, B, C, D, Y);
  input A;
  input B;
  input C;
  input D;
  output Y;
  assign Y = ~(A&B&C&D);
endmodule
module sg13g2_nor2_1 (A, B, Y);
  input A;
  input B;
  output Y;
  assign Y = ~(A|B);
endmodule
module sg13g2_nor2_2 (A, B, Y);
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
module sg13g2_nor2b_2 (A, B_N, Y);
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
module sg13g2_nor3_2 (A, B, C, Y);
  input A;
  input B;
  input C;
  output Y;
  assign Y = ~(A|B|C);
endmodule
module sg13g2_nor4_1 (A, B, C, D, Y);
  input A;
  input B;
  input C;
  input D;
  output Y;
  assign Y = ~(A|B|C|D);
endmodule
module sg13g2_nor4_2 (A, B, C, D, Y);
  input A;
  input B;
  input C;
  input D;
  output Y;
  assign Y = ~(A|B|C|D);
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
module sg13g2_or2_2 (A, B, X);
  input A;
  input B;
  output X;
  assign X = (A|B);
endmodule
module sg13g2_or3_1 (A, B, C, X);
  input A;
  input B;
  input C;
  output X;
  assign X = (A|B|C);
endmodule
module sg13g2_or3_2 (A, B, C, X);
  input A;
  input B;
  input C;
  output X;
  assign X = (A|B|C);
endmodule
module sg13g2_or4_1 (A, B, C, D, X);
  input A;
  input B;
  input C;
  input D;
  output X;
  assign X = (A|B|C|D);
endmodule
module sg13g2_or4_2 (A, B, C, D, X);
  input A;
  input B;
  input C;
  input D;
  output X;
  assign X = (A|B|C|D);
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
