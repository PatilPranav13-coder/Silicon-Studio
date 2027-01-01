"""Verify an exported SKY130 run and optionally inject an open into a memory copy."""

import argparse, csv, hashlib, json, sys, os
from pathlib import Path
from xml.etree import ElementTree
from klayout import db

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "flow"))
import pads, signoff


def verify(directory, negative=False):
    os.chdir(directory)
    data = json.loads(Path("signoff.json").read_text())
    stream = Path("final.gds").read_bytes()
    assert data["passed"] and hashlib.sha256(stream).hexdigest() == data["sha256"]
    layout = db.Layout()
    layout.read_bytes(stream)
    top = layout.top_cell()
    assert top.name == "ember" and all(not c.is_empty() for c in layout.each_cell())
    assert all(
        abs(x - data["frame"]["size"]) < layout.dbu
        for x in (top.dbbox().width(), top.dbbox().height())
    )
    assert (
        len(
            [
                inst
                for inst in top.each_inst()
                if inst.cell.name == data["frame"]["master"]
            ]
        )
        == 38
    )
    rows = data["frame"]["pins"]
    pin_names = {r["name"] for r in rows}
    assert pin_names == {
        r["name"] for r in csv.DictReader(Path("pinout.csv").read_text().splitlines())
    }
    assert not pads.verify_links(layout, rows) and len(pin_names) == 38
    assert signoff.lvs(
        top.name,
        pin_names,
        Path("netgen.log").read_text(),
        json.loads(Path("lvs.json").read_text()),
        Path("extracted.spice").read_text(),
    )["passed"]
    assert "DRC COUNT 0\n" in Path("magic.log").read_text()
    assert not ElementTree.parse("checks.lyrdb").findall(".//item")
    assert not Path("routing.drc").read_bytes().strip()
    for name, lib in signoff.CORNERS.items():
        r = signoff.timing(Path(name + ".rpt").read_text())
        assert r["passed"] and {**r, "library": lib} == data["corners"][name]
        print(name, r["setup"], r["hold"])
    print("Verified 38 pad connections, GDS, DRC, LVS and STA", data["sha256"])
    if negative:
        # Break just the route to the southern clock pad. Never write the changed layout.
        clk = next(p for p in rows if p["name"] == "clk")
        assert clk["side"] == "S"
        test = db.Point(round(clk["x"] * 1000), round((clk["y"] + 45) * 1000))
        shapes = [
            s
            for s in top.shapes(layout.layer(69, 20)).each()
            if s.bbox().contains(test)
        ]
        assert len(shapes) == 1
        shapes[0].delete()
        assert "Open pad clk" in pads.verify_links(layout, rows)
        print("Injected clock open was caught")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("run")
    parser.add_argument("--negative", action="store_true")
    args = parser.parse_args()
    verify(args.run, args.negative)
