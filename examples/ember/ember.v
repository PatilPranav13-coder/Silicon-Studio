// Ember-8: 16-bit instruction, 8-bit data, four registers.
// op[15:12] rd[11:10] rs[9:8] immediate[7:0]
module ember(input wire clk, reset, step,
             input wire [15:0] instr,
             output reg [7:0] pc, output reg halted,
             output wire [7:0] result);
    wire [3:0] op = instr[15:12];
    wire [7:0] a, b, y;
    wire running = step && !halted;
    wire write = running && (op <= 6);
    bank registers(.clk(clk), .reset(reset), .write(write),
        .rd(instr[11:10]), .rs(instr[9:8]), .data(y),
        .a(a), .b(b), .r0(result));
    alu execute(.op(op), .a(a), .b(b), .imm(instr[7:0]), .y(y));

    always @(posedge clk) begin
        if (reset) begin
            pc <= 0;
            halted <= 0;
        end else if (running) begin
            if (op == 15) halted <= 1;
            else if (op == 7 && a != 0) pc <= instr[7:0];
            else pc <= pc + 1'b1;
        end
    end
endmodule
