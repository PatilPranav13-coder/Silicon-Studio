"""SKY130A final stream verification. Only run inside the isolated signoff image."""

from pathlib import Path
import json, os, re, hashlib, subprocess
import pads

ROOT = Path("/opt/sky")
HD = ROOT / "sky130A/libs.ref/sky130_fd_sc_hd"
CORNERS = {"slow": "ss_100C_1v60", "typical": "tt_025C_1v80", "fast": "ff_n40C_1v95"}
REVISION = "0fe599b2afb6708d281543108caf8310912f54af"


def run(cmd, log, **env):
    with open(log, "w") as f:
        proc = subprocess.run(
            cmd, env={**os.environ, **env}, stdout=f, stderr=subprocess.STDOUT
        )
    text = Path(log).read_text(errors="replace")
    if proc.returncode:
        raise RuntimeError(f"{log} failed\n" + text[-2200:])
    return text


def timing(text):
    if "TIMING COMPLETE" not in text or "[ERROR" in text:
        raise ValueError("Timing report incomplete: " + text[-500:])

    def metric(key):
        m = re.search("^" + key + r" ([-\d.]+)$", text, re.M)
        if not m:
            raise ValueError("Missing STA metric " + key)
        return float(m[1])

    setup = metric("worst slack max")
    hold = metric("worst slack min")
    violations = text.count("(VIOLATED)")
    # Exclude only confirmed no-sink drivers, e.g. clock-tree balancing loads.
    nets = Path("final.def").read_text().split("\nNETS ")[-1].split("END NETS")[0]
    connected = set()
    for net in nets.split(";"):
        terms = re.findall(r"\( (\S+) (\S+) \)", net.split("+")[0])
        if len(terms) > 1:
            connected.update(a + "/" + b for a, b in terms)
    report = re.search(
        r"Found (\d+) unannotated drivers\.(.*?)Found (\d+) partially unannotated drivers\.",
        text,
        re.S,
    )
    if not report:
        raise ValueError("Missing SPEF coverage")
    drivers = report[2].split()
    if len(drivers) != int(report[1]):
        raise ValueError("Unrecognized SPEF coverage report")
    missed = [d for d in drivers if d in connected or "/" not in d]
    warnings = [
        l
        for l in text.splitlines()
        if re.search("warning|unconstrained|no paths found", l, re.I)
    ]
    return dict(
        setup=setup,
        hold=hold,
        setupTns=metric("tns max"),
        holdTns=metric("tns min"),
        violations=violations,
        unloaded=len(drivers) - len(missed),
        missing=missed,
        partial=int(report[3]),
        warnings=warnings,
        passed=min(setup, hold) >= 0
        and not (missed or violations or int(report[3]) or warnings),
    )


def lvs(top, pins, log, comparison, extracted):
    if not comparison or not comparison[-1].get("name") == [top, top]:
        raise ValueError("Missing top-level comparison")
    report = comparison[-1]
    # Netgen can ignore port-only nets. Also require actual device connectivity.
    spice = re.sub(r"\n\+\s*", " ", extracted)
    module = re.search(
        r"(?ims)^\.subckt " + re.escape(top) + r" ([^\n]+)\n(.*?)^\.ends", spice
    )
    if not module:
        raise ValueError("Extraction missing top cell")
    terminals = set(module[1].split())
    used = {
        name
        for line in module[2].splitlines()
        if line.startswith("X")
        for name in line.split()[1:-1]
    }
    floating = sorted(set(pins) - used)
    matched = all(
        not any(part.get(k) for k in ("badnets", "badelements", "properties"))
        and part.get("nets", [0, 1])[0] == part.get("nets", [0, 1])[1]
        and part["pins"][0] == part["pins"][1]
        for part in comparison
    )
    match = "Result: Circuits match uniquely." in log and not re.search(
        "property errors|MISMATCH|do not match", log, re.I
    )
    return dict(
        passed=match
        and matched
        and not floating
        and set(pins) == terminals == set(report["pins"][0]),
        floating=floating,
        ports=len(terminals),
        cells=len(comparison) - 1,
        nets=report["nets"],
        instances=[sum(n for _, n in group) for group in report["devices"]],
    )


def verify(p, layout):
    top = p["top"]
    print("STAGE Bond pad routing", flush=True)
    layout.write("core.gds")
    active = p.get("tapeout")
    extra = {}
    if active:
        import gpio, qfn, integrity, csv

        root = ROOT / "sky130A"
        io = root / "libs.ref/sky130_fd_io"
        layout, frame = gpio.frame(layout, io)
        print("STAGE GPIO and supply connectivity", flush=True)
        probes = json.loads(Path("probes.json").read_text())
        errors = gpio.check(layout, probes)
        print("Physical probes", len(probes), errors[:10], flush=True)
        gpio.simulation(io, top, frame["pins"])
        print("STAGE QFN48 wire map", flush=True)
        bond, package = qfn.package(frame)
        results, analysis = integrity.matrix(root, p, frame, bond)
        pins = [r["name"] for r in frame["pins"] if r["direction"] != "INOUT"] + [
            "VDD",
            "VSS",
        ]
        with open("pinout.csv", "w") as f:
            writer = csv.DictWriter(
                f,
                fieldnames=list(dict.fromkeys(k for row in frame["pins"] for k in row)),
            )
            writer.writeheader()
            writer.writerows(frame["pins"])
        extra = dict(
            active=dict(
                **analysis,
                package=package,
                probes=len(probes),
                lvsScope="Transistor LVS on core.gds. GPIO and supply interfaces checked by metal probes.",
                timingScope="Core and estimated feed RC up to GPIO logic pins. GPIO cell delays and external loads excluded.",
                releaseReady=False,
                remaining=[
                    "Full-chip device LVS and qualified DRC",
                    "I/O timing, ESD, sequencing and latch-up qualification",
                    "Dynamic supply noise and electromigration limits",
                    "Fill, density, antenna, seal ring and package vendor review",
                ],
            )
        )
    else:
        layout, frame = pads.frame(
            layout,
            ROOT / "sky130A/libs.ref/sky130_fd_io/gds/sky130_ef_io__bare_pad.gds",
        )
        errors = pads.verify_links(layout, frame["pins"])
        pads.extend_spef(frame["pins"], p["padPF"])
        print("Pad checks", len(frame["pins"]), errors, flush=True)
        results = {}
        for corner, lib in CORNERS.items():
            print("STAGE Timing " + corner, flush=True)
            text = run(
                ["openroad", "-no_init", "-no_splash", "-exit", "timing.tcl"],
                corner + ".rpt",
                CORNER=str(HD / ("lib/sky130_fd_sc_hd__" + lib + ".lib")),
            )
            results[corner] = {"library": lib, **timing(text)}
            print(corner, results[corner], flush=True)
        pins = [row["name"] for row in frame["pins"]]
    print("STAGE Magic extraction and full DRC", flush=True)
    magic = run(
        [
            ROOT / "runtime/ld-linux-x86-64.so.2",
            "--library-path",
            ROOT / "runtime",
            ROOT / "magic/tcl/magicdnull",
            "-nowrapper",
            "-dnull",
            "-noconsole",
            "-rcfile",
            ROOT / "sky130A/libs.tech/magic/sky130A.magicrc",
            "magic_check.tcl",
        ],
        "magic.log",
        PDK_ROOT=str(ROOT),
        CAD_ROOT=str(ROOT),
        CHIP_TOP=top,
        **({"CORE_ONLY": "1"} if active else {}),
    )
    if (
        'DRC style is now "drc(full)"' not in magic
        or "exttospice finished." not in magic
        or "DRC COUNT " not in magic
    ):
        raise ValueError("Magic did not finish\n" + magic[-1500:])
    magic_count = int(re.search(r"DRC COUNT (\d+)", magic)[1])
    print("STAGE Netgen LVS", flush=True)
    Path("reference.spice").write_text(
        (HD / "spice/sky130_fd_sc_hd.spice").read_text()
        + "\n"
        + Path("schematic.cdl").read_text()
    )
    log = run(
        [
            ROOT / "tclsh",
            "/usr-netgen/tcl/netgen.tcl",
            "-batch",
            "lvs",
            "extracted.spice " + top,
            "reference.spice " + top,
            ROOT / "sky130A/libs.tech/netgen/sky130A_setup.tcl",
            "lvs.out",
            "-json",
        ],
        "netgen.log",
    )
    if not Path("lvs.json").exists():
        raise ValueError("Missing LVS report\n" + log[-1500:])
    comparison = lvs(
        top,
        pins,
        log,
        json.loads(Path("lvs.json").read_text()),
        Path("extracted.spice").read_text(),
    )
    print("LVS", comparison, "Magic DRC", magic_count, flush=True)
    return layout, dict(
        frame=frame,
        **extra,
        padPF=None if active else p["padPF"],
        links=errors,
        corners=results,
        lvs=comparison,
        magic=magic_count,
        revision=REVISION,
        sha256=hashlib.sha256(Path("final.gds").read_bytes()).hexdigest(),
    )
