"""Independent OpenRCX extraction, static timing matrix and DC supply analysis."""

from pathlib import Path
import csv, re, shutil, math
from pads import extend_spef
from signoff import timing, run, CORNERS

RC = ("min", "nom", "max")
PVT = {"slow": ("max", 1.60), "typical": ("nom", 1.80), "fast": ("min", 1.95)}
CMD = ["openroad", "-no_init", "-no_splash", "-exit"]


def technology(hd, rc):
    lef = (hd / "techlef" / ("sky130_fd_sc_hd__" + rc + ".tlef")).read_text()
    layers = {}
    for name, body in re.findall(r"^LAYER (\w+)\s+(.*?)^END \1\s*$", lef, re.M | re.S):

        def number(kind):
            m = re.search(kind + r"\s+([.\dEe+-]+)", body)
            return float(m[1]) if m else None

        r = number(r"RESISTANCE(?: RPERSQ)?")
        if not r:
            continue
        layers[name] = (
            r,
            number("WIDTH"),
            number("EDGECAPACITANCE"),
            number("CAPACITANCE CPERSQDIST"),
        )
    return layers


def feeds(rows, layers, load):
    result = []
    for row in rows:
        if row["direction"] == "INOUT":
            continue
        # Geometry in µm. M2 GPIO escape is 0.4 wide, main run 0.8.
        escape = 51.7
        pieces = [
            ("met2", escape, 0.4),
            ("met" + str(row["metal"]), row["length"] - escape, 0.8),
        ]
        cap = res = 0
        for name, length, width in pieces:
            sheet, _, edge, area = layers[name]
            res += length * sheet / width
            cap += length * (2 * edge + area * width)
        if row["metal"] == 3:
            res += layers["via2"][0]
        result.append(
            dict(
                row,
                pF=round(cap, 8),
                ohm=round(res, 5),
                pinPF=load if row["direction"] == "OUTPUT" else 0,
            )
        )
    return result


def extract(root, hd, rc, rows, load):
    rules = root / "libs.tech/openlane" / ("rules.openrcx.sky130A." + rc + ".calibre")
    spef = "core_" + rc + ".spef"
    text = run(
        CMD + ["extract_rc.tcl"], "extract_" + rc + ".log", RULES=str(rules), SPEF=spef
    )
    if "EXTRACTION COMPLETE" not in text or "[ERROR" in text:
        raise ValueError("RC extraction incomplete")
    raw = Path(spef).read_text()
    nets = dict(re.findall(r"^\*D_NET (\S+) ([^\s]+)", raw, re.M))
    cap = sum(map(float, nets.values()))
    res = sum(
        float(line.split()[3])
        for part in raw.split("*RES\n")[1:]
        for line in part.split("*END")[0].splitlines()
        if line.strip()
    )
    if not (cap > 0 and res > 0 and math.isfinite(cap + res)):
        raise ValueError("Empty or invalid SPEF")
    layers = technology(hd, rc)
    routed = feeds(rows, layers, load)
    extend_spef(routed, 0, spef, "io_" + rc + ".spef")
    return (
        layers,
        routed,
        dict(
            rules=rules.name,
            nets=len(nets),
            capPF=round(cap, 6),
            resOhm=round(res, 4),
            feedPF=round(sum(r["pF"] for r in routed), 6),
        ),
    )


def power(p, frame, layers, bond, corner, lib, maps):
    rc, volts = PVT[corner]
    # set_layer_rc expects kOhm/µm for wires and kOhm per cut in this Liberty.
    lines = []
    for name, (res, width, _, _) in layers.items():
        if name.startswith(("met", "li1")):
            lines.append(
                f"set_layer_rc -layer {name} -resistance {res/width/1000:.12g}"
            )
        elif name.startswith(("via", "mcon")):
            lines.append(f"set_layer_rc -via {name} -resistance {res/1000:.12g}")
    Path("power_rc.tcl").write_text("\n".join(lines) + "\n")
    for net, (x, y, _) in frame["sources"].items():
        Path(net + ".loc").write_text(f'{x},{y},1.6,{volts if net=="VDD" else 0}\n')
    text = run(
        CMD + ["integrity.tcl"],
        "power_" + corner + ".rpt",
        VOLTS=str(volts),
        ACTIVITY=str(p["activity"]),
        CORNER=lib,
        SPEF="io_" + rc + ".spef",
    )
    if "POWER COMPLETE" not in text or "[ERROR" in text:
        raise ValueError("PDNSim incomplete")
    total = float(re.search(r"^Total\s+\S+\s+\S+\s+\S+\s+(\S+)", text, re.M)[1])
    item = dict(rc=rc, volts=volts, mW=total * 1000, mA=total * 1000 / volts)
    for net, (x, y, length) in frame["sources"].items():
        if (
            "All shapes on net " + net + " are connected" not in text
            or "sources from: " + net + ".loc" not in text
        ):
            raise ValueError("Missing PDN connectivity or sources")
        for suffix in ("csv", "em"):
            with open(net + "." + suffix) as f:
                contents = list(csv.reader(f))
            records = contents[1:]
            if not records:
                raise ValueError("No grid results")
            maps[suffix].extend([[corner, net] + line for line in records])
            values = [float(line[-1]) for line in records]
            if not all(map(math.isfinite, values)):
                raise ValueError("Invalid power results")
            if suffix == "csv":
                drop = 1000 * (volts - min(values) if net == "VDD" else max(values))
            else:
                peak = 1000 * max(map(abs, values))
        rail = "VCCD" if net == "VDD" else "VSSD"
        # Upper estimate for one path to the clamped pad: feed, ring, tap,
        # parallel via banks and bond wire. Internal clamp metal is excluded.
        pad = next(row for row in frame["pins"] if row["name"] == rail)
        dist = abs(y + frame["offset"][1] - pad["y"]) + 25
        r = (
            layers["met5"][0] * length / 4
            + layers["via4"][0] / 4
            + layers["met4"][0] * dist / 4
            + layers["via3"][0] / 49
            + layers["met3"][0] * (36 if net == "VDD" else 50) / 4
            + bond[rail]
        )
        item[net] = dict(
            gridMV=round(drop, 5),
            peakMA=round(peak, 6),
            feedOhm=round(r, 5),
            feedMV=round(item["mA"] * r, 5),
        )
    item["lossMV"] = round(
        sum(item[n]["gridMV"] + item[n]["feedMV"] for n in frame["sources"]), 5
    )
    item["percent"] = round(item["lossMV"] / (10 * volts), 5)
    item["warnings"] = [x for x in text.splitlines() if "[WARNING" in x]
    item["passed"] = (
        0 < item["percent"] <= p["dropLimit"] and total > 0 and not item["warnings"]
    )
    return item


def matrix(root, p, frame, bond):
    hd = root / "libs.ref/sky130_fd_sc_hd"
    io = root / "libs.ref/sky130_fd_io"
    # Conservative characterized capacitance at the GPIO OUT (core-facing) pin.
    loads = []
    for lib in (io / "lib").glob("*wrapped*lib"):
        if "1v80_3v30" in lib.name or "1v60_3v00" in lib.name:
            loads.append(
                float(
                    re.search(
                        r"pin \(OUT\)\s*\{[^{}]*?\scapacitance : ([.\d]+)",
                        lib.read_text(),
                    )[1]
                )
            )
    if len(loads) != 2:
        raise ValueError("GPIO timing views missing")
    tables = {}
    rcs = {}
    grid = {}
    corners = {}
    maps = {"csv": [], "em": []}
    for rc in RC:
        print("STAGE OpenRCX " + rc, flush=True)
        tables[rc], rows, rcs[rc] = extract(root, hd, rc, frame["pins"], max(loads))
        if rc == "nom":
            shutil.copyfile("io_nom.spef", "chip.spef")
            nominal = {r["name"]: r for r in rows}
            for row in frame["pins"]:
                if row["direction"] != "INOUT":
                    row.update(nominal[row["name"]])
                else:
                    row["pinPF"] = 0
    if len({r["nets"] for r in rcs.values()}) != 1 or not all(
        rcs["min"][key] < rcs["nom"][key] < rcs["max"][key]
        for key in ("capPF", "resOhm")
    ):
        raise ValueError("Extraction net counts or corner ordering invalid")
    for corner, suffix in CORNERS.items():
        lib = str(hd / "lib" / ("sky130_fd_sc_hd__" + suffix + ".lib"))
        print("STAGE Timing and supply analysis " + corner, flush=True)
        for rc in RC:
            tag = corner if rc == PVT[corner][0] else corner + "_" + rc
            text = run(
                CMD + ["timing.tcl"],
                tag + ".rpt",
                CORNER=lib,
                SPEF="io_" + rc + ".spef",
            )
            corners[tag] = dict(library=suffix, rc=rc, **timing(text))
        grid[corner] = power(p, frame, tables[PVT[corner][0]], bond, corner, lib, maps)
    for ext, file in [("csv", "voltages.csv"), ("em", "currents.csv")]:
        with open(file, "w") as f:
            writer = csv.writer(f)
            writer.writerow(
                ["Corner", "Rail"]
                + Path("VDD." + ext).read_text().splitlines()[0].split(",")
            )
            writer.writerows(maps[ext])
    return corners, dict(
        rc=rcs,
        grid=grid,
        activity=p["activity"],
        dropLimit=p["dropLimit"],
        gpioPF=max(loads),
    )
