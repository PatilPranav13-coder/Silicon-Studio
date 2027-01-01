"""Read back both GDSII files in an Ember-8 Studio project and check their reports."""

import json
import hashlib
from pathlib import Path
import sys
from xml.etree import ElementTree
from klayout import db


def verify(directory):
    remaining = {"sky130hd", "nangate45"}
    for file in sorted(
        directory.glob("*/run.json"),
        key=lambda path: path.stat().st_mtime,
        reverse=True,
    ):
        run = json.loads(file.read_text())
        if run["action"] != "Physical" or run["status"] != "Passed":
            continue
        root = file.parent
        config = json.loads((root / "config.json").read_text())
        kit = config["pdk"]
        if kit not in remaining:
            continue
        report = json.loads((root / "layout.json").read_text())
        assert (
            report["platform"] == kit
            and report["revision"] == config["kit"]["revision"]
        )
        assert report["stats"] == run["stats"]
        gds = (root / "final.gds").read_bytes()
        layout = db.Layout()
        layout.read_bytes(gds)
        top = layout.top_cell()
        assert top.name == config["top"] == "ember"
        assert layout.cells() > 1 and not any(c.is_empty() for c in layout.each_cell())
        bbox = top.dbbox()
        for edge, value in zip(
            [bbox.left, bbox.bottom, bbox.right, bbox.top],
            [
                0,
                0,
                report["stages"]["final"]["width"],
                report["stages"]["final"]["height"],
            ],
        ):
            assert abs(edge - value) <= layout.dbu
        stats = run["stats"]
        assert stats["drc"] == stats["routeDRC"] == stats["antenna"] == 0
        assert not ElementTree.parse(root / "checks.lyrdb").findall(".//item")
        assert not (root / "routing.drc").read_bytes().strip()
        assert stats["powerGrid"] and stats["setup"] >= 0 and stats["hold"] >= 0
        assert b"*D_NET" in (root / "final.spef").read_bytes()
        simulated = [
            f.parent
            for f in directory.glob("*/run.json")
            if (job := json.loads(f.read_text())).get("layout") == root.name
            and job["status"] == "Passed"
        ]
        assert any(
            "PASS Ember sum=55 final=18" in (d / "log").read_text()
            and (d / "trace.vcd").stat().st_size
            for d in simulated
        ), "No passing gate trace"
        print(
            kit, root.name, bbox, layout.cells(), hashlib.sha256(gds).hexdigest(), stats
        )
        remaining.remove(kit)
    assert not remaining, remaining


if __name__ == "__main__":
    verify(Path(sys.argv[1]))
