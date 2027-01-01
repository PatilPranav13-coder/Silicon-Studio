"""Inspect the stream read back by KLayout, and the DEF stage checkpoints."""

import re, json, math
from pathlib import Path


def geometry(layout, active=False):
    top = layout.top_cell()
    xml = Path("tech.lyt").read_text()
    names = {}
    for k, num in re.findall(r"'([\w.]+) : (\d+/\d+)'", xml):
        names.setdefault(num, k.split(".")[0])
    layers = []
    budget = 2500000
    order = layout.layer_indexes()
    if active:
        priority = [(76, 20), (72, 20), (71, 20), (70, 20), (69, 20), (68, 20)]

        def rank(index):
            i = layout.get_info(index)
            key = (i.layer, i.datatype)
            return priority.index(key) if key in priority else len(priority)

        order = sorted(order, key=rank)
    for index in order:
        info = layout.get_info(index)
        number = f"{info.layer}/{info.datatype}"
        name = names.get(number, number)
        polygons = []
        shapes = top.begin_shapes_rec(index)
        omitted = False
        while not shapes.at_end():
            if budget <= 0:
                omitted = True
                break
            shape = shapes.shape()
            if shape.is_box() or shape.is_path() or shape.is_polygon():
                poly = shape.polygon.transformed(shapes.itrans()).resolved_holes()
                coords = [v for p in poly.each_point_hull() for v in (p.x, p.y)]
                budget -= len(coords)
                polygons.append(coords)
            shapes.next()
        if polygons or omitted:
            layers.append(
                dict(number=number, name=name, polygons=polygons, omitted=omitted)
            )
    if not layers:
        raise ValueError("No GDS geometry")
    return layers


def def_stage(name):
    text = Path(name + ".def").read_text()
    units = int(re.search(r"UNITS DISTANCE MICRONS (\d+)", text)[1])
    width, height = [
        int(v) / units
        for v in re.search(r"DIEAREA \( 0 0 \) \( (\d+) (\d+)", text).groups()
    ]
    rows = [
        [int(x) / units, int(y) / units, int(n) * int(w) / units]
        for x, y, n, w in re.findall(
            r"^ROW \S+ \S+ (\d+) (\d+) \S+ DO (\d+) BY 1 STEP (\d+)", text, re.M
        )
    ]
    sizes = {}
    master = None
    for line in Path("cells.lef").read_text().splitlines():
        parts = line.split()
        if not parts:
            continue
        if parts[0] == "MACRO":
            master = parts[1]
        if master and parts[0] == "SIZE":
            sizes[master] = [float(parts[1]), float(parts[3])]
            master = None
    cells = []
    for inst, master, x, y in re.findall(
        r"^\s*- (\S+) (\S+) [^;]*?\+ (?:PLACED|FIXED) \( (\d+) (\d+) \)",
        text.split("END COMPONENTS")[0],
        re.M,
    ):
        if master in sizes:
            cells.append([inst, master, int(x) / units, int(y) / units, *sizes[master]])
    pins = [
        [n, int(x) / units, int(y) / units]
        for n, x, y in re.findall(
            r"- (\S+) \+ NET [^;]*?\+ (?:PLACED|FIXED) \( (\d+) (\d+) \)",
            text.split("END PINS")[0],
        )
    ]
    return dict(width=width, height=height, rows=rows, cells=cells, pins=pins)


def report(layout, p, checks=None):
    physical = Path("physical.log").read_text()

    def last(pattern, integer=False):
        found = re.findall(pattern, physical)
        if not found:
            return None
        return (int if integer else float)(found[-1])

    stages = {k: def_stage(k) for k in ("floorplan", "placement", "clock", "final")}
    if checks:
        scene = stages["final"]
        info = checks["frame"]
        dx, dy = info["offset"]
        scene.update(width=info["size"], height=info["size"], rows=[], pins=[])
        for cell in scene["cells"]:
            cell[2] += dx
            cell[3] += dy
        for pin in info["pins"]:
            w, h = (65.4, 75.4) if pin["side"] in "NS" else (75.4, 65.4)
            scene["cells"].append(
                [
                    "PAD_" + pin["name"],
                    pin.get("master", info["master"]),
                    pin["x"] - w / 2,
                    pin["y"] - h / 2,
                    w,
                    h,
                ]
            )
    top = layout.top_cell()
    if any(
        abs(actual - stages["final"][key]) > 0.001
        for actual, key in [
            (top.dbbox().width(), "width"),
            (top.dbbox().height(), "height"),
        ]
    ):
        raise ValueError("GDS and DEF extents disagree")
    if any(c.is_empty() for c in layout.each_cell()):
        raise ValueError("Empty GDS cell")
    if not all(
        "All shapes on net " + net + " are connected" in physical
        for net in ("VSS", "VDD")
    ):
        raise ValueError("Missing power connectivity results")
    drc = int(
        re.search(r"Total violations: (\d+)", Path("verification.log").read_text())[1]
    )
    stats = dict(
        drc=drc,
        routeDRC=last(r"Number of violations = (\d+)", True),
        wire=last(r"Total wire length = ([\d.]+) um"),
        vias=last(r"Total number of vias = (\d+)", True),
        setup=last(r"worst slack max ([-\d.]+)"),
        hold=last(r"worst slack min ([-\d.]+)"),
        util=last(r"(\d+)% utilization"),
        buffers=last(r"Total number of Buffers Inserted: (\d+)", True),
        antenna=last(r"Found (\d+) net violations", True),
        powerGrid=True,
    )
    if stats["routeDRC"] is None or stats["wire"] is None:
        raise ValueError("No routing metrics")
    if checks:
        corners = checks["corners"].values()
        stats.update(
            setup=min(c["setup"] for c in corners), hold=min(c["hold"] for c in corners)
        )
        checks["passed"] = bool(
            checks["lvs"]["passed"]
            and not checks["links"]
            and not checks["magic"]
            and all(c["passed"] for c in corners)
            and stats["drc"] == stats["antenna"] == stats["routeDRC"] == 0
        )
        if checks.get("active"):
            active = checks["active"]
            checks["passed"] = (
                checks["passed"]
                and active["package"]["passed"]
                and all(g["passed"] for g in active["grid"].values())
            )
        stats["signoffPassed"] = checks["passed"]
        checks["routing"] = stats
        Path("signoff.json").write_text(json.dumps(checks, indent=2))
    result = dict(
        checks=checks,
        top=top.name,
        dbu=layout.dbu,
        platform=p["pdk"],
        revision=p["kit"]["revision"],
        stats=stats,
        stages=stages,
        layers=geometry(layout, p.get("tapeout")),
        hierarchy=[c.name for c in layout.each_cell()],
    )
    Path("layout.json").write_text(json.dumps(result, separators=(",", ":")))
    print("GDS VERIFIED", stats, flush=True)
