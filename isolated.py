"""Docker job execution with no shared directories, socket or network."""

import io, json, os, re, shutil, subprocess as sp, tarfile, time, uuid, threading
from contextlib import contextmanager
from pathlib import Path
import pdks
import worker_limits

PHYSICAL = "silicon-physical:1"
TEST = "silicon-iverilog:12"
SIGNOFF = "silicon-sky-signoff:1"
SIGN_FILES = "core.gds chip.sdc chip.spef pins.tcl schematic.cdl extracted.spice signoff.json lvs.json lvs.out netgen.log magic.log slow.rpt typical.rpt fast.rpt pinout.csv timing.tcl magic_check.tcl".split()
BASIC = "final.gds final.def final.spef floorplan.def placement.def clock.def checks.lyrdb constraints.sdc mapped.v routed.v routing.drc antenna.rpt layout.json synth.log physical.log verification.log setup.tcl map.ys config.json route.tcl".split()
TAPEOUT = "silicon-sky-tapeout:1"
ACTIVE_FILES = "io-origin.json io-library.lyrdb probes.json packaged.v gpio_models.v bonds.csv bondmap.svg QFN48.kicad_mod bonds.spice voltages.csv currents.csv integrity.tcl extract_rc.tcl".split()
for _rc in ("min", "nom", "max"):
    ACTIVE_FILES.extend([f"core_{_rc}.spef", f"io_{_rc}.spef", f"extract_{_rc}.log"])
for _name, _pair in (("slow", "max"), ("typical", "nom"), ("fast", "min")):
    ACTIVE_FILES.append(f"power_{_name}.rpt")
    ACTIVE_FILES.extend(
        f"{_name}_{rc}.rpt" for rc in ("min", "nom", "max") if rc != _pair
    )
ARTIFACTS = BASIC + SIGN_FILES + ACTIVE_FILES


def image_id(name):
    try:
        return sp.check_output(
            ["docker", "image", "inspect", name, "--format", "{{.Id}}"],
            stderr=sp.DEVNULL,
            text=True,
            timeout=6,
        ).strip()
    except (OSError, sp.SubprocessError):
        return ""


def pack(items):
    data = io.BytesIO()
    with tarfile.open(fileobj=data, mode="w") as tar:
        for name, body in items.items():
            if not re.fullmatch(r"[A-Za-z_][A-Za-z_0-9.]*", name):
                raise ValueError("Invalid job filename")
            entry = tarfile.TarInfo(name)
            entry.size = len(body)
            tar.addfile(entry, io.BytesIO(body))
    return data.getvalue()


_scope = threading.local()


@contextmanager
def job_scope(job_id):
    _scope.job = job_id
    try:
        yield
    finally:
        del _scope.job


def stop_orphan(job_id):
    """Only touch worker containers carrying this interrupted run's private ID."""
    try:
        ids = sp.check_output(
            ["docker", "ps", "-aq", "--filter", "label=studio.job=" + job_id],
            text=True,
            stderr=sp.DEVNULL,
            timeout=8,
        ).split()
        if ids:
            sp.run(
                ["docker", "rm", "-f", *ids],
                timeout=15,
                capture_output=True,
                check=True,
            )
    except (OSError, sp.SubprocessError):
        import logging

        logging.getLogger(__name__).warning(
            "Could not check containers for interrupted run %s", job_id
        )


def job(
    image,
    items,
    script,
    args,
    log,
    output,
    timeout,
    physical=False,
    stage=None,
    gpio_compile=False,
    compiled=False,
):
    token = "silicon-" + uuid.uuid4().hex
    limits = (
        worker_limits.profile(physical, compiled) if worker_limits.enabled() else None
    )
    if limits:
        script = limits.verify() + script
    cmd = [
        "docker",
        "run",
        "-i",
        "--rm",
        "--pull=never",
        *(limits.flags() if limits else []),
        "--label",
        "studio.job=" + getattr(_scope, "job", token),
        "--name",
        token,
        "--network",
        "none",
        "--read-only",
        "--cap-drop",
        "ALL",
        "--security-opt",
        "no-new-privileges",
        "--user",
        "65534:65534",
        "--ipc",
        "none",
        "--log-driver",
        "none",
        "--tmpfs",
        (
            "/tmp:rw,exec,nosuid,nodev,mode=1777,size=256m"
            if compiled
            else "/tmp:rw,noexec,nosuid,nodev,mode=1777,size="
            + ("512m" if physical else "32m")
        ),
        "--ulimit",
        "core=0",
        "--ulimit",
        "nofile=512",
        "--ulimit",
        "nproc=128" if physical or compiled else "nproc=32",
        "--ulimit",
        (
            "fsize=67108864"
            if physical
            else "fsize=16777216" if gpio_compile or compiled else "fsize=8388608"
        ),
        "--ulimit",
        (
            "cpu=3000"
            if physical and timeout > 540
            else "cpu=300" if physical else "cpu=45" if compiled else "cpu=8"
        ),
        "-w",
        "/tmp",
        "-e",
        "MALLOC_ARENA_MAX=2",
        "-e",
        "HOME=/tmp",
        "-e",
        "PYTHONPATH=/opt/py",
        "-e",
        "PYTHONDONTWRITEBYTECODE=1",
        "-e",
        "TMPDIR=/tmp",
        image,
        "/bin/sh",
        "-ec",
        script,
        "runner",
        *args,
    ]
    data = pack(items)
    limit = (128 if physical else 49 if compiled else 9) * 1024**2
    bad = threading.Event()
    with output.open("wb") as target, sp.Popen(
        cmd, stdin=sp.PIPE, stdout=sp.PIPE, stderr=sp.PIPE
    ) as proc:

        def pipe(src, dest, cap, monitor):
            previous = b""
            while chunk := src.read1(65536):
                cap -= len(chunk)
                if cap < 0:
                    bad.set()
                    return
                dest.write(chunk)
                dest.flush()
                if monitor and stage:
                    lines = (previous + chunk).split(b"\n")
                    previous = lines.pop()[-128:]
                    for line in lines:
                        if line.startswith(b"STAGE "):
                            stage(line[6:70].decode(errors="replace"))

        def feed():
            try:
                proc.stdin.write(data)
            except BrokenPipeError:
                pass
            finally:
                proc.stdin.close()

        workers = [
            threading.Thread(target=feed),
            threading.Thread(target=pipe, args=(proc.stderr, log, 8 * 1024**2, True)),
            threading.Thread(target=pipe, args=(proc.stdout, target, limit, False)),
        ]
        for t in workers:
            t.start()
        until = time.monotonic() + timeout
        try:
            while proc.poll() is None:
                if bad.is_set():
                    raise ValueError("Sandbox output limit exceeded")
                if time.monotonic() >= until:
                    raise ValueError("Sandbox timeout")
                time.sleep(0.1)
        finally:
            if proc.poll() is None:
                try:
                    sp.run(
                        ["docker", "rm", "-f", token], capture_output=True, timeout=12
                    )
                finally:
                    proc.kill()
            for t in workers:
                t.join(5)
        if bad.is_set():
            raise ValueError("Sandbox output limit exceeded")
        if proc.returncode:
            raise ValueError(f"Isolated job exited {proc.returncode}. See Console.")


NO_TRACE = b"\nNo trace.vcd emitted. Use $dumpfile and $dumpvars for waveforms.\n"


def simulate(p, src, d, log, image, gpio_compile=False):
    if not p.tests:
        raise ValueError("Add a testbench to Sandbox first")
    program = """ulimit -v 524288
tar xf -
top=$1
shift
iverilog -g2012 -s "$top" -o chip "$@" >&2
# The GPIOv2 executable exceeds 8 MiB. Restore the sandbox output
# limit before running user test code (dash uses 512-byte blocks).
ulimit -f 16384
vvp -N chip >&2
if [ -f trace.vcd ] && [ ! -L trace.vcd ]; then cat trace.vcd; fi"""
    output = d / "trace.vcd"
    job(
        image,
        src,
        program,
        [p.bench, *src],
        log,
        output,
        60 if gpio_compile else 30,
        gpio_compile=gpio_compile,
    )
    # vvp returns 0 for an immediate assertion failure and for $error.
    log.flush()
    if re.search(rb"^(?:ERROR|FATAL): ", (d / "log").read_bytes(), re.M):
        raise ValueError("Testbench reported a simulation error")
    if not output.stat().st_size:
        log.write(NO_TRACE)


def unpack(archive, tmp, outputs, limit=64 * 1024**2):
    pending = set(outputs)
    with tarfile.open(archive, mode="r:") as tar:
        for f in tar:
            if not f.isreg() or f.name not in pending or f.size > limit or f.issparse():
                raise ValueError("Invalid artifact")
            pending.remove(f.name)
            with (tmp / f.name).open("wb") as dst:
                shutil.copyfileobj(tar.extractfile(f), dst)
    if pending:
        raise ValueError("Incomplete worker output")


def physical(p, src, d, tmp, log, image, stage):
    key = p.physical.pdk
    config = {
        **p.physical.model_dump(),
        "top": p.top,
        "period": p.period,
        "clock": p.clock,
        "rtl": [f for f in p.files if f not in p.tests],
        "kit": pdks.CATALOG[key],
    }
    if not config["rtl"]:
        raise ValueError("No source modules")
    outputs = (
        ARTIFACTS
        if p.physical.tapeout
        else BASIC + SIGN_FILES if p.physical.signoff else BASIC
    )
    items = pdks.payload(key)
    if set(src).intersection(ARTIFACTS):
        raise ValueError("Rename sources that conflict with physical flow outputs")
    items.update({name: src[name] for name in config["rtl"]})
    items["config.json"] = json.dumps(config).encode()
    for name in ("implement.py", "export.py", "inspect_layout.py", "route.tcl"):
        items[name] = (pdks.BASE / "flow" / name).read_bytes()
    if p.physical.signoff:
        for name in ("pads.py", "signoff.py", "timing.tcl", "magic_check.tcl"):
            items[name] = (pdks.BASE / "flow" / name).read_bytes()
    if p.physical.tapeout:
        for name in ("gpio.py", "qfn.py", "integrity.py", "io_origin.py"):
            items[name] = (pdks.BASE / "flow" / name).read_bytes()
        for name in ("extract_rc.tcl", "integrity.tcl"):
            items[name] = (pdks.BASE / "flow" / name).read_bytes()
    archive = tmp / "outputs.tar"
    job(
        image,
        items,
        "ulimit -s 2048; ulimit -v 6291456; tar xf -; python3 -u implement.py >&2; tar cf - "
        + " ".join(outputs),
        [],
        log,
        archive,
        1800 if p.physical.tapeout else 540,
        True,
        stage,
    )
    unpack(archive, tmp, outputs)
    summary = json.loads((tmp / "layout.json").read_text())
    if summary["top"] != p.top or summary["platform"] != key:
        raise ValueError("Run mismatch")
    if p.physical.signoff:
        summary["stats"]["signoffPassed"] = summary["checks"]["passed"]
    for name in outputs:
        shutil.move(tmp / name, d / name)
    return summary["stats"]


def gate_sources(p, src, layout, tmp, log):
    """Prepare zero-delay models from the exact Liberty used to implement this run."""
    config = json.loads((layout / "config.json").read_text())
    source = json.loads((layout / "source.json").read_text())
    rtl = {k: v for k, v in p.files.items() if k not in p.tests}
    if config["top"] != p.top or rtl != {k: source["files"][k] for k in config["rtl"]}:
        raise ValueError(
            "RTL changed since physical implementation. Rebuild the layout first."
        )
    key = config["pdk"]
    if key != p.physical.pdk or pdks.CATALOG[key] != config["kit"]:
        raise ValueError(
            "The selected process or library revision does not match this layout"
        )
    worker = image_id(PHYSICAL)
    if not worker:
        raise ValueError("Physical worker required for gate models")
    models = tmp / "models.v"
    job(
        worker,
        {"cells.lib": pdks.payload(key)["cells.lib"]},
        """ulimit -v 1048576
tar xf -
yosys -q -p 'read_liberty -ignore_miss_func -ignore_miss_dir -ignore_miss_data_latch cells.lib; write_verilog -noattr models.v' >&2
cat models.v""",
        [],
        log,
        models,
        150 if config.get("tapeout") else 90,
        physical=True,
    )
    result = {name: src[name] for name in p.tests}
    if {"routed.v", "models.v"} & result.keys():
        raise ValueError("Rename testbench files named routed.v or models.v")
    cells = models.read_bytes()
    # SKY130HD substrate taps have no logical ports or Liberty behavior.
    if key == "sky130hd" and b"module sky130_fd_sc_hd__tapvpwrvgnd_1(" not in cells:
        cells += b"\nmodule sky130_fd_sc_hd__tapvpwrvgnd_1(); endmodule\n"
    result["models.v"] = cells
    if config.get("tapeout"):
        if {"gpio_models.v", "packaged.v"} & result.keys():
            raise ValueError(
                "Rename testbench files conflicting with the packaged models"
            )
        for name in ("packaged.v", "gpio_models.v"):
            result[name] = (layout / name).read_bytes()
        log.write(
            b"SKY130 GPIOv2 functional I/O with ideal supplies, clamp behavior excluded\n"
        )
    else:
        result["routed.v"] = (layout / "routed.v").read_bytes()
    log.write(f"Gate simulation of {key} layout {layout.name} (zero delay)\n".encode())
    return result
