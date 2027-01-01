`timescale 1ns/1ps
module tb;
    reg clk = 0, reset = 1, step = 1;
    reg [15:0] instr;
    wire [7:0] pc, result;
    wire halted;
    ember dut (.*);
    always #5 clk = ~clk;
    always @* begin
        case (pc)
            0: instr = 16'h0000; // r0 = 0
            1: instr = 16'h040a; // r1 = 10
            2: instr = 16'h0801; // r2 = 1
            3: instr = 16'h1100; // r0 += r1
            4: instr = 16'h2600; // r1 -= r2
            5: instr = 16'h7403; // branch to 3 while r1 != 0
            6: instr = 16'h0c0f; // r3 = 15
            7: instr = 16'h3300; // XOR
            8: instr = 16'h4300; // AND
            9: instr = 16'h5200; // OR
            10: instr = 16'h6000; // shift left
            default: instr = 16'hf000;
        endcase
    end
    initial begin
        $dumpfile("trace.vcd");
        $dumpvars(0, tb);
        @(negedge clk);
        reset = 0;
        repeat (3) @(negedge clk);
        step = 0;
        repeat (2) @(negedge clk);
        if (pc !== 3 || result !== 0) $fatal(1,"stall");
        step = 1;
        for (int n=10; n>0; n--) begin
            repeat (3) @(negedge clk);
            if (int'(result) != 55 - n*(n-1)/2) $fatal(1,"sum");
        end
        if (pc !== 6 || result !== 55) $fatal(1,"branch");
        repeat (2) @(negedge clk);
        if (result !== 56) $fatal(1,"xor");
        @(negedge clk);
        if (result !== 8) $fatal(1,"and");
        @(negedge clk);
        if (result !== 9) $fatal(1,"or");
        repeat (3) @(negedge clk);
        if (!halted || result !== 18 || pc !== 11) $fatal(1,"halt");
        reset = 1;
        @(negedge clk);
        if (halted || result !== 0 || pc !== 0) $fatal(1,"reset");
        $display("PASS Ember sum=55 final=18");
        $finish;
    end
endmodule
