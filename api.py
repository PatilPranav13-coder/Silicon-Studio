import json, re, shutil, subprocess as sp, tempfile
from pathlib import Path
from contextlib import asynccontextmanager
from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, model_validator
from typing import Literal
from demo import demo, examples
from local_access import local_only, RequestSizeLimit
import technology, isolated, pdks, native_worker
from native_worker import env, versions
from fastapi.responses import FileResponse
from deployment import production
from accounts import STORE, exclusive_store
from workspace import Workspace, save, load, folder, directories, history
from auth_routes import router as auth_router

root = STORE


@asynccontextmanager
async def lifespan(app):
    if production:
        production.check_paths(root)
    with exclusive_store(root):
        native_worker.preflight()
        workspace = Workspace(root, work)
        app.state.workspace = workspace
        try:
            yield
        finally:
            workspace.close()


app = FastAPI(
    lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url="/api/openapi.json"
)
app.add_middleware(RequestSizeLimit)
app.middleware("http")(local_only)
app.include_router(auth_router)


@app.exception_handler(RequestValidationError)
async def invalid_data(request, exc):
    # Never echo a password, HDL body or parser input back to a client.
    return JSONResponse({"detail": exc.errors()[0]["msg"]}, status_code=422)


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
    tests: list[str] = Field(max_length=50)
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


def owner(request):
    return request.app.state.workspace, request.state.user.id


@app.get("/api/account/quota")
def quota(request: Request):
    store, uid = owner(request)
    return store.quota(uid)


@app.get("/api")
def index(request: Request):
    store, uid = owner(request)
    with store.lock:
        projects = {
            path.name: load(path / "project.json")["name"]
            for path in store.projects(uid)
        }
    return dict(
        projects=projects,
        admin=request.state.user.admin and not production,
        managedKits=bool(production),
        quota=store.quota(uid),
        demo=demo,
        examples=examples(),
        tools=versions,
        execution=native_worker.mode,
        trustedLocal=native_worker.mode == "trusted",
        technology=technology.validate(env, container=bool(native_worker.image)),
        kits=[pdks.inspect(key) for key in pdks.CATALOG],
        sandbox=isolated.image_id(isolated.TEST),
        router=isolated.image_id(isolated.PHYSICAL),
        signoff=isolated.image_id(isolated.SIGNOFF),
        tapeout=isolated.image_id(isolated.TAPEOUT),
    )


@app.put("/api/{key}")
def write(request: Request, key: str, p: Project):
    store, uid = owner(request)
    return store.put(uid, key, p)


@app.delete("/api/{key}")
@app.delete("/api/{key}/{job}")
def remove(request: Request, key: str, job: str | None = None):
    store, uid = owner(request)
    store.remove(uid, key, job)
    return {"deleted": True}


@app.get("/api/{key}")
def read(request: Request, key: str):
    store, uid = owner(request)
    with store.lock:
        d = store.project(uid, key)
        return dict(
            project=load(d / "project.json"),
            runs=[
                history(job)
                for job in sorted(
                    directories(d, "run.json"),
                    key=lambda j: (j / "run.json").stat().st_mtime,
                    reverse=True,
                )
            ],
        )


def commands(action, p):
    rtl = [f for f in p.files if f not in p.tests]
    if not rtl:
        raise ValueError("No design sources")
    if action == "Analyze":
        return technology.mapping(p, rtl, env, container=bool(native_worker.image))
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
    with tempfile.TemporaryDirectory(dir=d) as tmp, (d / "log").open("wb") as log:
        try:
            for f, s in p.files.items():
                (Path(tmp) / f).write_text(s)
            action = r["action"]
            if action == "Analyze":
                technology.prepare(
                    Path(tmp), p, env, container=bool(native_worker.image)
                )
            outputs = {
                "Analyze": ["mapped.v", "timing.tcl"],
                "Run": ["trace.vcd"],
                "Synthesize": ["netlist.v", "cells.json", "rtl.json"],
            }.get(action, [])
            if native_worker.image:
                r["image"] = native_worker.image
            r["execution"] = native_worker.mode
            native_worker.execute(Path(tmp), commands(action, p), outputs, log)
            if action == "Analyze":
                log.flush()
                save(
                    d / "metrics.json",
                    technology.metrics((d / "log").read_text(errors="replace"), p),
                )
            for f in outputs:
                src = Path(tmp) / f
                if src.is_symlink() or (src.exists() and not src.is_file()):
                    raise ValueError("Invalid " + f)
                if action == "Run" and (not src.exists() or not src.stat().st_size):
                    log.write(isolated.NO_TRACE)
                    continue
                if not src.is_file():
                    raise ValueError("Missing " + f)
                shutil.copyfile(src, d / f)
            r["status"] = "Passed"
        except Exception as e:
            log.write(str(e).encode())
            r["status"] = "Failed"


def work(d, source, r):
    try:
        p = Project.model_validate(source)
        if r["action"] not in ("Physical", "Sandbox"):
            native(d, p, r)
            return
        with tempfile.TemporaryDirectory(dir=d) as tmp, (d / "log").open("wb") as log:

            def stage(label):
                r["stage"] = label
                save(d.parent / "run.json", r)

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
                        p, src, folder(d.parent.parent, r["layout"]), Path(tmp), log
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


@app.post("/api/technology/{kit}/{operation}")
def manage(
    request: Request,
    kit: str,
    operation: Literal["validate", "enable", "disable", "install"],
):
    if operation != "validate" and production:
        raise HTTPException(403, "Production process kits are provisioned offline")
    if operation != "validate" and not request.state.user.admin:
        raise HTTPException(403, "Only an administrator can change shared process kits")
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
def download(request: Request, key: str, job: str, file: str):
    store, uid = owner(request)
    d = folder(store.project(uid, key), job)
    if (
        file not in isolated.ARTIFACTS + ["trace.vcd", "source.json", "log", "run.json"]
        or (d / file).is_symlink()
        or not (d / file).is_file()
    ):
        raise HTTPException(404)
    if (
        file not in ("log", "source.json", "run.json")
        and json.loads((d / "run.json").read_text())["status"] != "Passed"
    ):
        raise HTTPException(409)
    return FileResponse(d / file, filename=file, media_type="application/octet-stream")


@app.post("/api/{key}/{action}")
def launch(request: Request, key: str, action: str, p: Project, layout: str = ""):
    return submit(request, key, action, p, layout)


@app.post("/api/jobs/{key}/{job}/retry")
def retry(request: Request, key: str, job: str):
    store, uid = owner(request)
    with store.lock:
        directory = folder(store.project(uid, key), job)
        original = history(directory)
        if original["action"] == "Unknown":
            raise HTTPException(409, "This run has damaged metadata")
        if original["status"] not in ("Interrupted", "Failed"):
            raise HTTPException(409, "Only interrupted or failed jobs can be retried")
        try:
            project = Project.model_validate(load(directory / "source.json"))
        except (ValueError, OSError):
            raise HTTPException(409, "This run has no usable source snapshot") from None
        return submit(
            request, key, original["action"], project, original.get("layout", ""), job
        )


def submit(request, key, action, p, layout="", retry_of=None):
    if action not in ["Run", "Verify", "Synthesize", "Analyze", "Sandbox", "Physical"]:
        raise HTTPException(400)
    if native_worker.mode == "trusted" and action not in ("Sandbox", "Physical"):
        raise HTTPException(
            503, "Disable TRUSTED_LOCAL and restart the API before running HDL"
        )
    store, uid = owner(request)
    r = dict(action=action, tools=versions)
    if retry_of:
        r["retryOf"] = retry_of
    if layout:
        r["layout"] = layout
    if action == "Physical" and p.physical.signoff:
        r["signoff"] = True
        if p.physical.tapeout:
            r["tapeout"] = True
    if action == "Physical" or layout:
        r["pdk"] = p.physical.pdk
    return store.submit(uid, key, p, r, update=not retry_of)


@app.get("/api/{key}/{job}/{file}")
def artifact(request: Request, key: str, job: str, file: str):
    store, uid = owner(request)
    d = folder(store.project(uid, key), job)
    if (d / file).is_symlink():
        raise HTTPException(404)
    if file == "tail":
        # Publishing moves the log from staging. Select and read it under the same lock.
        with store.lock:
            log = d / ".work" / "log"
            if not log.is_file():
                log = d / "log"
            if log.is_symlink() or not log.is_file():
                return ""
            with log.open("rb") as f:
                f.seek(0, 2)
                f.seek(max(0, f.tell() - 4096))
                return f.read(4096).decode(errors="replace")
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
    if (
        file not in ("run.json", "source.json", "log")
        and history(d)["status"] != "Passed"
    ):
        raise HTTPException(409, "Run did not complete successfully")
    return (d / file).read_text(errors="replace") if (d / file).is_file() else ""
