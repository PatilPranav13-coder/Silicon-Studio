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
