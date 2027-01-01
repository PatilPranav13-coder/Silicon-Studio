"""Select a protected runner once, before accepting HDL jobs."""

import os
from pathlib import Path
import shlex
import signal
import subprocess as sp
import tempfile

import isolated
from deployment import production
import worker_limits

BASE = Path(__file__).resolve().parent
EDA = BASE / "eda/usr"
GUARD = BASE / "guard"
IMAGE = "silicon-native:1"
VERSION_ARGS = {"verilator": "--version", "yosys": "-V"}
env = dict(PATH=f"{EDA}/bin:/usr/bin:/bin", HOME=".", TMPDIR=".")
if (EDA / "share/verilator").exists():
    env["VERILATOR_ROOT"] = str(EDA / "share/verilator")


def guard_works():
    try:
        with tempfile.TemporaryDirectory() as temp:
            return (
                sp.run(
                    [GUARD, EDA, "/bin/true"],
                    env=env,
                    cwd=temp,
                    capture_output=True,
                    timeout=5,
                ).returncode
                == 0
            )
    except (OSError, sp.SubprocessError):
        return False


def local_versions():
    result = {}
    for tool, arg in VERSION_ARGS.items():
        try:
            result[tool] = sp.check_output(
                [tool, arg], env=env, text=True, timeout=10
            ).strip()
        except (OSError, sp.SubprocessError):
            result[tool] = None
    return result


def select():
    # An unavailable guard must never cause an implicit unprotected run.
    if os.getenv("TRUSTED_LOCAL") == "1":
        return "trusted", "", local_versions()
    if not production and guard_works():
        versions = local_versions()
        if all(versions.values()):
            return "landlock", "", versions
    image = isolated.image_id(IMAGE)
    if image:
        # Avoid starting a container during API import. Record exact versions
        # in each job log together with its immutable image ID.
        return (
            "docker",
            image,
            {"verilator": "Verilator (Docker)", "yosys": "Yosys (Docker)"},
        )
    return "unavailable", "", dict.fromkeys(VERSION_ARGS)


mode, image, versions = select()
if mode == "trusted":
    import logging

    logging.getLogger("uvicorn.error").warning(
        "TRUSTED_LOCAL=1 is unsafe. Native HDL jobs are disabled until it is unset."
    )


def preflight():
    if not production:
        return
    if mode != "docker" or not image:
        raise RuntimeError("Production requires the silicon-native Docker image")
    worker_limits.enabled()
    worker_limits.profile(physical=True)
    worker_limits.profile()
    with tempfile.TemporaryDirectory() as tmp, tempfile.TemporaryFile() as log:
        # Exercise the same cgroup checks used by every job before queue recovery.
        isolated.job(
            image, {}, "tar xf -", [], log, Path(tmp) / "probe", 60, compiled=True
        )


def execute(tmp, commands, outputs, log):
    if mode == "trusted":
        raise ValueError("TRUSTED_LOCAL execution is disabled for account workspaces.")
    if mode == "unavailable":
        raise ValueError(
            "No protected HDL runner available. Run ./setup.sh and restart the API."
        )
    if mode == "docker":
        # Inputs and allowlisted results travel through pipes, never bind mounts.
        items = {p.name: p.read_bytes() for p in tmp.iterdir()}
        script = [
            "ulimit -v 2097152",
            "tar xf -",
            "verilator --version >&2",
            "yosys -V >&2",
        ]
        script.extend(shlex.join(cmd) + " >&2" for cmd in commands)
        if outputs:
            export = shlex.join(["tar", "cf", "-", *outputs])
            if outputs == ["trace.vcd"]:
                export = f"if [ -e trace.vcd ] || [ -L trace.vcd ]; then {export}; fi"
            script.append(export)
        archive = tmp / "outputs.tar"
        isolated.job(
            image, items, "\n".join(script), [], log, archive, 120, compiled=True
        )
        if outputs and archive.stat().st_size:
            isolated.unpack(archive, tmp, outputs, limit=16 * 1024**2)
        return

    for cmd in commands:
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
                GUARD,
                EDA,
                *cmd,
            ],
            cwd=tmp,
            env=env,
            stdin=sp.DEVNULL,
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
