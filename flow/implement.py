"""Run inside an ephemeral working directory containing one validated kit."""

from pathlib import Path
import json, math, os, re, subprocess as sp, sys


def execute(command, log):
    with open(log, "w") as output:
        job = sp.Popen(
            command, stdout=sp.PIPE, stderr=sp.STDOUT, text=True, errors="replace"
        )
        for line in job.stdout:
            output.write(line)
            print(line, end="", flush=True)
        if job.wait():
            raise RuntimeError(command[0] + " failed. See log.")


def implement():
    p = json.loads(Path("config.json").read_text())
    kit = p["kit"]
    signoff = p.get("signoff", False)
    top, period, clock = p["top"], p["period"], p["clock"]
    print("STAGE Synthesis", flush=True)
    high, hport, low, lport = kit["ties"].split()
    Path("map.ys").write_text(f"""read_verilog -sv {' '.join(p['rtl'])}
hierarchy -check -top {top}
synth -flatten -top {top} -noabc
dfflibmap -liberty cells.lib
abc -exe berkeley-abc -liberty cells.lib
splitnets
hilomap -hicell {high} {hport} -locell {low} {lport}
insbuf -buf {kit['buf']}
clean
stat -liberty cells.lib
write_json mapped.json
write_verilog -noattr -noexpr -nohex -nodec mapped.v
""")
    execute(["yosys", "-s", "map.ys"], "synth.log")
    area = float(
        re.search(
            r"Chip area for module .*?:\s+([\d.]+)", Path("synth.log").read_text()
        )[1]
    )
    mod = json.loads(Path("mapped.json").read_text())["modules"][top]
    if p["clocked"]:
        port = mod["ports"].get(clock, {})
        if port.get("direction") != "input" or len(port["bits"]) != 1:
            raise ValueError("Select a single-bit input clock")
        sdc = f"""create_clock -name core -period {period} [get_ports {clock}]
set_input_delay {period*0.1:g} -clock core [all_inputs -no_clocks]
set_output_delay {period*0.1:g} -clock core [all_outputs]
"""
    else:
        sdc = ""
    if signoff:
        # Size for expected package-side load. In STA the distributed fanout
        # and pad capacitance are in chip.spef, so remove this lumped estimate.
        extras = "set_input_transition 0.15 [all_inputs]\nset_clock_uncertainty 0.10 [all_clocks]\n"
        Path("chip.sdc").write_text(sdc + extras)
        sdc += f"set_load {p['padPF']+0.22:.2f} [all_outputs]\n" + extras
    Path("constraints.sdc").write_text(sdc)
    if p["width"]:
        w, h = p["width"], p["height"]
        if min(w, h) < kit["minimum"] or area / (w * h) > p["density"] / 100:
            raise ValueError(
                "Core dimensions too small for the PDN or placement density"
            )
    else:
        a = area * 100 / p["utilization"]
        w = max(kit["minimum"], math.ceil(math.sqrt(a * p["aspect"])))
        h = max(kit["minimum"], math.ceil(math.sqrt(a / p["aspect"])))
    params = {
        k: kit[k] for k in ("site", "buffer", "fillers", "horizontal", "vertical")
    }
    params.update({"::env(" + k + ")": v for k, v in kit.items() if k.isupper()})
    params.update(
        top=top,
        width=w + 2 * p["margin"],
        height=h + 2 * p["margin"],
        margin=p["margin"],
        density=p["density"] / 100,
        clocked=int(p["clocked"]),
        signoff=int(signoff),
    )
    if signoff:
        import pads

        pads.plan(mod, params["width"], params["height"])
    Path("setup.tcl").write_text(
        "".join("set " + k + " {" + str(v) + "}\n" for k, v in params.items())
    )
    execute(
        ["openroad", "-no_init", "-no_splash", "-exit", "route.tcl"], "physical.log"
    )
    if "ROUTE COMPLETE" not in Path("physical.log").read_text():
        raise ValueError("Physical flow incomplete")
    from export import stream

    layout = stream(top)
    checks = None
    if signoff:
        from signoff import verify

        layout, checks = verify(p, layout)
    print("STAGE Design rule checks", flush=True)
    execute(
        [
            sys.executable,
            "klayout_drc.py",
            "--deck=rules.py",
            "--in-gds=final.gds",
            "--report-file=checks.lyrdb",
        ],
        "verification.log",
    )
    from inspect_layout import report

    report(layout, p, checks)


if __name__ == "__main__":
    implement()
