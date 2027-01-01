import json, os, re, shutil, subprocess as sp, tempfile, uuid, signal
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field, model_validator
from typing import Literal
from demo import demo
import technology, isolated, pdks, time
from fastapi.responses import FileResponse
from threading import BoundedSemaphore

slots = BoundedSemaphore(4)

app = FastAPI()
pool = ThreadPoolExecutor(2)
base = Path(__file__).parent.resolve()
root = Path(os.getenv("STORE", base / "projects")).resolve()
root.mkdir(exist_ok=True)
eda = base / "eda/usr"
env = dict(PATH=f"{eda}/bin:/usr/bin:/bin", HOME=".", TMPDIR=".")
if (eda / "share/verilator").exists():
    env["VERILATOR_ROOT"] = str(eda / "share/verilator")
if os.getenv("TRUSTED_LOCAL") == "1":
    env["TRUSTED_LOCAL"] = "1"
versions = {}
for tool, arg in [("verilator", "--version"), ("yosys", "-V")]:
    try:
        versions[tool] = sp.check_output([tool, arg], env=env, text=True).strip()
    except (OSError, sp.SubprocessError):
        versions[tool] = None


class Gate(BaseModel):
    id: str = Field(pattern=r"^(in|w|out)[0-9]{1,3}$")
    kind: Literal["Input", "Output", "AND", "OR", "XOR", "NOT"]
    x: float = Field(ge=0, le=1450)
    y: float = Field(ge=0, le=15000)
    pins: list[str] = Field(max_length=2)

    @model_validator(mode="after")
    def check(self):
        expected = (
            0 if self.kind == "Input" else 1 if self.kind in ("NOT", "Output") else 2
        )
        if len(self.pins) != expected or any(len(pin) > 8 for pin in self.pins):
            raise ValueError("Invalid pins")
        return self


class Physical(BaseModel):
    pdk: str = Field(default="nangate45", pattern=r"^[a-z0-9_]{1,32}$")
    clocked: bool = True
    signoff: bool = False
    tapeout: bool = False
    activity: float = Field(default=0.1, ge=0.01, le=2, allow_inf_nan=False)
    dropLimit: float = Field(default=5, ge=0.01, le=15, allow_inf_nan=False)
    padPF: float = Field(default=0.28, ge=0.05, le=2, allow_inf_nan=False)
    utilization: int = Field(default=35, ge=10, le=70)
    density: int = Field(default=60, ge=25, le=90)
    margin: int = Field(default=4, ge=2, le=50)
    aspect: float = Field(default=1, ge=0.5, le=2)
    width: int = Field(default=0, ge=0, le=500)
    height: int = Field(default=0, ge=0, le=500)

    @model_validator(mode="after")
    def validate_settings(self):
        if self.tapeout and not self.signoff:
            raise ValueError("Active I/O requires signoff")
        if self.signoff and (self.pdk != "sky130hd" or not self.clocked):
            raise ValueError("Signoff requires SKY130HD and a single clock")
        if self.pdk not in pdks.CATALOG:
            raise ValueError("Unknown technology")
        if bool(self.width) != bool(self.height):
            raise ValueError("Enter both core dimensions")
        if (
            self.width
            and min(self.width, self.height) < pdks.CATALOG[self.pdk]["minimum"]
        ):
            raise ValueError("Core too small for the selected power grid")
        if not self.width and self.density < self.utilization + 5:
            raise ValueError("Choose a density at least 5 points above utilization")
        return self


class Project(BaseModel):
    physical: Physical = Field(default_factory=Physical)
    sandbox: str = Field(default="", max_length=64000)
    schematic: list[Gate] = Field(default_factory=list, max_length=128)
    name: str = Field(min_length=1, max_length=64)
    top: str = Field(pattern=r"^[A-Za-z_]\w{0,63}$")
    bench: str = Field(pattern=r"^[A-Za-z_]\w{0,63}$")
    files: dict[str, str] = Field(min_length=1, max_length=50)
    tests: list[str]
    version: int = 1
    clock: str = Field(default="clk", pattern=r"^[A-Za-z_][A-Za-z_0-9]{0,63}$")
    period: float = Field(default=10, ge=0.01, le=100000, allow_inf_nan=False)

    @model_validator(mode="after")
    def valid(self):
        if (
            self.version != 1
            or len({n.id for n in self.schematic}) != len(self.schematic)
            or any(
                pin and pin not in {n.id for n in self.schematic if n.kind != "Output"}
                for node in self.schematic
                for pin in node.pins
            )
            or not set(self.tests) <= self.files.keys()
            or any(
                not re.fullmatch(r"[A-Za-z_]\w{0,63}\.s?v", f, re.ASCII)
                for f in self.files
            )
            or sum(map(len, self.files.values())) > 256000
        ):
            raise ValueError("Invalid files or project size")
        return self


def save(path, data):
    tmp = path.with_name(uuid.uuid4().hex + ".tmp")
    tmp.write_text(json.dumps(data))
    tmp.replace(path)


def folder(parent, key):
    if not re.fullmatch("[a-f0-9]{32}", key) or not (parent / key).is_dir():
        raise HTTPException(404)
    return parent / key


@app.get("/api")
def index():
    return dict(
        projects={
            p.parent.name: json.loads(p.read_text())["name"]
            for p in root.glob("*/project.json")
        },
        demo=demo,
        tools=versions,
        technology=technology.validate(env),
        kits=[pdks.inspect(key) for key in pdks.CATALOG],
        sandbox=isolated.image_id(isolated.TEST),
        router=isolated.image_id(isolated.PHYSICAL),
        signoff=isolated.image_id(isolated.SIGNOFF),
        tapeout=isolated.image_id(isolated.TAPEOUT),
    )


@app.put("/api/{key}")
def write(key: str, p: Project):
    if key == "new":
        key = uuid.uuid4().hex
        (root / key).mkdir()
    save(folder(root, key) / "project.json", p.model_dump())
    return key


def history(path):
    item = json.loads(path.read_text())
    if item["action"] == "Physical" and "pdk" not in item:
        item["pdk"] = json.loads((path.parent / "source.json").read_text())["physical"][
            "pdk"
        ]
    return item


@app.get("/api/{key}")
def read(key: str):
    d = folder(root, key)
    return dict(
        project=json.loads((d / "project.json").read_text()),
        runs=[
            history(f)
            for f in sorted(
                d.glob("*/run.json"),
                key=lambda f: f.stat().st_mtime,
                reverse=True,
            )
        ],
    )


def commands(action, p):
    rtl = [f for f in p.files if f not in p.tests]
    if not rtl:
        raise ValueError("No design sources")
    if action == "Analyze":
        return technology.mapping(p, rtl)
    if action == "Synthesize":
        return [
            [
                "yosys",
                "-p",
                f"read_verilog -sv {' '.join(rtl)}; hierarchy -check -top {p.top}; proc; opt; write_json rtl.json; synth -top {p.top} -noabc; stat; write_verilog netlist.v; write_json cells.json",
            ]
        ]
    if action == "Verify":
        lint = [
            "verilator",
            "--lint-only",
            "--timing",
            "-Wno-TIMESCALEMOD",
            "--top-module",
        ]
        checks = [[*lint, p.top, *rtl]]
        if p.tests:
            checks.append([*lint, p.bench, *rtl, *p.tests])
        return checks
    if not p.tests:
        raise ValueError("Add a testbench before simulation")
    return [
        [
            "verilator",
            "--binary",
            "--assert",
            "--timing",
            "--trace",
            "-Wno-TIMESCALEMOD",
            "--top-module",
            p.bench,
            *rtl,
            *p.tests,
        ],
        ["./obj_dir/V" + p.bench],
    ]


def native(d, p, r):
    with tempfile.TemporaryDirectory() as tmp, (d / "log").open("wb") as log:
        try:
            for f, s in p.files.items():
                (Path(tmp) / f).write_text(s)
            if r["action"] == "Analyze":
                technology.prepare(Path(tmp), p, env)
            for cmd in commands(r["action"], p):
                if cmd[0] in versions and not versions[cmd[0]]:
                    raise ValueError(cmd[0] + " unavailable")
                proc = sp.Popen(
                    [
                        "prlimit",
                        "--as=2147483648",
                        "--cpu=45",
                        "--fsize=16777216",
                        "--nproc=512",
                        "--",
                        base / "guard",
                        eda,
                        *cmd,
                    ],
                    cwd=tmp,
                    env=env,
                    stdout=log,
                    stderr=sp.STDOUT,
                    start_new_session=True,
                )
                try:
                    code = proc.wait(90)
                finally:
                    try:
                        os.killpg(proc.pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass
                if code:
                    raise ValueError(f"{cmd[0]} exited {code}")
            if r["action"] == "Analyze":
                log.flush()
                save(
                    d / "metrics.json",
                    technology.metrics((d / "log").read_text(errors="replace"), p),
                )
            for f in {
                "Analyze": ["mapped.v", "timing.tcl"],
                "Run": ["trace.vcd"],
                "Synthesize": ["netlist.v", "cells.json", "rtl.json"],
            }.get(r["action"], []):
                src = Path(tmp) / f
                if src.is_symlink() or not src.is_file():
                    raise ValueError("Missing " + f)
                shutil.copyfile(src, d / f)
            r["status"] = "Passed"
        except Exception as e:
            log.write(str(e).encode())
            r["status"] = "Failed"
    save(d / "run.json", r)


def work(d, p, r):
    try:
        if r["action"] not in ("Physical", "Sandbox"):
            native(d, p, r)
            return
        with tempfile.TemporaryDirectory() as tmp, (d / "log").open("wb") as log:

            def stage(label):
                r["stage"] = label
                save(d / "run.json", r)

            stage("Starting isolated worker")
            physical = r["action"] == "Physical"
            image = isolated.image_id(
                (
                    isolated.TAPEOUT
                    if p.physical.tapeout
                    else isolated.SIGNOFF if p.physical.signoff else isolated.PHYSICAL
                )
                if physical
                else isolated.TEST
            )
            if not image:
                raise ValueError(
                    "Isolated worker unavailable. Install the Docker image from DEVELOPMENT.md."
                )
            r["image"] = image
            src = {f: s.encode() for f, s in p.files.items()}
            if physical:
                stats = isolated.physical(p, src, d, Path(tmp), log, image, stage)
                r["stats"] = stats
                r["review"] = bool(
                    stats.get("signoffPassed") is False
                    or stats["drc"]
                    or stats["routeDRC"]
                    or stats["antenna"] != 0
                    or (
                        p.physical.clocked
                        and (stats["setup"] is None or stats["hold"] is None)
                    )
                    or (stats["setup"] or 0) < 0
                    or (stats["hold"] or 0) < 0
                )
            else:
                if p.sandbox:
                    if not p.sandbox.strip():
                        raise ValueError("The scratch testbench is empty")
                    src = {k: v for k, v in src.items() if k not in p.tests}
                    if "sandbox.sv" in src:
                        raise ValueError("Rename the sandbox.sv design source")
                    src["sandbox.sv"] = p.sandbox.encode()
                    p = p.model_copy(
                        update=dict(tests=["sandbox.sv"], bench="studio_tb")
                    )
                if r.get("layout"):
                    stage("Generating gate models")
                    src = isolated.gate_sources(
                        p, src, folder(d.parent, r["layout"]), Path(tmp), log
                    )
                stage("Compiling and simulating")
                isolated.simulate(
                    p,
                    src,
                    d,
                    log,
                    image,
                    gpio_compile=bool(
                        r.get("layout")
                        and "gpio_models.v" in src
                        and "packaged.v" in src
                    ),
                )
        r["status"] = "Passed"
    except Exception as e:
        with (d / "log").open("ab") as output:
            output.write(("\n" + str(e) + "\n").encode())
        r["status"] = "Failed"
    finally:
        r["ended"] = time.time()
        save(d / "run.json", r)
        slots.release()


@app.post("/api/technology/{kit}/{operation}")
def manage(kit: str, operation: Literal["validate", "enable", "disable", "install"]):
    if kit not in pdks.CATALOG:
        raise HTTPException(404)
    try:
        if operation == "install":
            if kit not in pdks.BUILTIN:
                raise ValueError("Install private profiles locally")
            if pdks.inspect(kit)["valid"]:
                return pdks.inspect(kit)
            return pdks.install(kit)
        return (
            pdks.inspect(kit)
            if operation == "validate"
            else pdks.activate(kit, operation == "enable")
        )
    except (OSError, sp.SubprocessError):
        raise HTTPException(502, "Download failed. Check connectivity and retry.")
    except ValueError as e:
        raise HTTPException(409, str(e))


@app.get("/api/download/{key}/{job}/{file}")
def download(key: str, job: str, file: str):
    d = folder(folder(root, key), job)
    if (
        file not in isolated.ARTIFACTS + ["trace.vcd", "source.json", "log", "run.json"]
        or not (d / file).is_file()
    ):
        raise HTTPException(404)
    if (
        file in isolated.ARTIFACTS
        and json.loads((d / "run.json").read_text())["status"] != "Passed"
    ):
        raise HTTPException(409)
    return FileResponse(d / file, filename=file, media_type="application/octet-stream")


@app.post("/api/{key}/{action}")
def launch(key: str, action: str, p: Project, layout: str = ""):
    if action not in ["Run", "Verify", "Synthesize", "Analyze", "Sandbox", "Physical"]:
        raise HTTPException(400)
    folder(root, key)
    if not slots.acquire(blocking=False):
        raise HTTPException(429, "Job queue full")
    try:
        return submit(key, action, p, layout)
    except Exception:
        slots.release()
        raise


def submit(key, action, p, layout=""):
    if layout:
        source = folder(folder(root, key), layout)
        meta = json.loads((source / "run.json").read_text())
        if (
            action != "Sandbox"
            or meta["action"] != "Physical"
            or meta["status"] != "Passed"
        ):
            raise HTTPException(409, "Select a finished physical run")
    write(key, p)
    d = folder(root, key) / uuid.uuid4().hex
    d.mkdir()
    save(d / "source.json", p.model_dump())
    r = dict(
        id=d.name, action=action, status="Running", tools=versions, started=time.time()
    )
    if layout:
        r["layout"] = layout
    if action == "Physical" and p.physical.signoff:
        r["signoff"] = True
        if p.physical.tapeout:
            r["tapeout"] = True
    if action == "Physical" or layout:
        r["pdk"] = p.physical.pdk
    save(d / "run.json", r)
    pool.submit(work, d, p, r.copy())
    return r


@app.get("/api/{key}/{job}/{file}")
def artifact(key: str, job: str, file: str):
    d = folder(folder(root, key), job)
    if file == "tail":
        if not (d / "log").is_file():
            return ""
        with (d / "log").open("rb") as f:
            f.seek(max(0, (d / "log").stat().st_size - 4096))
            return f.read().decode(errors="replace")
    if file not in [
        "layout.json",
        "log",
        "trace.vcd",
        "metrics.json",
        "mapped.v",
        "timing.tcl",
        "netlist.v",
        "cells.json",
        "rtl.json",
        "source.json",
        "run.json",
    ]:
        raise HTTPException(404)
    return (d / file).read_text(errors="replace") if (d / file).exists() else ""
