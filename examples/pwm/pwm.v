// Four-bit PWM with a frame-boundary duty register.
module pwm(input wire clk, reset, input wire [3:0] duty,
           output wire pulse);
    reg [3:0] phase, active;
    always @(posedge clk) begin
        if (reset) begin
            phase <= 0;
            active <= 0;
        end else begin
            if (phase == 0) active <= duty;
            phase <= phase + 1'b1;
        end
    end
    assign pulse = ((phase - 4'd1) < active);
endmodule
