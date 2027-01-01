"""Engineering wire map for a 7 x 7 mm QFN48, 0.5 mm pitch, top view."""

import csv, math
from pathlib import Path


def xy(pin, radius, pitch):
    j = (pin - 1) % 12
    delta = (j - 5.5) * pitch
    return [(-radius, -delta), (delta, -radius), (radius, delta), (-delta, radius)][
        (pin - 1) // 12
    ]


def distance(p, a, b):
    x, y = b[0] - a[0], b[1] - a[1]
    t = max(0, min(1, ((p[0] - a[0]) * x + (p[1] - a[1]) * y) / (x * x + y * y)))
    return math.dist(p, (a[0] + t * x, a[1] + t * y))


def spacing(a, b, c, d):
    def cross(a, b, c):
        return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])

    if cross(a, b, c) * cross(a, b, d) < 0 and cross(c, d, a) * cross(c, d, b) < 0:
        return 0
    return min(
        distance(a, c, d), distance(b, c, d), distance(c, a, b), distance(d, a, b)
    )


def footprint():
    fp = [
        '(footprint "Studio_QFN48_7x7mm_P0.5mm_EP4.0mm" (version 20221018) (generator silicon_studio) (layer "F.Cu") (attr smd)',
        '(fp_rect (start -3.5 -3.5) (end 3.5 3.5) (stroke (width 0.1) (type default)) (fill none) (layer "F.Fab"))',
        '(fp_rect (start -4 -4) (end 4 4) (stroke (width 0.05) (type default)) (fill none) (layer "F.CrtYd"))',
        '(fp_circle (center -3.5 -3.35) (end -3.36 -3.35) (stroke (width 0.12) (type default)) (fill solid) (layer "F.SilkS"))',
    ]
    for i in range(1, 49):
        x, y = xy(i, 3.3, 0.5)
        size = "0.85 0.25" if i <= 12 or 25 <= i <= 36 else "0.25 0.85"
        fp.append(
            f'(pad "{i}" smd rect (at {x} {-y}) (size {size}) (layers "F.Cu" "F.Paste" "F.Mask"))'
        )
    fp.append('(pad "49" smd rect (at 0 0) (size 4 4) (layers "F.Cu" "F.Mask"))')
    for x in (-1, 1):
        for y in (-1, 1):
            fp.append(
                f'(pad "" smd rect (at {x} {y}) (size 1.55 1.55) (layers "F.Paste"))'
            )
    Path("QFN48.kicad_mod").write_text("\n".join(fp + [")"]) + "\n")


def package(frame):
    by_pin = {p["pin"]: p for p in frame["pins"]}
    if len(by_pin) != len(frame["pins"]) or not set(by_pin) <= set(range(1, 49)):
        raise ValueError("Invalid QFN pin assignment")
    svg = [
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="-4450 -4450 8900 8900" font-family="monospace" font-size="120" text-anchor="middle" fill="#d4dfed">',
        '<rect x="-4450" y="-4450" width="8900" height="8900" rx="100" fill="#101824"/>',
        '<rect x="-3500" y="-3500" width="7000" height="7000" rx="170" stroke="#526176" stroke-width="15" fill="#1a2536"/>',
        '<circle cx="-3230" cy="-3210" r="90" fill="#f0bd69"/>',
        '<rect x="-2000" y="-2000" width="4000" height="4000" rx="100" fill="#253548"/>',
        '<rect x="-950" y="-950" width="1900" height="1900" stroke="#8ca6bb" stroke-width="12" fill="#101824"/>',
        '<text y="-80" font-size="220">QFN48</text><text y="145">1.90 mm die</text><text y="330">TOP VIEW</text>',
    ]
    table = []
    wires = []
    res = {}
    issues = []
    spice = [
        "* Estimated Au wire R and L. Die and finger nodes are numbered by package pin."
    ]
    for pin in range(1, 49):
        p = by_pin.get(pin)
        x, y = xy(pin, 3300, 500)
        u, v = xy(pin, 2250, 300)
        row = dict(
            pin=pin,
            name=p["name"] if p else "NC",
            direction=p["direction"] if p else "NC",
            landX=x,
            landY=y,
            fingerX=u,
            fingerY=v,
        )
        table.append(row)
        color = {
            "INPUT": "#67b8f4",
            "OUTPUT": "#73d8b5",
            "INOUT": "#efb357",
            "NC": "#617183",
        }[row["direction"]]
        angle = 90 * ((pin - 1) // 12)
        svg.append(
            f'<g transform="rotate({-angle})"><rect x="-3500" y="{(pin-1)%12*500-2850}" width="420" height="200" fill="{color}" rx="35"/><text x="-3290" y="{(pin-1)%12*500-2710}" fill="#0e1725">{pin}</text><text x="-3700" y="{(pin-1)%12*500-2710}" text-anchor="end" font-size="85">{row["name"]}</text></g>'
        )
        if not p:
            continue
        if p["side"] != "WSEN"[(pin - 1) // 12]:
            raise ValueError("Bond on wrong package side")
        a, b = round(p["x"] - frame["size"] / 2, 3), round(
            p["y"] - frame["size"] / 2, 3
        )
        # One 25 µm Au wire. 20% loop allowance and ~1 nH/mm.
        length = math.dist((a, b), (u, v)) * 1.20 / 1000
        r = 2.44e-8 * length * 1e-3 / (math.pi * (12.5e-6) ** 2)
        row.update(
            dieX=a,
            dieY=b,
            lengthMM=round(length, 5),
            ohm=round(r, 6),
            nH=round(length, 5),
        )
        res[row["name"]] = r
        if length > 3:
            issues.append(f"Pin {pin} exceeds 3 mm wire budget")
        wires.append(((a, b), (u, v)))
        spice.extend(
            [
                f"R{pin} die{pin} mid{pin} {r:.7f}",
                f"L{pin} mid{pin} finger{pin} {length:.6f}n",
            ]
        )
        svg.append(
            f'<path d="M {x} {-y} L {u} {-v}" stroke="#43566d" stroke-width="77"/><path d="M {a} {-b} L {u} {-v}" stroke="{color}" stroke-width="20"/><circle cx="{a}" cy="{-b}" r="32" fill="{color}"/>'
        )
    gap = min(
        spacing(*pair, *other) for i, pair in enumerate(wires) for other in wires[:i]
    )
    if gap < 75:
        issues.append("Wire spacing below 75 µm center to center")
    with open("bonds.csv", "w") as f:
        writer = csv.DictWriter(
            f,
            fieldnames=[
                "pin",
                "name",
                "direction",
                "landX",
                "landY",
                "fingerX",
                "fingerY",
                "dieX",
                "dieY",
                "lengthMM",
                "ohm",
                "nH",
            ],
        )
        writer.writeheader()
        writer.writerows(table)
    Path("bondmap.svg").write_text("\n".join(svg + ["</svg>"]))
    Path("bonds.spice").write_text("\n".join(spice) + "\n")
    footprint()
    return res, dict(
        name="QFN48",
        bodyMM=7,
        dieMM=frame["size"] / 1000,
        pitchMM=0.5,
        bonds=len(wires),
        nc=48 - len(wires),
        minGapUM=round(gap, 2),
        longestMM=max(p.get("lengthMM", 0) for p in table),
        issues=issues,
        exposedPad="49, unassigned pending substrate and die attach review",
        passed=not issues,
    )
