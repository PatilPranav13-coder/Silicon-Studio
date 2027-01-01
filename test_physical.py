from pathlib import Path
import json, os, time, pytest
import api, isolated, pdks
from demo import demo
from fastapi.testclient import TestClient

c = TestClient(api.app, base_url="http://127.0.0.1:8010")


@pytest.fixture
def store(tmp_path, monkeypatch):
    monkeypatch.setattr(api, "root", tmp_path)
    return c.put("/api/new", json=demo).json()


def test_physical_limits(store):
    for fields in (
        {"pdk": "../bad"},
        {"width": 36},
        {"height": 20, "width": 20},
        {"utilization": 66, "density": 40},
        {"aspect": 10},
        {"margin": 0},
    ):
        assert (
            c.post(
                "/api/" + store + "/Physical", json=dict(demo, physical=fields)
            ).status_code
            == 422
        )
    assert (
        c.get("/api/download/" + store + "/" + "0" * 32 + "/final.gds").status_code
        == 404
    )
    with pytest.raises(ValueError):
        isolated.pack({"../source.v": b""})


def test_registry_tampering(tmp_path, monkeypatch):
    monkeypatch.setattr(pdks, "ROOT", tmp_path)
    key = "nangate45"
    monkeypatch.setitem(
        pdks.CATALOG,
        key,
        {
            "revision": "testing",
            "files": {"cells.lib": ["local.lib", pdks.digest(b"known")]},
        },
    )
    (tmp_path / "local.lib").write_bytes(b"known")
    assert pdks.install(key, tmp_path)["active"]
    pdks.activate(key, False)
    with pytest.raises(ValueError):
        pdks.payload(key)
    pdks.activate(key, True)
    (pdks.folder(key) / "cells.lib").write_bytes(b"altered")
    assert not pdks.inspect(key)["valid"]
    with pytest.raises(ValueError):
        pdks.payload(key)


def launch(store, action, data, timeout=60):
    url = "/api/" + store + "/"
    job = c.post(url + action, json=data).json()
    root = url + job["id"] + "/"
    until = time.monotonic() + timeout
    while time.monotonic() < until:
        job = json.loads(c.get(root + "run.json").json())
        if job["status"] != "Running":
            return job, root
        time.sleep(0.3)
    raise AssertionError("Timeout")


def test_fail_closed(store, monkeypatch):
    monkeypatch.setattr(isolated, "image_id", lambda name: "")
    job, path = launch(store, "Sandbox", demo)
    assert job["status"] == "Failed" and "unavailable" in c.get(path + "log").json()


@pytest.mark.skipif(
    not isolated.image_id(isolated.TEST), reason="Sandbox image not installed"
)
@pytest.mark.parametrize(
    "bench,ok",
    [
        ("", True),
        ('module studio_tb; initial $error("failure"); endmodule', False),
        ('module studio_tb; initial $fatal(1,"failed"); endmodule', False),
        (
            'module studio_tb; initial begin $display("Hello"); $finish; end endmodule',
            True,
        ),
        ("module studio_tb; bad statement", False),
    ],
)
def test_icarus(store, bench, ok):
    job, path = launch(store, "Sandbox", dict(demo, sandbox=bench))
    assert (job["status"] == "Passed") == ok, c.get(path + "log").json()
    if not bench:
        assert "count" in c.get(path + "trace.vcd").json()
    assert c.get("/api/" + store).json()["project"]["files"] == demo["files"]


@pytest.mark.skipif(
    os.getenv("RUN_GDS") != "1", reason="Set RUN_GDS=1 for full integration"
)
@pytest.mark.parametrize("kit", ["nangate45", "sky130hd"])
def test_ember(store, kit):
    from klayout import db

    sources = {f.name: f.read_text() for f in Path("examples/ember").glob("*")}
    data = dict(demo, files=sources, top="ember", physical={"pdk": kit})
    job, path = launch(store, "Physical", data, 650)
    assert job["status"] == "Passed", c.get(path + "log").json()[-2000:]
    gds = c.get(path.replace("/api/", "/api/download/") + "final.gds")
    layout = db.Layout()
    layout.read_bytes(gds.content)
    assert layout.top_cell().name == "ember"
    assert all(not cell.is_empty() for cell in layout.each_cell())
    report = json.loads(c.get(path + "layout.json").json())
    assert report["stats"]["drc"] == 0 and report["stats"]["routeDRC"] == 0
    assert report["stats"]["hold"] >= 0 and report["stats"]["setup"] >= 0
    assert report["stages"]["final"]["width"] == pytest.approx(
        layout.top_cell().dbbox().width()
    )
    tested, path = launch(store, "Sandbox?layout=" + job["id"], data, 150)
    log = c.get(path + "log").json()
    assert tested["status"] == "Passed" and "PASS Ember sum=55 final=18" in log, log


@pytest.mark.skipif(
    os.getenv("RUN_GDS") != "1", reason="Set RUN_GDS=1 for full integration"
)
def test_combinational(store):
    data = dict(
        demo,
        files={
            "adder.v": "module adder(input a,b, output sum,carry); assign sum=a^b; assign carry=a&b; endmodule"
        },
        tests=[],
        top="adder",
        physical={"clocked": False, "width": 42, "height": 38},
    )
    job, path = launch(store, "Physical", data, 650)
    assert job["status"] == "Passed", c.get(path + "log").json()[-2000:]
    report = json.loads(c.get(path + "layout.json").json())
    assert report["stats"]["setup"] is None
    assert report["stages"]["final"]["width"] == 50
    assert report["stages"]["final"]["height"] == 46


def test_private_profile(tmp_path, monkeypatch):
    import copy

    src = pdks.folder("nangate45")
    if not src.is_dir():
        pytest.skip("Install Nangate45 to test local profile import")
    profile = copy.deepcopy(pdks.CATALOG["nangate45"])
    for name, row in profile["files"].items():
        row[0] = name
    monkeypatch.setattr(pdks, "ROOT", tmp_path)
    monkeypatch.setattr(pdks, "CATALOG", pdks.CATALOG.copy())
    extra = tmp_path / "models.spice"
    extra.write_bytes(b"* auxiliary file")
    profile["files"]["models.spice"] = [extra.name, pdks.digest(extra.read_bytes())]
    import shutil

    for name in pdks.REQUIRED:
        shutil.copyfile(src / name, tmp_path / name)
    status = pdks.register("local45", profile, tmp_path)
    assert status["valid"] and status["layers"] and status["macros"] > 0
    assert "models.spice" not in pdks.payload("local45")
    with pytest.raises(ValueError):
        pdks.register("local45", profile, tmp_path)
    with pytest.raises(ValueError):
        pdks.validate_manifest("../invalid", profile)
    with pytest.raises(ValueError):
        pdks.validate_manifest("bad", dict(profile, revision=".."))
    assert c.post("/api/technology/local45/install").status_code == 409
    assert not c.post("/api/technology/local45/disable").json()["active"]
    assert c.post("/api/technology/local45/enable").json()["active"]


def test_gate_source_validation(tmp_path):
    # Reject new RTL or a changed PDK before invoking the worker.
    d = tmp_path
    (d / "config.json").write_text(
        json.dumps({"top": "counter", "pdk": "sky130hd", "rtl": ["counter.v"]})
    )
    (d / "source.json").write_text(json.dumps(demo))
    with pytest.raises(ValueError, match="RTL changed"):
        isolated.gate_sources(api.Project(**dict(demo, top="other")), {}, d, d, None)
    with pytest.raises(ValueError, match="library revision"):
        isolated.gate_sources(api.Project(**demo), {}, d, d, None)
