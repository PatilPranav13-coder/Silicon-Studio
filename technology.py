"""Fixed Nangate45 educational library profile. Files are provisioned locally."""

from pathlib import Path
import hashlib, re, shutil

LIBRARY = Path(__file__).parent.resolve() / "eda/usr/nangate.lib"
EXPECTED = "8d540a4d4cf6d09d27c87ad067857a9c0c2eeb023ab7a56e058cd3113db4e9b1"


def abc_tool(env, container):
    if not container and shutil.which("berkeley-abc", path=env["PATH"]):
        return "berkeley-abc"
    return "yosys-abc"


def validate(env, container=False):
    if not LIBRARY.is_file():
        return "Missing Nangate45 typical Liberty file. See TOOLS.md."
    if hashlib.sha256(LIBRARY.read_bytes()).hexdigest() != EXPECTED:
        return "Nangate45 library does not match the supported revision."
    if container:
        return ""
    for tool in ("yosys", abc_tool(env, container), "sta"):
        if not shutil.which(tool, path=env["PATH"]):
            return f"{tool} unavailable. See TOOLS.md."
    return ""


def prepare(tmp, p, env, container=False):
    problem = validate(env, container)
    if problem:
        raise ValueError(problem)
    shutil.copyfile(LIBRARY, tmp / "nangate.lib")
    (tmp / "timing.tcl").write_text(f"""read_liberty nangate.lib
read_verilog mapped.v
link_design {p.top}
create_clock -period {p.period} [get_ports {p.clock}]
report_checks -path_delay max -digits 4
report_power
exit
""")


def mapping(p, rtl, env, container=False):
    script = f"""read_verilog -sv {' '.join(rtl)};
synth -flatten -top {p.top} -noabc;
dfflibmap -liberty nangate.lib;
abc -exe {abc_tool(env, container)} -liberty nangate.lib;
clean; stat -liberty nangate.lib;
write_verilog -noattr -noexpr -nohex -nodec mapped.v"""
    return [["yosys", "-p", script], ["sta", "-no_init", "-exit", "timing.tcl"]]


def metrics(text, p):
    def number(pattern):
        match = re.search(pattern, text, re.M)
        if not match:
            raise ValueError(
                "No complete mapped report. Check the clock port and register paths."
            )
        return float(match[1])

    if re.search(r"^(?:Error:|ERROR:)|unmapped.*flip.flop", text, re.M):
        raise ValueError("Mapping or timing failed. Inspect Console.")
    return dict(
        clock=p.clock,
        period=p.period,
        library=EXPECTED,
        area=number(r"Chip area for module .*?:\s+([\d.]+)"),
        slack=number(r"^\s*([-\d.]+)\s+slack \("),
        power=number(r"^Total\s+\S+\s+\S+\s+\S+\s+([\d.eE+-]+)\s+100"),
    )
