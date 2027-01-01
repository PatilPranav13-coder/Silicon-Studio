"""Configuration and failure cases for the active GPIO flow."""

import csv, sys
from pathlib import Path
import pytest
from pydantic import ValidationError
import api, isolated

sys.path.insert(0, str(Path("flow").resolve()))
import qfn


def test_tapeout_constraints():
    settings = dict(tapeout=True, signoff=True, pdk="sky130hd")
    assert api.Physical(**settings).activity == 0.1
    for wrong in (
        dict(pdk="nangate45"),
        dict(signoff=False),
        dict(clocked=False),
        dict(activity=0),
        dict(activity=float("nan")),
        dict(dropLimit=16),
    ):
        with pytest.raises(ValidationError):
            api.Physical(**{**settings, **wrong})
    assert len(set(isolated.ARTIFACTS)) == len(isolated.ARTIFACTS)
    assert not set(isolated.ACTIVE_FILES) & set(isolated.BASIC + isolated.SIGN_FILES)


def test_gpio_controls():
    pytest.importorskip("klayout.db")
    import gpio

    for inp in [False, True]:
        m = gpio.mode(inp)
        assert m["ENABLE_H"] == m["HLD_H_N"] == m["TIE_HI_ESD"] == "hi"
        assert m["ANALOG_EN"] == "VSSD"
        assert m["ENABLE_VDDIO"] == "VCCD"
        assert m["IN" if inp else "OUT"] == "signal"
        assert (m["OE_N"] == "VCCD") == inp
        assert (m["INP_DIS"] == "VCCD") != inp
        assert [int(m[f"DM[{i}]"] == "VCCD") for i in (2, 1, 0)] == (
            [0, 0, 1] if inp else [1, 1, 0]
        )


def test_wire_geometry_and_empty_pins(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    assert qfn.spacing((0, 0), (100, 100), (100, 0), (0, 100)) == 0
    assert qfn.spacing((0, 0), (0, 100), (80, 0), (80, 100)) == 80
    assert qfn.xy(1, 3300, 500) == (-3300, 2750)
    assert qfn.xy(48, 3300, 500) == (-2750, 3300)
    pins = [
        dict(name="a", direction="INPUT", side="W", x=210, y=1100, pin=5),
        dict(name="b", direction="OUTPUT", side="W", x=210, y=1000, pin=6),
    ]
    f = dict(size=1900, pins=pins)
    _, good = qfn.package(f)
    assert good["passed"] and good["nc"] == 46
    assert len(list(csv.DictReader(Path("bonds.csv").read_text().splitlines()))) == 48
    pins[1]["y"] = 1120
    assert not qfn.package(f)[1]["passed"]
    pins[1]["pin"] = 5
    with pytest.raises(ValueError):
        qfn.package(f)


def test_spef_uses_individual_gpio_loads(monkeypatch, tmp_path):
    pytest.importorskip("klayout.db")
    import pads

    monkeypatch.chdir(tmp_path)
    Path("core.spef").write_text(
        "*C_UNIT 1 PF\n*R_UNIT 1 OHM\n"
        + "".join(
            f"*D_NET *{i} 0.01\n*CONN\n*P {n} I\n*CAP\n1 {n} 0.01\n*RES\n1 {n} *{i}:1 1\n*END\n"
            for i, n in enumerate(("i", "o"), 1)
        )
    )
    pads.extend_spef(
        [
            dict(name="i", direction="INPUT", pF=0.04, pinPF=0, ohm=10),
            dict(name="o", direction="OUTPUT", pF=0.03, pinPF=0.034, ohm=20),
        ],
        0.28,
        "core.spef",
        "extended.spef",
    )
    s = Path("extended.spef").read_text()
    assert "*D_NET *1 0.05\n" in s and "*D_NET *2 0.074\n" in s
    assert "1 i *1:1" not in s and "o *2:990001 20" in s


def test_grid_budget_is_enforced(monkeypatch, tmp_path):
    pytest.importorskip("klayout.db")
    import integrity

    monkeypatch.chdir(tmp_path)

    def worker(*args, **kwargs):
        for net, v in [("VDD", 1.799), ("VSS", 0.001)]:
            Path(net + ".csv").write_text(f"voltage\n{v}\n")
            Path(net + ".em").write_text("current\n0.00001\n")
        return "Total 0 0 0 0.00018\nPOWER COMPLETE\n" + "".join(
            f"All shapes on net {n} are connected\nsources from: {n}.loc\n"
            for n in ("VDD", "VSS")
        )

    monkeypatch.setattr(integrity, "run", worker)
    frame = dict(
        sources=dict(VDD=[1, 2, 100], VSS=[1, 3, 100]),
        pins=[dict(name=n, y=2) for n in ("VCCD", "VSSD")],
        offset=[0, 0],
    )
    layers = {n: (0.01, 1, 1, 1) for n in ("met3", "met4", "met5", "via3", "via4")}

    def get(limit):
        return integrity.power(
            dict(activity=0.1, dropLimit=limit),
            frame,
            layers,
            dict(VCCD=0.08, VSSD=0.08),
            "typical",
            "lib",
            dict(csv=[], em=[]),
        )

    assert get(5)["passed"] and not get(0.01)["passed"]
    assert get(5)["lossMV"] > 2
