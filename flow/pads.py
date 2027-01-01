"""SKY130A bare bond pad frame and its explicit RC extension to core SPEF."""

import csv, re
from pathlib import Path
import klayout.db as db

SIDES = ("S", "E", "N", "W")


def plan(mod, width, height):
    names = []
    for port, spec in mod["ports"].items():
        count = len(spec["bits"])
        names.extend(
            [port]
            if count == 1
            else [f"{port}[{i+spec.get('offset',0)}]" for i in range(count)]
        )
    # Stable bus order simplifies correlation between the DEF and pad map.
    names.sort()
    if len(names) > 96 or any(
        not re.fullmatch(r"[a-zA-Z_]\w*(?:\[\d+\])?", n) or n in ("VDD", "VSS")
        for n in names
    ):
        raise ValueError(
            "Use up to 96 simple signal pins, excluding reserved VDD and VSS"
        )
    tcl = []
    for side in range(4):
        pins = names[(len(names) * side) // 4 : (len(names) * (side + 1)) // 4]
        length = width if side % 2 == 0 else height
        if (length - 29) / max(1, len(pins) - 1) < 2.5:
            raise ValueError("Increase core size for pad pin spacing")
        for j, n in enumerate(pins):
            q = (
                14.5 + (length - 29) * j / (len(pins) - 1)
                if len(pins) > 1
                else length / 2
            )
            layer, x, y = [
                ("met2", q, 0),
                ("met3", width, q),
                ("met2", q, height),
                ("met3", 0, q),
            ][side]
            tcl.append(
                f"place_pin -pin_name {{{n}}} -layer {layer} -location {{{x} {y}}} -force_to_die_boundary"
            )
    Path("pins.tcl").write_text("\n".join(tcl) + "\n")


def frame(layout, pad_file):
    top = layout.top_cell()
    if abs(layout.dbu - 0.001) > 1e-9:
        raise ValueError("SKY130 nanometer grid required")
    die = top.bbox()
    # Keep the core hierarchy, but move external pin markers to the pad surface.
    padlib = db.Layout()
    padlib.read(str(pad_file))
    master = padlib.top_cell()
    pad = layout.create_cell(master.name)
    pad.copy_tree(master)
    if pad.bbox() != db.Box(-2700, -2700, 62700, 72700):
        raise ValueError("Unexpected pad dimensions")
    pad.shapes(layout.layer(72, 5)).clear()
    ports = {s: [] for s in SIDES}
    supplies = {}
    dirs = dict(
        re.findall(
            r"^\s*- (\S+) \+ NET \S+ .*?DIRECTION (\w+)",
            Path("final.def").read_text(),
            re.M,
        )
    )
    for level in (69, 70, 72):
        metal = top.shapes(layout.layer(level, 20))
        pins = top.shapes(layout.layer(level, 16))
        for shape in pins.each():
            b = shape.bbox()
            name = shape.property(1)
            if level == 72:
                supplies.setdefault(name, []).append(b)
            else:
                # DEF importer uses pin-purpose geometry, which alone is not routing metal.
                metal.insert(b)
                if level == 69:
                    side = "S" if b.bottom == 0 else "N"
                else:
                    side = "W" if b.left == 0 else "E"
                ports[side].append(
                    (b.center().x if level == 69 else b.center().y, name)
                )
        pins.clear()
        top.shapes(layout.layer(level, 5)).clear()
    top.shapes(layout.layer(235, 4)).clear()
    for side in SIDES:
        ports[side].sort()
        if side in ("E", "W"):
            group = ports[side]
            power = "VSS" if side == "E" else "VDD"
            rail = min(
                supplies[power], key=lambda b: abs(b.center().y - die.center().y)
            )
            group.insert(len(group) // 2, (rail.center().y, power))
    max_count = max(map(len, ports.values()))
    radius = max(
        (max_count - 1) * 45000 + 130000, max(die.width(), die.height()) // 2 + 160000
    )
    center = radius + 65000
    offset = [center - die.center().x, center - die.center().y]
    top.transform(db.Trans(*offset))
    top.shapes(layout.layer(235, 4)).insert(db.Box(0, 0, 2 * center, 2 * center))
    rows = []
    for side, group in ports.items():
        vertical = side in ("S", "N")
        sign = -1 if side in ("S", "W") else 1

        def point(a, b):
            return (
                db.Point(center + a, center + sign * b)
                if vertical
                else db.Point(center + sign * b, center + a)
            )

        for j, (q, name) in enumerate(group):
            slot = (2 * j - len(group) + 1) * 45000
            power = name in supplies
            level = 72 if power else (69 if vertical else 70)
            pin = q + offset[0 if vertical else 1] - center
            start = (die.width() if not vertical else die.height()) // 2
            if power:
                b = min(supplies[name], key=lambda b: abs(b.center().y - q))
                start = sign * (
                    (b.right - 1000 if sign > 0 else b.left + 1000) - die.center().x
                )
            via = point(slot, radius - 36500)
            p = point(slot, radius)
            trans = db.Trans(
                0 if vertical else 1,
                False,
                p.x + (-30000 if vertical else 35000),
                p.y + (-35000 if vertical else -30000),
            )
            top.insert(db.CellInstArray(pad.cell_index(), trans))
            top.shapes(layout.layer(72, 5)).insert(db.Text(name, db.Trans(p)))
            top.shapes(layout.layer(72, 16)).insert(
                db.Box(p.x - 5000, p.y - 5000, p.x + 5000, p.y + 5000)
            )
            # Outer lanes bend first so the routes never cross on the same side.
            bend = radius - 55000 - abs(2 * j - len(group) + 1) * 1700
            route = [point(pin, start), point(pin, bend), point(slot, bend), via]
            path = db.Path(route, 2400 if power else 800, 0, 800)
            top.shapes(layout.layer(level, 20)).insert(path)
            if not power:
                for cut in range(level, 71):
                    top.shapes(layout.layer(cut, 44)).insert(
                        db.Box(via.x - 100, via.y - 100, via.x + 100, via.y + 100)
                    )
                    top.shapes(layout.layer(cut + 1, 20)).insert(
                        db.Box(via.x - 400, via.y - 400, via.x + 400, via.y + 400)
                    )
            length = round(path.length() / 1000, 3)
            # OpenROAD platform nominal wire RC, with resistance scaled by width.
            cap = 0 if power else length * (0.000136233 if vertical else 0.000214962)
            ohms = (
                0
                if power
                else (
                    length
                    * (1.22132 * 0.14 / 0.8 if vertical else 0.166281 * 0.30 / 0.8)
                    + (0.376635 + 3.368786 if vertical else 0.376635)
                )
            )
            contact = point(pin, start - 100)
            rows.append(
                dict(
                    coreX=contact.x / 1000,
                    coreY=contact.y / 1000,
                    name=name,
                    direction=dirs[name],
                    side=side,
                    x=p.x / 1000,
                    y=p.y / 1000,
                    metal=level - 67,
                    length=length,
                    pF=round(cap, 7),
                    ohm=round(ohms, 5),
                )
            )
    if set(dirs) != {r["name"] for r in rows} or len(rows) != len(dirs):
        raise ValueError("Missing or duplicate pad terminals")
    with open("pinout.csv", "w") as f:
        writer = csv.DictWriter(f, fieldnames=rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)
    layout.write("final.gds")
    read = db.Layout()
    read.read("final.gds")
    if read.top_cell().name != top.name or read.top_cell().bbox() != db.Box(
        0, 0, center * 2, center * 2
    ):
        raise ValueError("Padded GDS readback failed")
    return read, dict(
        pins=rows,
        offset=[x / 1000 for x in offset],
        size=center * 2 / 1000,
        master=pad.name,
    )


def extend_spef(rows, pad_pf, source="final.spef", target="chip.spef"):
    # Separate the DEF boundary node from the external port. Retain all
    # extracted core parasitics and add a pi segment to each bond pad.
    data = Path(source).read_text()
    if "*C_UNIT 1 PF" not in data or "*R_UNIT 1 OHM" not in data:
        raise ValueError("SPEF units unsupported")
    parts = data.split("*D_NET ")
    nodes = {}
    for part in parts[1:]:
        for name in re.findall(r"^\*P (\S+) ", part, re.M):
            nodes[name] = part.split()[0] + ":990001"
    pads = {row["name"]: row for row in rows if row["direction"] != "INOUT"}
    if nodes.keys() != pads.keys():
        raise ValueError("Every signal pad needs a routed SPEF net")
    pieces = [parts[0]]
    for part in parts[1:]:
        if "*CAP\n" not in part:
            raise ValueError("Missing capacitance in SPEF")
        head, tail = part.split("*CAP\n", 1)
        # Coupling entries may reference other ports.
        tail = re.sub(r"(?<!\S)\S+(?!\S)", lambda m: nodes.get(m[0], m[0]), tail)
        found = re.search(r"^\*P (\S+) ", head, re.M)
        if found:
            name = found[1]
            row = pads[name]
            pad_pf_local = row.get("pinPF", pad_pf)
            node = nodes[name]
            cap = row["pF"] / 2
            net, total = head.splitlines()[0].split()
            head = (
                f"{net} {float(total)+2*cap+pad_pf_local:.9g}\n"
                + head.split("\n", 1)[1]
            )
            c, r = tail.split("*RES\n")
            # A new R segment has a unique internal node in the port net.
            if tail.count(node) == 0:
                raise ValueError("Unconnected pad " + name)
            n = len(c.splitlines()) + 1
            c += f"{n} {node} {cap:.9g}\n{n+1} {name} {cap+pad_pf_local:.9g}\n"
            n = len(r.split("*END")[0].splitlines()) + 1
            tail = (
                c
                + "*RES\n"
                + r.replace("*END", f'{n} {name} {node} {row["ohm"]}\n*END', 1)
            )
        pieces.append(head + "*CAP\n" + tail)
    Path(target).write_text("*D_NET ".join(pieces))


def verify_links(layout, rows):
    """Probe real drawing layers, without assigning connectivity from net labels."""
    top = layout.top_cell()
    ex = db.LayoutToNetlist(db.RecursiveShapeIterator(layout, top, []))
    metals = [ex.make_polygon_layer(layout.layer(i, 20)) for i in range(69, 73)]
    for i, layer in enumerate(metals):
        ex.connect(layer)
        if i:
            via = ex.make_polygon_layer(layout.layer(68 + i, 44))
            ex.connect(via, metals[i - 1])
            ex.connect(via, layer)
    ex.extract_netlist()
    errors = []
    seen = {}
    for pad in rows:

        def probe(layer, x, y):
            net = ex.probe_net(
                metals[layer - 2],
                db.Point(round(x / layout.dbu), round(y / layout.dbu)),
            )
            return net.cluster_id if net else None

        outer = probe(5, pad["x"], pad["y"])
        inner = probe(pad["metal"], pad["coreX"], pad["coreY"])
        if not outer or inner != outer:
            errors.append("Open pad " + pad["name"])
        if outer in seen:
            errors.append("Short between " + pad["name"] + " and " + seen[outer])
        seen[outer] = pad["name"]
    return errors
