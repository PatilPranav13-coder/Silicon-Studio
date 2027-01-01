demo = dict(
    name="4-bit Counter",
    top="counter",
    bench="tb",
    files={
        "counter.v": """// 4-bit synchronous counter
module counter (
    input  wire       clk,
    input  wire       reset,
    input  wire       enable,
    output reg  [3:0] count
);

    always @(posedge clk) begin
        if (reset)
            count <= 4'b0000;
        else if (enable)
            count <= count + 1'b1;
    end

endmodule
""",
        "tb.sv": """`timescale 1ns/1ps
module tb;
    reg clk = 0, reset = 1, enable = 0;
    wire [3:0] count;
    counter dut (.*);
    always #5 clk = ~clk;
    initial begin
        $dumpfile("trace.vcd");
        $dumpvars(0, tb);
        #20 reset = 0;
        enable = 1;
        #80 enable = 0;
        if (count !== 8) $fatal;
        #20 enable = 1;
        #80 if (count !== 0) $fatal;
        $finish;
    end
endmodule
""",
    },
    tests=["tb.sv"],
)


def examples():
    from pathlib import Path

    def load(top, bench, files):
        folder = Path(__file__).resolve().parent / "examples" / top
        return dict(
            name="Ember-8" if top == "ember" else "PWM controller",
            top=top,
            bench=bench,
            files={f: (folder / f).read_text() for f in files},
            tests=[bench + ".sv"],
            clock="clk",
            period=10,
        )

    return {
        project["name"]: project
        for project in [
            load("ember", "tb", ["ember.v", "alu.v", "bank.v", "tb.sv"]),
            load("pwm", "check_pwm", ["pwm.v", "check_pwm.sv"]),
        ]
    }
