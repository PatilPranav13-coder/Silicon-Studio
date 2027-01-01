"""Recheck the six observed metal spacing rules on an unrouted copy of the I/O ring.

Retain the original report and all markers. This procedure never grants waivers.
"""

import argparse, hashlib, json, sys, tempfile, re
from decimal import Decimal
from collections import Counter
from pathlib import Path
from xml.etree import ElementTree as ET
from klayout import db

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import pdks


def markers(path):
    tree = ET.parse(path)
    if tree.getroot().tag != "report-database" or tree.find("items") is None:
        raise ValueError(f"Invalid KLayout report: {path}")
    result = Counter()
    for item in tree.findall("items/item"):
        cell = item.findtext("cell")
        rule = item.findtext("category", "").strip("'")
        values = item.findall("values/value")
        count = int(item.findtext("multiplicity", "1"))
        if not cell or not rule or len(values) != 1 or not values[0].text or count < 1:
            raise ValueError(f"Malformed or unsupported marker in {path}")
        result[cell, rule, values[0].text] += count
    return result


def edge_pair(shape, transform, dbu):
    # Compare only exact grid points. Rounding could hide a new violation.
    number = r"(-?\d+(?:\.\d+)?)"
    point = number + "," + number
    edge = r"\(" + point + ";" + point + r"\)"
    match = re.fullmatch("edge-pair: " + edge + "([/|])" + edge, shape)
    if not match:
        return None
    values = list(match.groups())
    separator = values.pop(4)
    coords = [Decimal(v) / dbu for v in values]
    if any(v != int(v) for v in coords):
        return None
    points = [
        transform * db.Point(int(x), int(y)) for x, y in zip(coords[::2], coords[1::2])
    ]
    return separator, sorted([sorted(points[:2]), sorted(points[2:])])


def differences(items):
    return [
        dict(cell=cell, rule=rule, geometry=shape)
        for cell, rule, shape in sorted(items.elements())
    ]


def compare(directory, ref):
    raw = markers(directory / "checks.lyrdb")
    baseline = markers(ref)
    # Hierarchical DRC may report a child marker in the parent after
    # an external wire touches that net. Compare both edges in integer nm.
    unmatched = raw - baseline
    remaining = baseline - raw
    matches = []
    if unmatched and remaining:
        layout = db.Layout()
        layout.read(str(directory / "final.gds"))
        top = layout.top_cell()
        dbu = Decimal(str(layout.dbu))

        for key in list(unmatched.elements()):
            cell, rule, shape = key
            q = edge_pair(shape, db.Trans(), dbu)
            if cell != top.name or q is None:
                continue
            for inst in top.each_inst():
                if inst.is_complex() or inst.is_regular_array():
                    continue
                for child, r, geom in list(remaining):
                    entry = child, r, geom
                    if (
                        child == inst.cell.name
                        and rule == r
                        and remaining[entry]
                        and q == edge_pair(geom, inst.trans, dbu)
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
        different=differences(unmatched),
        unroutedOnly=differences(remaining),
        explained=not (+unmatched or +remaining),
        originalByCell=dict(Counter(cell for cell, _, _ in raw.elements())),
    )


def build_reference(directory, report):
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


def check(directory, report):
    build_reference(directory, report)
    result = compare(directory, report)
    result["klayout"] = db.__version__
    result["sha256"] = {}
    for label, path in (
        ("layout", directory / "final.gds"),
        ("full", directory / "checks.lyrdb"),
        ("unrouted", report),
    ):
        with path.open("rb") as stream:
            result["sha256"][label] = hashlib.file_digest(stream, "sha256").hexdigest()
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
