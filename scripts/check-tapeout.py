"""Read an emitted Ember-8 run. The check never edits its artifacts or grants waivers."""

import argparse, csv, hashlib, json, os, sys
from collections import Counter
from pathlib import Path
from klayout import db

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "flow"))
import gpio, signoff, integrity, io_origin
from inspect_layout import verified_marker_count


def inject(layout, probes):
    # Disconnect the long southern M2 clock feed and bridge the supply
    # distribution rings. Both faults must be independently visible.
    top = layout.top_cell()
    _, level, x, y, _ = next(p for p in probes if p[-1] == "core clk")
    p = db.Point(x, y - 30000)
    paths = [
        s
        for s in top.shapes(layout.layer(level, 20)).each()
        if s.bbox().contains(p) and s.polygon.inside(p)
    ]
    assert len(paths) == 1
    paths[0].delete()
    center = gpio.CENTER
    r = center + gpio.BASE
    top.shapes(layout.layer(71, 20)).insert(
        db.Box(center - 400, r - 48000, center + 400, r - 34000)
    )
    errors = gpio.check(layout, probes)
    assert any("Open clk " in s for s in errors), errors[:5]
    assert any("Short VSSD to VCCD" in s or "Short VCCD to VSSD" in s for s in errors)
    print("Injected clock open and supply short both detected")


def verify_origin(directory, layout, summary):
    """Reconcile the exported comparison with both databases and the exact stream."""
    data = json.loads((directory / "io-origin.json").read_text())
    for name in ("final.gds", "checks.lyrdb", "io-library.lyrdb"):
        if data["sha256"][name] != io_origin.digest(directory / name):
            raise ValueError("I/O comparison digest mismatch for " + name)
    actual = io_origin.compare(directory, directory / "io-library.lyrdb", layout)
    if not actual["explained"] or data["changedMasters"] or not summary["explained"]:
        raise ValueError("Unexplained I/O markers or changed pad geometry")
    if (
        any(data[key] != value for key, value in actual.items())
        or summary["matched"] != actual["same"]
        or summary["transformed"] != len(actual["transformed"])
        or summary["libraryOnly"]
        or summary["fullOnly"]
        or summary["changedMasters"]
        or summary["masters"] != len(data["masters"])
        or summary["branches"] != data["branches"]
    ):
        raise ValueError("Inconsistent I/O comparison metadata")
    print(
        "Matched", actual["same"], "findings to isolated PDK cells. No waivers applied."
    )


def verify(directory, negative=False):
    os.chdir(directory)
    report = json.loads(Path("signoff.json").read_text())
    active = report["active"]
    assert not active["releaseReady"]
    assert (
        hashlib.sha256(Path("final.gds").read_bytes()).hexdigest() == report["sha256"]
    )
    layout = db.Layout()
    layout.read("final.gds")
    top = layout.top_cell()
    assert top.name == "ember" and not any(c.is_empty() for c in layout.each_cell())
    counts = Counter(i.cell.name for i in top.each_inst())
    pins = report["frame"]["pins"]
    assert len(pins) == 48 and counts[gpio.PREFIX + gpio.GPIO] == 36
    assert (
        sum(n for master, n in counts.items() if master.endswith("_clamped_pad")) == 12
    )
    assert counts[gpio.PREFIX + "corner_pad"] == 4
    assert counts[gpio.PREFIX + gpio.CONNECT] == 1
    assert [p["pin"] for p in pins] == list(range(1, 49))
    probes = json.loads(Path("probes.json").read_text())
    assert (
        len(probes) == active["probes"]
        and not gpio.check(layout, probes)
        and not report["links"]
    )
    print("Verified GPIOs, clamped supply cells and", len(probes), "metal probes")
    signals = {p["name"] for p in pins if p["direction"] != "INOUT"}
    assert signoff.lvs(
        top.name,
        signals | {"VDD", "VSS"},
        Path("netgen.log").read_text(),
        json.loads(Path("lvs.json").read_text()),
        Path("extracted.spice").read_text(),
    )["passed"]
    assert "DRC COUNT 0\n" in Path("magic.log").read_text()
    assert Path("routing.drc").read_text().strip() == ""
    markers = verified_marker_count(
        "checks.lyrdb", Path("verification.log").read_text(), top.name
    )
    if "ioOrigin" in report or Path("io-origin.json").exists():
        verify_origin(Path.cwd(), layout, report["ioOrigin"])
    else:
        print("Legacy run without an independent I/O comparison")
    assert markers == report["routing"]["drc"]
    if markers:
        assert not report["passed"]
    print("Core LVS matched. Full-die KLayout review markers", markers)
    pairs = set()
    for name, c in report["corners"].items():
        pairs.add((c["library"], c["rc"]))
        check = signoff.timing(Path(name + ".rpt").read_text())
        assert check["passed"] and check == {k: c[k] for k in check}
    assert pairs == {
        (lib, rc) for lib in signoff.CORNERS.values() for rc in integrity.RC
    }
    for rc in integrity.RC:
        for prefix in ("core_", "io_"):
            spef = Path(prefix + rc + ".spef").read_text()
            assert spef.count("*D_NET ") == active["rc"][rc]["nets"]
        assert spef.count(":990001") >= 2 * len(signals)
    print("STA passed on all nine PVT and RC combinations")
    volts = list(csv.DictReader(Path("voltages.csv").read_text().splitlines()))
    for corner, grid in active["grid"].items():
        assert grid["passed"] and grid["percent"] <= active["dropLimit"]
        for net in ("VDD", "VSS"):
            values = [
                float(v["Voltage"])
                for v in volts
                if v["Rail"] == net and v["Corner"] == corner
            ]
            loss = grid["volts"] - min(values) if net == "VDD" else max(values)
            assert abs(loss * 1000 - grid[net]["gridMV"]) < 0.00001
    bonds = list(csv.DictReader(Path("bonds.csv").read_text().splitlines()))
    assert len(bonds) == 48 and active["package"]["passed"]
    assert all(
        b["name"] == p["name"]
        and int(b["pin"]) == p["pin"]
        and 0 < float(b["lengthMM"]) <= 3
        for b, p in zip(bonds, pins)
    )
    assert Path("QFN48.kicad_mod").read_text().count('(pad "') == 53
    print("Verified static grid losses and QFN48 pin assignments")
    if negative:
        inject(layout, probes)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("run")
    parser.add_argument("--negative", action="store_true")
    args = parser.parse_args()
    verify(args.run, args.negative)
