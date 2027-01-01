"""Recheck the six observed metal spacing rules on an unrouted copy of the I/O ring.

Retain the original report and all markers. This procedure never grants waivers.
"""

import argparse, json, sys, tempfile, re
from collections import Counter
from pathlib import Path
from xml.etree import ElementTree as ET
from klayout import db

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import pdks


def markers(path):
    return Counter(
        (
            i.findtext("cell"),
            i.findtext("category").strip("'"),
            i.findtext("values/value"),
        )
        for i in ET.parse(path).findall(".//item")
    )


def compare(directory, ref):
    raw = markers(directory / "checks.lyrdb")
    baseline = markers(ref)
    # Hierarchical DRC may report a child marker in the parent after
    # an external wire touches that net. Compare both edges in integer nm.
    unmatched = raw - baseline
    remaining = baseline - raw
    matches = []
    if unmatched:
        l = db.Layout()
        l.read(str(directory / "final.gds"))
        top = l.top_cell()

        def coords(shape, t):
            if not shape.startswith("edge-pair: "):
                return None
            points = re.findall(r"(-?[0-9.]+),(-?[0-9.]+)", shape)
            if len(points) != 4:
                return None
            p = [
                t * db.Point(round(float(x) * 1000), round(float(y) * 1000))
                for x, y in points
            ]
            return sorted([sorted((p[0], p[1])), sorted((p[2], p[3]))])

        for key in list(unmatched.elements()):
            cell, rule, shape = key
            q = coords(shape, db.Trans())
            if cell != top.name or q is None:
                continue
            for inst in top.each_inst():
                for child, r, geom in list(remaining):
                    entry = child, r, geom
                    if (
                        child == inst.cell.name
                        and rule == r
                        and remaining[entry]
                        and q == coords(geom, inst.trans)
                    ):
                        remaining[entry] -= 1
                        unmatched[key] -= 1
                        matches.append(
                            dict(
                                rule=r,
                                child=child,
                                local=geom,
                                top=shape,
                                transform=str(inst.trans),
                            )
                        )
                        break
                else:
                    continue
                break

    def counts(items):
        return dict(Counter(rule for _, rule, _ in items.elements()))

    return dict(
        full=counts(raw),
        unrouted=counts(baseline),
        same=sum((raw & baseline).values()) + len(matches),
        transformed=matches,
        different=[
            dict(cell=cell, rule=rule, geometry=shape)
            for cell, rule, shape in unmatched.elements()
        ],
        originalByCell=dict(Counter(cell for cell, _, _ in raw.elements())),
    )


def check(directory, report):
    kit = pdks.ROOT / "sky130hd" / pdks.CATALOG["sky130hd"]["revision"]
    sys.path.insert(0, str(kit))
    from klayout_drc import Deck, euclidian

    l = db.Layout()
    l.read(str(directory / "final.gds"))
    top = l.top_cell()
    for idx in l.layer_indexes():
        top.shapes(idx).clear()
    for inst in list(top.each_inst()):
        if not inst.cell.name.startswith("sky130_ef_io__"):
            inst.delete()
    for c in list(l.top_cells()):
        if c != top:
            l.prune_cell(c.cell_index(), -1)
    if not any(i.cell.name.endswith("gpiov2_pad_wrapped") for i in top.each_inst()):
        raise ValueError("Expected SKY130A active pad frame")
    with tempfile.TemporaryDirectory() as tmp:
        fixture = Path(tmp) / "unrouted.gds"
        l.write(str(fixture))
        deck = Deck(
            str(fixture),
            str(report),
            "Unrouted I/O metal spacing comparison",
            threads=2,
        )
        for i in range(1, 5):
            m = deck.polygons(f"{67+i}/0-4,6-43,45-*")
            wide = m.sized(-1.5).sized(1.5)
            narrow = m - wide
            if i <= 2:
                narrow.space(0.14, euclidian).output(f"m{i}.2")
            spacing = 0.28 if i <= 2 else 0.4
            (
                wide.separation(narrow, spacing, euclidian)
                + wide.space(spacing, euclidian)
            ).output(f"m{i}." + ("5ab" if i == 4 else "3ab"))
        deck.write()
    result = compare(directory, report)
    report.with_suffix(".json").write_text(json.dumps(result, indent=2))
    print(
        "Reported on both layouts",
        result["same"],
        "additional full-die findings",
        len(result["different"]),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("directory", type=Path)
    parser.add_argument("report", type=Path)
    args = parser.parse_args()
    if args.report.resolve() == (args.directory / "checks.lyrdb").resolve():
        parser.error("Use a separate path for the comparison")
    check(args.directory, args.report)
