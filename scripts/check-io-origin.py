"""Compare SKY130 metal spacing findings with an unrouted copy of the I/O ring."""

import argparse
import json
import sys
import tempfile
from decimal import Decimal
from pathlib import Path
from klayout import db

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import pdks
from flow import io_origin


def compare(directory, ref):
    result = io_origin.compare(directory, ref)
    result["unrouted"] = result.pop("reference")
    result["unroutedOnly"] = result.pop("referenceOnly")
    return result


def measure_reference(layout, report):
    """Inspect derived DRC segments against the original datatype 20 drawings.

    Segment distance is not a wire clearance. Never use this diagnostic to
    drop a marker, accept a waiver or alter the result of the comparison.
    """
    dbu = Decimal(str(layout.dbu))
    regions = {}
    counts = dict(touching=0, belowOneDBU=0, separated=0, unmeasured=0)
    details = []
    for (cell, rule, shape), count in sorted(io_origin.markers(report).items()):
        pair = io_origin.edge_pair(shape, db.Trans(), dbu)
        metal = rule.split(".")[0]
        if not pair or metal not in ("m1", "m2", "m3", "m4") or not layout.cell(cell):
            counts["unmeasured"] += count
            continue
        first, second = (db.Edge(*points) for points in pair[1])
        gap = db.DEdgePair(db.DEdge(first), db.DEdge(second)).distance()
        if gap == 0:
            counts["touching"] += count
            continue
        counts["belowOneDBU" if gap < 1 else "separated"] += count
        key = cell, metal
        if key not in regions:
            layer = layout.layer(67 + int(metal[1]), 20)
            regions[key] = db.Region(layout.cell(cell).begin_shapes_rec(layer)).merged()
        box = (first.bbox() + second.bbox()).enlarged(1)
        details.append(
            dict(
                cell=cell,
                rule=rule,
                geometry=shape,
                multiplicity=count,
                distanceNm=round(gap * layout.dbu * 1000, 6),
                boxPlusOneDBUInsideDrawing=(db.Region(box) - regions[key]).is_empty(),
            )
        )
    return dict(dbuNm=layout.dbu * 1000, counts=counts, nonTouching=details)


def build_reference(directory, report):
    kit = pdks.ROOT / "sky130hd" / pdks.CATALOG["sky130hd"]["revision"]
    sys.path.insert(0, str(kit))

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
        io_origin.spacing_report(
            fixture, report, "Unrouted I/O metal spacing comparison"
        )
    return measure_reference(l, report)


def check(directory, report):
    geometry = build_reference(directory, report)
    result = compare(directory, report)
    result["referenceGeometry"] = geometry
    result["klayout"] = db.__version__
    result["sha256"] = {}
    for label, path in (
        ("layout", directory / "final.gds"),
        ("full", directory / "checks.lyrdb"),
        ("unrouted", report),
    ):
        result["sha256"][label] = io_origin.digest(path)
    report.with_suffix(".json").write_text(json.dumps(result, indent=2))
    print(
        "Reported on both layouts",
        result["same"],
        "additional full-die findings",
        len(result["different"]),
        "unrouted-only findings",
        len(result["unroutedOnly"]),
    )
    for category, label in (
        ("different", "Full die"),
        ("unroutedOnly", "Unrouted ring"),
    ):
        for item in result[category][:10]:
            print(
                f"{label}: {item['rule']} in {item['cell']} — {item['geometry']}",
                file=sys.stderr,
            )
    if not result["explained"]:
        print(
            f"Unexplained markers. See {report.with_suffix('.json')}", file=sys.stderr
        )
    return result["explained"]


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("directory", type=Path)
    parser.add_argument("report", type=Path)
    args = parser.parse_args(argv)
    if args.report.suffix != ".lyrdb":
        parser.error("Specify a .lyrdb output file")
    for output in (args.report, args.report.with_suffix(".json")):
        for name in ("checks.lyrdb", "final.gds"):
            source = args.directory / name
            if output.resolve() == source.resolve() or (
                output.exists() and source.exists() and output.samefile(source)
            ):
                parser.error("Use a separate path for the comparison")
    return 0 if check(args.directory, args.report) else 1


if __name__ == "__main__":
    sys.exit(main())
