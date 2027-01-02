"""SKY130A fixed-mode GPIO frame. Coordinates in integer nm throughout."""

from pathlib import Path
import json, re
import klayout.db as db

PREFIX = "sky130_ef_io__"
GPIO = "gpiov2_pad_wrapped"
CONNECT = "connect_vcchib_vccd_and_vswitch_vddio_slice_20um"
EMPTY = "sky130_fd_pr__gendlring__example_559591418081"
# Rotate the north-facing row counterclockwise around the die.
SIDES = "NWSE"
RAILS = {
    "VCCD": 9000,
    "VCCHIB": 2500,
    "VSSD": 42000,
    "VDDA": 14500,
    "VSSA": 50000,
    "VDDIO": 81000,
    "VDDIO_Q": 64000,
    "VSWITCH": 31000,
    "VSSIO": 190000,
    "VSSIO_Q": 58000,
}
ALIAS = dict(VDDIO_Q="VDDIO", VSSIO_Q="VSSIO", VCCHIB="VCCD", VSWITCH="VDDIO")
FEED = dict(VCCD=-34000, VSSD=-48000)
SUPPLIES = {
    "N": ["VDDA", "VDDIO", "VSSIO"],
    "W": ["VSSIO", "VCCD", "VDDIO"],
    "S": ["VSSA", "VSSIO", "VDDIO"],
    "E": ["VDDIO", "VSSD", "VSSIO"],
}
SPAN = 698000
BASE = SPAN + 6035
CENTER = 950000


def mode(inp):
    # HV enables and hold use the cell's own protected ties. DM 001 is
    # high-impedance digital input, 110 is strong push-pull output.
    return {
        "TIE_HI_ESD": "hi",
        "HLD_H_N": "hi",
        "ENABLE_H": "hi",
        "TIE_LO_ESD": "lo",
        "ENABLE_INP_H": "lo",
        "ENABLE_VDDA_H": "lo",
        "ENABLE_VSWITCH_H": "lo",
        "ENABLE_VDDIO": "VCCD",
        "IB_MODE_SEL": "VSSD",
        "VTRIP_SEL": "VSSD",
        "ANALOG_EN": "VSSD",
        "ANALOG_SEL": "VSSD",
        "ANALOG_POL": "VSSD",
        "SLOW": "VSSD",
        "HLD_OVR": "VSSD",
        "DM[2]": "VSSD" if inp else "VCCD",
        "DM[1]": "VSSD" if inp else "VCCD",
        "DM[0]": "VCCD" if inp else "VSSD",
        "OE_N": "VCCD" if inp else "VSSD",
        "INP_DIS": "VSSD" if inp else "VCCD",
        "OUT": "VSSD" if inp else "signal",
        **({"IN": "signal"} if inp else {}),
    }


IO_FILES = (
    "sky130_fd_io.gds",
    "sky130_ef_io.gds",
    PREFIX + GPIO + ".gds",
    PREFIX + CONNECT + ".gds",
)


def remove_empty_example(layout):
    # The distributed GDS defines a zero-shape example under padplhp.
    # Only remove that specific defined cell. Reject unresolved references.
    empty = layout.cell(EMPTY)
    if not empty or not empty.is_empty() or empty.is_ghost_cell():
        raise ValueError("Unexpected SKY130A pad library revision")
    layout.delete_cell(empty.cell_index())


def load_library(layout, io):
    for filename in IO_FILES:
        layout.read(str(io / "gds" / filename))
    remove_empty_example(layout)
    lef = (
        (io / "lef/sky130_ef_io.lef")
        .read_text()
        .split("MACRO " + PREFIX + GPIO + "\n")[1]
        .split("  OBS")[0]
    )
    taps = {}
    for part in lef.split("  PIN ")[1:]:
        match = re.search(r"LAYER met2 ;\s+RECT ([\d.]+) 0.000 ([\d.]+) 2.400 ", part)
        if match:
            taps[part.split()[0]] = round(500 * (float(match[1]) + float(match[2])))
    return taps


def terminals(top, layout):
    ports = {s: [] for s in SIDES}
    power = {"VDD": [], "VSS": []}
    dirs = dict(
        re.findall(
            r"^\s*- (\S+) \+ NET \S+ .*?DIRECTION (\w+)",
            Path("final.def").read_text(),
            re.M,
        )
    )
    for level in (69, 70, 72):
        pins = top.shapes(layout.layer(level, 16))
        for shape in pins.each():
            b = shape.bbox()
            name = shape.property(1)
            if level == 72:
                power[name].append(b)
                continue
            if dirs[name] not in ("INPUT", "OUTPUT") or name in RAILS:
                raise ValueError(
                    "Active frame requires digital inputs and outputs with distinct supply names"
                )
            top.shapes(layout.layer(level, 20)).insert(b)
            if level == 69:
                side = "S" if b.bottom == 0 else "N"
            else:
                side = "W" if b.left == 0 else "E"
            ports[side].append((b.center(), name, dirs[name]))
        pins.clear()
        top.shapes(layout.layer(level, 5)).clear()
    top.shapes(layout.layer(235, 4)).clear()
    if max(map(len, ports.values())) > 9:
        raise ValueError("QFN48 supports up to 36 signals plus 12 supply bonds")
    return ports, power


def frame(layout, io):
    top = layout.top_cell()
    die = top.bbox()
    if abs(layout.dbu - 0.001) > 1e-9 or max(die.width(), die.height()) > 800000:
        raise ValueError("Active frame requires a SKY130A core up to 800 µm per side")
    ports, power = terminals(top, layout)
    move = db.Trans(CENTER - die.center().x, CENTER - die.center().y)
    top.transform(move)
    top.shapes(layout.layer(235, 4)).insert(db.Box(0, 0, 2 * CENTER, 2 * CENTER))
    taps = load_library(layout, io)
    rows = []
    probes = []
    sources = {}

    def metal(level, path, width):
        top.shapes(layout.layer(level, 20)).insert(
            db.Path(path, width, width // 2, width // 2)
        )

    def via(level, point, count=1):
        # via2 / via3 are 0.2 µm, via4 is 0.8 µm.
        size = 800 if level == 71 else 200
        pitch = 1600 if level == 71 else 500
        for i in range(count):
            for j in range(count):
                p = point + db.Vector(
                    (2 * i - count + 1) * pitch // 2, (2 * j - count + 1) * pitch // 2
                )
                top.shapes(layout.layer(level, 44)).insert(
                    db.Box(p, p).enlarged(size // 2)
                )
        for m in [level, level + 1]:
            top.shapes(layout.layer(m, 20)).insert(
                db.Box(point, point).enlarged((pitch * (count - 1) + size) // 2 + 400)
            )

    def probe(net, level, p, terminal):
        probes.append([net, level, p.x, p.y, terminal])

    for name, y in FEED.items():
        r = BASE + y
        metal(
            71,
            [
                db.Point(CENTER + x * r, CENTER + z * r)
                for x, z in ((1, 1), (-1, 1), (-1, -1), (1, -1), (1, 1))
            ],
            4000,
        )
    for rotation, side in enumerate(SIDES):
        orient = db.Trans(rotation, False, CENTER, CENTER)

        def pt(x, y=0):
            return orient * db.Point(x, BASE + y)

        def cell(master, x, y=0):
            c = layout.cell(PREFIX + master)
            if not c or c.is_empty():
                raise ValueError("Missing " + master)
            top.insert(db.CellInstArray(c.cell_index(), orient * db.Trans(x, BASE + y)))

        cell("corner_pad", SPAN + 4000, -6035)
        for start in (-SPAN, SPAN - 96000):
            for k in range(5):
                cell("com_bus_slice_20um", start + k * 20000)
        group = sorted(
            [(orient.inverted() * (move * q), n, d) for q, n, d in ports[side]],
            key=lambda a: a[0].x,
        )
        spaces = [j for j in range(12) if j not in (1, 5, 10)]
        slots = {
            spaces[int((i + 0.5) * 9 / len(group))]: item
            for i, item in enumerate(group)
        }
        for j, rail in zip((1, 5, 10), SUPPLIES[side]):
            slots[j] = (None, rail, "INOUT")
        for j in range(12):
            x = -SPAN + 100000 + j * 100000
            if j not in slots:
                for k in range(5):
                    cell("com_bus_slice_20um", x + k * 20000)
                continue
            q, name, direction = slots[j]
            supply = q is None
            # QFN pin 1 is at the top left, counting CCW viewed from above.
            pin = ((rotation - 1) % 4) * 12 + 12 - j
            master = (
                (name.lower() + ("_lvc" if name in FEED else "_hvc") + "_clamped_pad")
                if supply
                else GPIO
            )
            cell(master, x, 0 if supply else -13000)
            cell(
                CONNECT if rotation == 0 and j == 1 else "com_bus_slice_20um", x + 80000
            )
            if supply:
                cell("com_bus_slice_5um", x + 75000)
            bond = pt(x + (37500 if supply else 42500), 133365 if supply else 133750)
            top.shapes(layout.layer(72, 5)).insert(db.Text(name, db.Trans(bond)))
            top.shapes(layout.layer(72, 16)).insert(db.Box(bond, bond).enlarged(5000))
            top.shapes(layout.layer(72, 20)).insert(db.Box(bond, bond).enlarged(5000))
            probe(name if supply else "PAD_" + name, 72, bond, "bond " + str(pin))
            for rail, y in RAILS.items():
                probe(ALIAS.get(rail, rail), 72, pt(x + 400, y), str(pin) + " " + rail)
            row = dict(
                pin=pin,
                name=name,
                direction=direction,
                side=side,
                x=bond.x / 1000,
                y=bond.y / 1000,
                master=PREFIX + master,
                metal=5,
                length=0,
                ohm=0,
                pF=0,
            )
            rows.append(row)
            if supply:
                if name in FEED:
                    # Two banks of contacts to the M3 windows of the LVC cell.
                    for dx in (12000, 62000):
                        tap = pt(x + dx, FEED[name])
                        metal(70, [tap, pt(x + dx, 2000)], 4000)
                        via(70, tap, 7)
                    grid = "VDD" if name == "VCCD" else "VSS"
                    b = min(
                        power[grid], key=lambda t: abs(t.center().y - die.center().y)
                    )
                    source = db.Point(
                        b.left + 1000 if side == "W" else b.right - 1000, b.center().y
                    )
                    tip = move * source
                    target = db.Point(pt(0, FEED[name]).x, tip.y)
                    metal(72, [target, tip], 4000)
                    via(71, target, 2)
                    probe(name, 72, tip, "core " + grid)
                    sources[grid] = [
                        source.x / 1000,
                        source.y / 1000,
                        abs(tip.x - target.x) / 1000,
                    ]
                continue
            inp = direction == "INPUT"
            ties = {"hi": -17000, "lo": -19500}
            config = mode(inp)
            for tie, height in ties.items():
                xs = [x + taps[k] for k, v in config.items() if v == tie]
                metal(70, [pt(min(xs), height), pt(max(xs), height)], 800)
            for key, net in config.items():
                at = x + taps[key]
                on = pt(at, -12300)
                expected = (
                    name if net == "signal" else f"{pin}_{net}" if net in ties else net
                )
                probe(expected, 69, on, str(pin) + " " + key)
                if net == "signal":
                    continue
                landing = pt(at, ties.get(net, FEED.get(net)))
                metal(69, [on, landing], 400)
                via(69, landing)
                if net in FEED:
                    via(70, landing)
            at = x + taps["IN" if inp else "OUT"]
            landing = pt(at, -64000)
            level = 69 if side in "NS" else 70
            metal(69, [pt(at, -12300), landing], 400)
            if level == 70:
                via(69, landing)
            # Bend outer tracks first. Keep this section outside the core.
            bend = BASE - 85000 - abs(2 * j - 11) * 6500
            a = orient * q
            elbow = orient * db.Point(q.x, bend)
            turn = orient * db.Point(at, bend)
            boundary = (die.height() if level == 69 else die.width()) // 2
            start = orient * db.Point(q.x, boundary + 650)
            metal(level, [start, elbow, turn, landing], 800)
            # Narrow overlap keeps the DEF terminal clear of adjacent core tracks.
            metal(level, [a, start], 200 if level == 69 else 300)
            probe(name, level, a, "core " + name)
            row.update(
                coreX=a.x / 1000,
                coreY=a.y / 1000,
                metal=level - 67,
                length=(BASE - 12300 - q.y + abs(at - q.x)) / 1000,
            )
    for c in list(layout.top_cells()):
        if c != top:
            layout.prune_cell(c.cell_index(), -1)
    if any(c.is_empty() for c in layout.each_cell()):
        raise ValueError("Empty cell in assembled GDS")
    layout.write("final.gds")
    read = db.Layout()
    read.read("final.gds")
    if read.top_cell().name != top.name or read.top_cell().bbox() != db.Box(
        0, 0, CENTER * 2, CENTER * 2
    ):
        raise ValueError("GDS frame dimensions or top cell changed")
    rows.sort(key=lambda p: p["pin"])
    Path("probes.json").write_text(json.dumps(probes))
    return read, dict(
        pins=rows,
        size=2 * CENTER / 1000,
        offset=[move.disp.x / 1000, move.disp.y / 1000],
        master=PREFIX + GPIO,
        sources=sources,
        omittedEmptyExample=EMPTY,
    )


def check(layout, probes):
    # Probe physical drawing layers only. Ignore all labels and pin markers.
    ex = db.LayoutToNetlist(db.RecursiveShapeIterator(layout, layout.top_cell(), []))
    metals = {}
    for level in range(69, 73):
        m = ex.make_polygon_layer(layout.layer(level, 20))
        metals[level] = m
        ex.connect(m)
        if level > 69:
            cuts = ex.make_polygon_layer(layout.layer(level - 1, 44))
            ex.connect(cuts, metals[level - 1])
            ex.connect(cuts, m)
    ex.extract_netlist()
    by_name = {}
    by_net = {}
    errors = []
    for name, level, x, y, terminal in probes:
        net = ex.probe_net(metals[level], db.Point(x, y))
        if not net:
            errors.append("No metal at " + terminal)
            continue
        key = (net.circuit().name, net.cluster_id)
        if by_name.setdefault(name, key) != key:
            errors.append("Open " + name + " at " + terminal)
        other = by_net.setdefault(key, name)
        if other != name:
            errors.append("Short " + name + " to " + other + " at " + terminal)
    return errors


def simulation(io, top, rows):
    """Use the PDK's powered functional view and the same fixed straps as GDS."""
    fd = (io / "verilog/sky130_fd_io.v").read_text()
    ef = (io / "verilog/sky130_ef_io.v").read_text()
    start = fd.index("module sky130_fd_io__top_gpiov2 (")
    body = fd[fd.rindex("/*", 0, start) : fd.index("endmodule", start) + 9]
    start = ef.index("module " + PREFIX + GPIO + " (")
    wrapped = ef[: ef.index("module ")] + ef[start : ef.index("endmodule", start) + 9]
    Path("gpio_models.v").write_text(
        "`timescale 1ns/1ps\n" + body + "\n" + wrapped + "\n"
    )
    netlist = Path("routed.v").read_text()
    ports = re.findall(r"^\s*(input|output)\s+(\[[^\]]+\]\s+)?(\w+);", netlist, re.M)
    header = netlist[: netlist.index(";") + 1]
    wires = [
        "// Functional model with ideal supplies. Board pins use the original bus names.",
        header,
    ]
    for direction, size, name in ports:
        wires.extend([f"{direction} {size}{name};", f"wire {size}__io_{name};"])
    wires += [
        "supply1 __io_VCCD, __io_VDDIO, __io_VDDA;",
        "supply0 __io_VSSD, __io_VSSIO, __io_VSSA;",
        f"{top}__core __io_core ("
        + ", ".join(f".{n}(__io_{n})" for _, _, n in ports)
        + ");",
    ]
    for row in rows:
        if row["direction"] == "INOUT":
            continue
        n = row["name"]
        pin = row["pin"]
        inp = row["direction"] == "INPUT"
        pad = f"__pad_{pin}"
        wires += [
            f"wire {pad}, {pad}_hi, {pad}_lo;",
            f"assign {pad} = {n};" if inp else f"assign {n} = {pad};",
        ]
        signals = {
            "signal": "__io_" + n,
            "hi": pad + "_hi",
            "lo": pad + "_lo",
            "VCCD": "__io_VCCD",
            "VSSD": "__io_VSSD",
        }
        cfg = {k: signals[v] for k, v in mode(inp).items()}
        cfg["DM"] = "{" + ",".join(cfg.pop(f"DM[{b}]") for b in (2, 1, 0)) + "}"
        cfg.update({k: "__io_" + ALIAS.get(k, k) for k in RAILS})
        cfg["PAD"] = pad
        wires.append(
            PREFIX
            + GPIO
            + f" __io_pad_{pin} (\n  "
            + ",\n  ".join(f".{k}({v})" for k, v in cfg.items())
            + ");"
        )
    wires.append("endmodule")
    Path("packaged.v").write_text(
        netlist.replace("module " + top + " (", "module " + top + "__core (", 1)
        + "\n"
        + "\n".join(wires)
        + "\n"
    )
