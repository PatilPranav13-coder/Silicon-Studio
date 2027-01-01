"""GPIO arc estimates for a fixed external load and transition. No extrapolation."""

import argparse, bisect, csv, json, math, re, subprocess
from pathlib import Path

VIEWS = {"SS": "ss_ss_100C_1v60_3v00", "TT": "tt_tt_025C_1v80_3v30"}


def view(name, root):
    filename = (
        "sky130A/libs.ref/sky130_fd_io/lib/sky130_ef_io__gpiov2_pad_wrapped_"
        + name
        + ".lib"
    )
    if root:
        return (root / filename).read_text()
    return subprocess.check_output(
        [
            "docker",
            "run",
            "--network=none",
            "--read-only",
            "--user=65534:65534",
            "--rm",
            "--pull=never",
            "silicon-sky-tapeout:1",
            "cat",
            "/opt/sky/" + filename,
        ],
        text=True,
        timeout=90,
    )


def interpolate(table, transition, load):
    def numbers(s):
        return [float(n) for n in s.split(",")]

    x, y = [numbers(row) for row in re.findall(r'index_[12]\("([^"]+)"', table)]
    values = [
        numbers(row)
        for row in re.findall(r'"([^"]+)"', table.split("values(")[1].split(");")[0])
    ]
    if len(x) != len(values) or any(len(v) != len(y) for v in values):
        raise ValueError("Invalid Liberty table")

    def locate(axis, t):
        if not axis[0] <= t <= axis[-1]:
            raise ValueError(f"{t} outside characterized range {axis[0]} to {axis[-1]}")
        i = max(0, bisect.bisect_left(axis, t) - 1)
        return i, (t - axis[i]) / (axis[i + 1] - axis[i])

    i, u = locate(x, transition)
    j, v = locate(y, load)
    return round(
        sum(
            values[i + a][j + b] * m * n
            for a, m in enumerate((1 - u, u))
            for b, n in enumerate((1 - v, v))
        ),
        6,
    )


def characterize(library, inp):
    if 'time_unit : "1ns"' not in library or '"pf"' not in library:
        raise ValueError("Unsupported Liberty units")
    target = "IN" if inp else "PAD"
    source = "PAD" if inp else "OUT"
    condition = (
        "!IB_MODE_SEL & !VTRIP_SEL" if inp else "!OE_N & DM[2] & DM[1] & !DM[0] & !SLOW"
    )
    pin = library.split("pin (" + target + ") {")[1].split("\n\t\tpin (")[0]
    (arc,) = [
        part
        for part in pin.split("timing () {")[1:]
        if f'related_pin : "{source}"' in part and condition in part
    ]
    tables = {}
    for key in ("cell_rise", "cell_fall", "rise_transition", "fall_transition"):
        tables[key] = arc.split(key + " (")[1].split("}")[0]
    return tables


def estimate(folder, output, root, transition, load):
    frame = json.loads((folder / "signoff.json").read_text())["frame"]
    results = []
    for corner, name in VIEWS.items():
        lib = view(name, root)
        pad = float(
            re.search(r"pin \(PAD\)\s*\{[^{}]*?\scapacitance : ([.\d]+)", lib)[1]
        )
        arcs = {inp: characterize(lib, inp) for inp in (True, False)}
        for rc in ("min", "nom", "max"):
            data = (folder / f"io_{rc}.spef").read_text()
            if "*C_UNIT 1 PF" not in data:
                raise ValueError("Unexpected SPEF units")
            caps = {
                port: float(part.split()[1])
                for part in data.split("*D_NET ")[1:]
                for port in re.findall(r"^\*P (\S+) ", part, re.M)
            }
            for row in frame["pins"]:
                if row["direction"] == "INOUT":
                    continue
                inp = row["direction"] == "INPUT"
                total = caps[row["name"]] if inp else pad + load
                values = {
                    key: interpolate(table, transition, total)
                    for key, table in arcs[inp].items()
                }
                results.append(
                    dict(
                        view=name,
                        rc=rc,
                        pin=row["pin"],
                        net=row["name"],
                        arc="PAD to IN" if inp else "OUT to PAD",
                        transitionNS=transition,
                        loadPF=total,
                        **values,
                    )
                )
    with output.open("w") as f:
        writer = csv.DictWriter(f, fieldnames=list(results[0]))
        writer.writeheader()
        writer.writerows(results)
    for name in VIEWS.values():
        for arc in ("PAD to IN", "OUT to PAD"):
            print(
                name,
                arc,
                max(
                    max(x["cell_rise"], x["cell_fall"])
                    for x in results
                    if x["arc"] == arc and x["view"] == name
                ),
                "ns",
            )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("run", type=Path)
    parser.add_argument("csv", type=Path)
    parser.add_argument("--pdk-root", type=Path)
    parser.add_argument("--transition", type=float, default=0.15)
    parser.add_argument("--load", type=float, default=5)
    args = parser.parse_args()
    if not (0 < args.transition < math.inf and 0 <= args.load < math.inf):
        parser.error("Invalid transition or load")
    estimate(args.run, args.csv, args.pdk_root, args.transition, args.load)
