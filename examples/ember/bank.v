module bank(input wire clk, reset, write,
            input wire [1:0] rd, rs,
            input wire [7:0] data,
            output wire [7:0] a, b, r0);
    reg [7:0] regs [0:3];
    integer i;
    always @(posedge clk) begin
        if (reset) begin
            for (i=0; i<4; i=i+1) regs[i] <= 0;
        end else if (write) regs[rd] <= data;
    end
    assign a = regs[rd];
    assign b = regs[rs];
    assign r0 = regs[0];
endmodule
