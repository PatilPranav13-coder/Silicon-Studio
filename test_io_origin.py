"""I/O origin regressions using a real GDS transform and small report fixtures."""

import json
import runpy
from pathlib import Path
from xml.etree import ElementTree as ET

import pytest
from klayout import db

main = runpy.run_path(str(Path(__file__).parent / "scripts/check-io-origin.py"))["main"]
PAD = "sky130_ef_io__gpiov2_pad_wrapped"
LOCAL = "edge-pair: (1,2;1,3)/(1.1,3;1.1,2)"
ROTATED = "edge-pair: (8,21;7,21)/(7,21.1;8,21.1)"


def report(path, items):
    root = ET.Element("report-database")
    entries = ET.SubElement(root, "items")
    for cell, shape, count in items:
        item = ET.SubElement(entries, "item")
        ET.SubElement(item, "cell").text = cell
        ET.SubElement(item, "category").text = "'m3.3ab'"
        ET.SubElement(item, "multiplicity").text = str(count)
        ET.SubElement(ET.SubElement(item, "values"), "value").text = shape
    ET.ElementTree(root).write(path)


@pytest.fixture
def check(tmp_path, monkeypatch):
    layout = db.Layout()
    layout.dbu = 0.001
    top = layout.create_cell("ember")
    pad = layout.create_cell(PAD)
    pad.shapes(layout.layer(68, 20)).insert(db.Box(0, 0, 4000, 4000))
    top.insert(db.CellInstArray(pad.cell_index(), db.Trans(1, False, 10000, 20000)))
    layout.write(str(tmp_path / "final.gds"))

    def run(full, unrouted):
        source = tmp_path / "checks.lyrdb"
        report(source, full)
        original = source.read_bytes()
        monkeypatch.setitem(
            main.__globals__, "build_reference", lambda d, p: report(p, unrouted)
        )
        result = main([str(tmp_path), str(tmp_path / "ring.lyrdb")])
        assert source.read_bytes() == original
        data = json.loads((tmp_path / "ring.json").read_text())
        assert data["explained"] == (result == 0)
        return result, data

    return run


def test_exact_rotated_pad(check):
    code, data = check([("ember", ROTATED, 1)], [(PAD, LOCAL, 1)])
    assert code == 0 and data["same"] == 1
    assert data["transformed"][0]["child"] == PAD
    assert set(data["sha256"]) == {"layout", "full", "unrouted"}


def test_two_extra_markers_fail_and_preserve_evidence(check, capsys):
    code, data = check([("ember", ROTATED, 3)], [(PAD, LOCAL, 1)])
    assert code == 1 and data["same"] == 1
    assert (
        data["different"]
        == [{"cell": "ember", "rule": "m3.3ab", "geometry": ROTATED}] * 2
    )
    assert "Unexplained markers" in capsys.readouterr().err


def test_unrouted_only_fails(check):
    code, data = check([(PAD, LOCAL, 1)], [(PAD, LOCAL, 2)])
    assert code == 1 and data["different"] == []
    assert len(data["unroutedOnly"]) == 1


@pytest.mark.parametrize(
    "changed",
    [
        ROTATED.replace("21.1", "21.101"),
        ROTATED.replace("21.1", "21.1001"),
        ROTATED.replace("/", "|"),
    ],
)
def test_equal_counts_do_not_hide_changed_edges(check, changed):
    code, data = check([("ember", changed, 1)], [(PAD, LOCAL, 1)])
    assert code == 1 and data["same"] == 0
    assert data["different"][0]["geometry"] == changed
    assert data["unroutedOnly"][0]["geometry"] == LOCAL


def test_malformed_marker_rejected(check):
    with pytest.raises(ValueError, match="Malformed"):
        check([("ember", "", 1)], [])


def test_preserve_original_report(tmp_path):
    source = tmp_path / "checks.lyrdb"
    source.write_text("original")
    alias = tmp_path / "ring.lyrdb"
    alias.hardlink_to(source)
    with pytest.raises(SystemExit) as error:
        main([str(tmp_path), str(alias)])
    assert error.value.code == 2 and source.read_text() == "original"


def test_control_keeps_shared_hierarchy_and_detects_modified_metal():
    from flow.io_origin import changed_masters, isolated_masters

    library = db.Layout()
    library.dbu = 0.001
    common = library.create_cell("common")
    metal = library.layer(68, 20)
    common.shapes(metal).insert(db.Box(-1000, 0, 1200, 3200))
    names = [PAD, "second"]
    for name in names:
        master = library.create_cell(name)
        master.insert(db.CellInstArray(common.cell_index(), db.Trans()))
    library.create_cell("unused")
    isolated_masters(library, names)
    assert library.cell("unused") is None
    assert library.cells() >= 4
    cells = list(library.top_cell().each_inst())
    assert len(cells) == 2
    assert cells[1].bbox().left - cells[0].bbox().right == 100000
    assert len([c for c in library.each_cell() if c.name.startswith("common")]) == 1

    die = library.dup()
    die.top_cell().shapes(die.layer(71, 20)).insert(db.Box(0, 0, 100, 100))
    assert not changed_masters(library, die, names)
    die.cell("common").shapes(metal).insert(db.Box(1200, 0, 1201, 3200))
    assert changed_masters(library, die, names) == names


def test_drc_log_counts_records_but_signoff_counts_multiplicity(tmp_path):
    from flow.inspect_layout import verified_marker_count

    path = tmp_path / "checks.lyrdb"
    report(path, [(PAD, LOCAL, 2), ("ember", ROTATED, 1)])
    tree = ET.parse(path)
    ET.SubElement(tree.getroot(), "top-cell").text = "ember"
    tree.write(path)
    log = "    2.6s Total violations: 2\n"
    assert verified_marker_count(path, log, "ember") == 3
    for other in ("", "Total violations: 0", log + log):
        with pytest.raises(ValueError, match="disagree"):
            verified_marker_count(path, other, "ember")
    with pytest.raises(ValueError, match="disagree"):
        verified_marker_count(path, log, "unrelated")


def test_distinct_placed_markers_cannot_reuse_one_reference(check):
    code, data = check(
        [("ember", ROTATED, 1), ("ember", ROTATED.replace("7,21;", "7,21.001;"), 1)],
        [(PAD, LOCAL, 1)],
    )
    assert code == 1 and data["same"] == 1
    assert len(data["different"]) == 1
    assert data["unroutedOnly"] == []


def test_segments_inside_drawn_metal_are_still_reported(tmp_path):
    layout = db.Layout()
    layout.dbu = 0.001
    pad = layout.create_cell(PAD)
    pad.shapes(layout.layer(70, 20)).insert(db.Box(0, 0, 4000, 4000))
    touching = LOCAL.replace("1.1", "1")
    path = tmp_path / "unrouted.lyrdb"
    report(path, [(PAD, LOCAL, 1), (PAD, touching, 2)])
    result = main.__globals__["measure_reference"](layout, path)
    assert result["counts"] == dict(
        touching=2, belowOneDBU=0, separated=1, unmeasured=0
    )
    assert result["nonTouching"][0]["distanceNm"] == 100
    assert result["nonTouching"][0]["boxPlusOneDBUInsideDrawing"]


def test_saved_origin_verification_rejects_tampering(tmp_path):
    from flow import io_origin

    verify = runpy.run_path(str(Path(__file__).parent / "scripts/check-tapeout.py"))[
        "verify_origin"
    ]
    lib = tmp_path / "io-library.lyrdb"
    for target in (lib, tmp_path / "checks.lyrdb"):
        report(target, [(PAD, LOCAL, 1)])
    (tmp_path / "final.gds").write_bytes(b"test stream")
    data = io_origin.compare(tmp_path, lib)
    data.update(
        masters=[PAD],
        changedMasters=[],
        branches={},
        sha256={
            name: io_origin.digest(tmp_path / name)
            for name in ("final.gds", "checks.lyrdb", "io-library.lyrdb")
        },
    )
    summary = dict(
        explained=True,
        matched=1,
        transformed=0,
        masters=1,
        changedMasters=[],
        branches={},
        fullOnly=0,
        libraryOnly=0,
    )
    path = tmp_path / "io-origin.json"
    path.write_text(json.dumps(data))
    verify(tmp_path, None, summary)
    with pytest.raises(ValueError, match="metadata"):
        verify(tmp_path, None, {**summary, "matched": 2})
    path.write_text(json.dumps({**data, "changedMasters": [PAD]}))
    with pytest.raises(ValueError, match="changed pad"):
        verify(tmp_path, None, summary)
    report(lib, [(PAD, LOCAL, 2)])
    with pytest.raises(ValueError, match="digest mismatch"):
        verify(tmp_path, None, summary)
