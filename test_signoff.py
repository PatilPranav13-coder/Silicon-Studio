"""Fast parser, configuration, and electrical negative controls."""

import json
from pathlib import Path
import pytest
from pydantic import ValidationError
import api


def test_only_supported_configurations():
    assert api.Physical(pdk="sky130hd", signoff=True).padPF == 0.28
    assert not api.Physical().signoff
    for fields in (
        {"pdk": "nangate45"},
        {"clocked": False},
        {"padPF": float("nan")},
        {"padPF": 0},
        {"padPF": 3},
    ):
        with pytest.raises(ValidationError):
            api.Physical(**{"signoff": True, "pdk": "sky130hd", **fields})


@pytest.fixture
def checks(monkeypatch):
    pytest.importorskip("klayout.db")
    monkeypatch.syspath_prepend(str(Path("flow").resolve()))
    import signoff

    return signoff


def test_lvs_requires_connected_top_ports(checks):
    # Netgen can find a permutation even when the port itself floats.
    c = {
        "name": ["demo", "demo"],
        "nets": [2, 2],
        "devices": [[["buf", 1]], [["buf", 1]]],
        "pins": [["a", "b"], ["a", "b"]],
        "badelements": [],
        "badnets": [],
    }
    good = "Result: Circuits match uniquely."

    def match(body, log=good):
        return checks.lvs(
            "demo", ["a", "b"], log, [c], ".subckt demo a b\n" + body + "\n.ends\n"
        )

    assert match("X1 a b buf")["passed"]
    bad = match("X1 tmp b buf")
    assert not bad["passed"] and bad["floating"] == ["a"]
    assert not match("X1 a b buf", "Result: Netlists do not match.")["passed"]
    c["properties"] = ["size error"]
    assert not match("X1 a b buf")["passed"]


def test_timing_guard(checks, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    Path("final.def").write_text(
        "\nNETS 2 ;\n- n ( a X ) ( b A ) + USE SIGNAL ;\n- unused ( c X ) + USE SIGNAL ;\nEND NETS"
    )
    report = """Found 1 unannotated drivers.
 c/X
Found 0 partially unannotated drivers.
worst slack max 1.2
worst slack min 0.2
tns max 0.00
tns min 0.00
TIMING COMPLETE"""
    assert checks.timing(report)["passed"]
    for issue in ("(VIOLATED)", "Warning: endpoint", "unconstrained"):
        assert not checks.timing(report + "\n" + issue)["passed"]
    assert not checks.timing(report.replace("c/X", "a/X"))["passed"]
    assert not checks.timing(report.replace("1.2", "-0.4"))["passed"]
    with pytest.raises(ValueError):
        checks.timing("TIMING COMPLETE")


def test_chip_readback(checks, monkeypatch):
    import runpy

    runs = [
        f
        for pattern in ("*/*/signoff.json", "users/*/*/*/signoff.json")
        for f in api.root.glob(pattern)
        if json.loads((f.parent / "source.json").read_text())["top"] == "ember"
        and not json.loads(f.read_text()).get("active")
    ]
    if not runs:
        pytest.skip("Use the saved Ember signoff project for the disconnected pad test")
    verify = runpy.run_path("scripts/check-signoff.py")["verify"]
    monkeypatch.chdir(Path.cwd())
    verify(max(runs, key=lambda f: f.stat().st_mtime).parent, True)
