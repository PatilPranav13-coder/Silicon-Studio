"""Attribute SKY130 metal spacing findings without changing the signoff result."""

import hashlib
import json
import re
import tempfile
from collections import Counter
from decimal import Decimal
from pathlib import Path
from xml.etree import ElementTree as ET

from klayout import db


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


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


def compare(directory, ref, layout=None):
    raw = markers(directory / "checks.lyrdb")
    baseline = markers(ref)
    # Hierarchical DRC may report a child marker in the parent after
    # an external wire touches that net. Compare both edges in integer nm.
    unmatched = raw - baseline
    remaining = baseline - raw
    matches = []
    if unmatched and remaining:
        if layout is None:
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
        reference=counts(baseline),
        same=sum((raw & baseline).values()) + len(matches),
        transformed=matches,
        different=differences(unmatched),
        referenceOnly=differences(remaining),
        explained=not (+unmatched or +remaining),
        originalByCell=dict(Counter(cell for cell, _, _ in raw.elements())),
    )


def spacing_report(fixture, report, title):
    """Replay the installed deck's M1–M4 spacing operations, recording each branch."""
    from klayout_drc import Deck, euclidian

    deck = Deck(str(fixture), str(report), title, threads=2)
    counts = {}

    def emit(layer, rule):
        before = deck.rdb.num_items()
        layer.output(rule)
        return deck.rdb.num_items() - before

    for i in range(1, 5):
        metal = deck.polygons(f"{67+i}/0-4,6-43,45-*")
        wide = metal.sized(-1.5).sized(1.5)
        narrow = metal - wide
        minimum = 0.14 if i <= 2 else 0.30
        spacing = 0.28 if i <= 2 else 0.40
        rule = f"m{i}." + ("5ab" if i == 4 else "3ab")
        counts[f"m{i}"] = dict(
            narrow=emit(narrow.space(minimum, euclidian), f"m{i}.2"),
            wideToNarrow=emit(wide.separation(narrow, spacing, euclidian), rule),
            wide=emit(wide.space(spacing, euclidian), rule),
            # Diagnostic only. This does not check the wider spacing requirement.
            unsplitMinimumClear=metal.space(minimum, euclidian).data.is_empty(),
        )
    deck.write()
    return counts


def isolated_masters(library, names):
    """Use only the PDK hierarchy. Share child cells and leave 100 µm between masters."""
    top = library.create_cell("ISOLATED_IO")
    cursor = 0
    for name in names:
        cell = library.cell(name)
        if not cell or cell.is_empty() or cell.is_ghost_cell():
            raise ValueError("Unknown SKY130 I/O master " + name)
        box = cell.bbox()
        move = db.Trans(cursor - box.left, -box.bottom)
        top.insert(db.CellInstArray(cell.cell_index(), move))
        cursor += box.width() + round(100 / library.dbu)
    for cell in list(library.top_cells()):
        if cell != top:
            library.prune_cell(cell.cell_index(), -1)


def changed_masters(library, layout, names):
    # LayoutDiff includes global layer definitions. Align empty layer slots so
    # only the shapes, instances and properties within each hierarchy matter.
    for layer in layout.layer_infos():
        library.layer(layer)
    for layer in library.layer_infos():
        layout.layer(layer)
    return [
        name
        for name in names
        if not db.LayoutDiff().compare(library.cell(name), layout.cell(name), 0, 0)
    ]


def audit(directory, layout, io):
    """Independently read the pinned pad files, never deriving controls from die shapes."""
    import gpio

    names = sorted(
        {
            inst.cell.name
            for inst in layout.top_cell().each_inst()
            if inst.cell.name.startswith(gpio.PREFIX)
        }
    )
    if gpio.PREFIX + gpio.GPIO not in names:
        raise ValueError("Missing SKY130 GPIO master")
    library = db.Layout()
    fingerprints = {}
    for filename in gpio.IO_FILES:
        path = io / "gds" / filename
        fingerprints[filename] = digest(path)
        library.read(str(path))
    isolated_masters(library, names)
    report = directory / "io-library.lyrdb"
    with tempfile.TemporaryDirectory() as tmp:
        fixture = Path(tmp) / "isolated.gds"
        library.write(str(fixture))
        branches = spacing_report(fixture, report, "Separated SKY130 I/O masters")
    # Only normalize the known, defined, shape-free example after writing the control.
    gpio.remove_empty_example(library)
    changed = changed_masters(library, layout, names)
    result = compare(directory, report, layout)
    result["explained"] = result["explained"] and not changed
    result.update(
        klayout=db.__version__,
        sha256={
            name: digest(directory / name)
            for name in ("final.gds", "checks.lyrdb", report.name)
        },
        libraryFiles=fingerprints,
        masters=names,
        changedMasters=changed,
        branches=branches,
    )
    (directory / "io-origin.json").write_text(json.dumps(result, indent=2))
    return dict(
        explained=result["explained"],
        matched=result["same"],
        transformed=len(result["transformed"]),
        fullOnly=len(result["different"]),
        libraryOnly=len(result["referenceOnly"]),
        masters=len(names),
        changedMasters=changed,
        branches=branches,
    )
