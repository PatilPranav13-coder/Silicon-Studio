"""One explicit production boundary. Local development never trusts forwarded headers."""

from dataclasses import dataclass
import os
from pathlib import Path
import re
from urllib.parse import urlsplit


def safe_path(path):
    if (
        not re.fullmatch(r"/[A-Za-z0-9_./-]+", path)
        or str(Path(path).resolve()) != path
    ):
        raise ValueError(
            "Use an absolute canonical path without spaces or shell syntax"
        )
    return path


@dataclass(frozen=True)
class Deployment:
    origin: str
    socket: str

    @property
    def authority(self):
        return self.origin.removeprefix("https://")

    @classmethod
    def read(cls, env):
        mode = env.get("STUDIO_MODE", "local")
        if mode == "local" and not any(
            k in env for k in ("STUDIO_ORIGIN", "STUDIO_SOCKET")
        ):
            return None
        if mode != "production":
            raise ValueError("Set STUDIO_MODE=production for HTTPS deployments")
        origin = env.get("STUDIO_ORIGIN", "")
        url = urlsplit(origin)
        host = url.hostname or ""
        if (
            not host
            or len(host) > 253
            or not all(
                re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", part)
                for part in host.split(".")
            )
            or url.port in (0, 443)
            or origin != "https://" + host + (f":{url.port}" if url.port else "")
        ):
            raise ValueError(
                "STUDIO_ORIGIN must be a canonical HTTPS origin, e.g. https://studio.example.org"
            )
        sock = safe_path(env.get("STUDIO_SOCKET", ""))
        if len(sock) >= 108:
            raise ValueError("STUDIO_SOCKET is too long for a Linux Unix socket")
        if env.get("TRUSTED_LOCAL") == "1" or env.get("STUDIO_SIGNUP", "0") != "0":
            raise ValueError(
                "Production requires protected execution and closed registration"
            )
        safe_path(env.get("STORE", ""))
        return cls(origin, sock)

    def check_paths(self, root):
        if (
            not root.is_dir()
            or root.stat().st_mode & 0o077
            or root.stat().st_uid != os.geteuid()
        ):
            raise RuntimeError(
                "Production requires an existing private STORE owned by the service user (0700)"
            )
        parent = Path(self.socket).parent
        if (
            not parent.is_dir()
            or parent.stat().st_mode & 0o027
            or parent.stat().st_uid != os.geteuid()
        ):
            raise RuntimeError(
                "Use an API-owned socket directory (0750) shared with only the TLS proxy"
            )


production = Deployment.read(os.environ)
