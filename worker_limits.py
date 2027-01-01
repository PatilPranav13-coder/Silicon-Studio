"""Enforce Linux cgroup v2 limits over the complete process tree of each Docker job."""

from dataclasses import dataclass
from functools import lru_cache
import json
import logging
import os
import subprocess

from deployment import production


def bounded(key, default, minimum, maximum):
    value = int(os.getenv("STUDIO_" + key, default))
    if not minimum <= value <= maximum:
        raise ValueError(f"STUDIO_{key} must be between {minimum} and {maximum}")
    return value


@dataclass(frozen=True)
class Limits:
    cpus: int
    memory_mb: int
    pids: int

    def flags(self):
        memory = str(self.memory_mb) + "m"
        return [
            "--cpus",
            str(self.cpus),
            "--memory",
            memory,
            "--memory-swap",
            memory,
            "--pids-limit",
            str(self.pids),
            "--cgroupns=private",
        ]

    def verify(self):
        # Docker may accept a flag and silently drop it. Verify the actual kernel
        # limits before unpacking any project data or executing a single tool.
        return f"""(
            cd /sys/fs/cgroup &&
            read quota period < cpu.max &&
            read memory < memory.max &&
            read swap < memory.swap.max &&
            read tasks < pids.max &&
            [ "$quota" -eq "$((period * {self.cpus}))" ] &&
            [ "$memory" = "{self.memory_mb * 1024**2}" ] &&
            [ "$swap" = 0 ] && [ "$tasks" = "{self.pids}" ]
        ) || {{ echo 'Required worker resource limits are missing' >&2; exit 125; }}
"""


def profile(physical=False, compiled=False):
    if physical:
        memory = bounded("PHYSICAL_MEMORY_MB", 4096, 1024, 16384)
    elif compiled:
        memory = bounded("WORKER_MEMORY_MB", 1536, 256, 8192)
    else:
        memory = bounded("SANDBOX_MEMORY_MB", 512, 128, 2048)
    return Limits(
        bounded("WORKER_CPUS", 1, 1, 4), memory, 128 if physical or compiled else 32
    )


@lru_cache(maxsize=1)
def enabled():
    try:
        info = json.loads(
            subprocess.check_output(
                ["docker", "info", "--format", "{{json .}}"],
                stderr=subprocess.DEVNULL,
                timeout=8,
            )
        )
    except (OSError, subprocess.SubprocessError, ValueError):
        info = {}
    if (
        info.get("CgroupVersion") == "2"
        and info.get("CgroupDriver") in ("systemd", "cgroupfs")
        and all(
            info.get(k) is True
            for k in (
                "MemoryLimit",
                "SwapLimit",
                "PidsLimit",
                "CpuCfsQuota",
                "CpuCfsPeriod",
            )
        )
    ):
        return True
    if production:
        raise RuntimeError(
            "Production requires Docker with delegated cgroup v2 CPU, memory, swap and PID limits"
        )
    logging.getLogger(__name__).warning(
        "Local Docker lacks cgroup v2 limits. Only per-process protections are active."
    )
    return False
