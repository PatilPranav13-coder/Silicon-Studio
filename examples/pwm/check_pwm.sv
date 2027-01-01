`timescale 1ns/1ps
module check_pwm;
    reg clk = 0, reset = 1;
    reg [3:0] duty = 0;
    wire pulse;
    pwm dut (.*);
    always #5 clk = ~clk;
    initial begin
        $dumpfile("trace.vcd");
        $dumpvars(0, check_pwm);
        @(negedge clk);
        if (pulse !== 0) $fatal(1, "reset");
        reset = 0;
        for (int d = 0; d < 16; d++) begin
            duty = d[3:0];
            for (int i = 0; i < 16; i++) begin
                @(negedge clk);
                if (pulse !== (i < d)) $fatal(1, "duty %d cycle %d",d,i);
                if (i == 3) duty = ~duty;
            end
        end
        $display("PASS 256 cycles");
        $finish;
    end
endmodule
