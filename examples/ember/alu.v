module alu(input wire [3:0] op, input wire [7:0] a, b, imm,
           output reg [7:0] y);
    always @* begin
        case (op)
            0: y = imm;
            1: y = a + b;
            2: y = a - b;
            3: y = a ^ b;
            4: y = a & b;
            5: y = a | b;
            6: y = a << 1;
            default: y = 0;
        endcase
    end
endmodule
