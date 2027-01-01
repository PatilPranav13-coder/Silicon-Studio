from pathlib import Path
import json, re, sys, os
import klayout.db as db
from def2stream import merge_gds


def stream(name):
    print("STAGE GDSII merge", flush=True)
    # KLayout resolves LEFs relative to the technology base directory.
    xml = Path("tech.lyt").read_text()
    # The merged GDS sets the layout database unit. Keep DEF geometry on
    # that same grid, even when the DEF distance unit differs (FreePDK45).
    library = db.Layout()
    library.read("cells.gds")
    dbu = library.dbu
    del library
    xml = re.sub(
        r"(<lefdef>.*?<dbu>).*?</dbu>",
        lambda m: m[1] + str(dbu) + "</dbu>",
        xml,
        flags=re.S,
    )
    xml = re.sub(
        r"<base-path>.*?</base-path>",
        "<base-path>" + os.getcwd() + "/</base-path>",
        xml,
    )
    xml = re.sub(
        r"<lef-files>.*?</lef-files>",
        "<lef-files>tech.lef</lef-files><lef-files>cells.lef</lef-files>",
        xml,
    )
    Path("local.lyt").write_text(xml)
    if merge_gds(db, "local.lyt", "", "final.def", name, "cells.gds", "", "final.gds"):
        raise ValueError("Missing or unreferenced GDS cells")
    layout = db.Layout()
    layout.read("final.gds")
    top = layout.top_cell()
    print(top.name, top.dbbox(), layout.cells(), layout.dbu)
    if top.name != name or top.is_empty() or layout.cells() < 2:
        raise ValueError("Stream verification failed")
    from inspect_layout import def_stage

    die = def_stage("final")
    box = top.dbbox()
    if any(
        abs(delta) > dbu
        for delta in (
            box.left,
            box.bottom,
            box.right - die["width"],
            box.top - die["height"],
        )
    ):
        raise ValueError("GDS and DEF extents disagree")
    return layout


if __name__ == "__main__":
    stream(json.load(open("config.json"))["top"])
