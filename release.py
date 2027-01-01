"""Package only the static UI and generate an HTTPS gateway for this exact build."""

import argparse
import base64
import hashlib
from ipaddress import IPv4Address
from pathlib import Path
import re
import shutil
from urllib.parse import urlsplit

from deployment import production, safe_path

BASE = Path(__file__).resolve().parent


def package(release, certificate, key, bind="127.0.0.1", http_port=80):
    if not production:
        raise ValueError(
            "Source the production environment before generating a release"
        )
    url = urlsplit(production.origin)
    port = url.port or 443
    if not 1 <= http_port <= 65535 or http_port == port:
        raise ValueError("Choose different HTTP and HTTPS ports")
    bind = IPv4Address(bind)
    # The static root is an allowlist. No application code, credentials, Next
    # server files, source maps or project directories are exposed by nginx.
    release = Path(safe_path(str(release)))
    site = release / "web"
    page = (BASE / ".next/server/app/index.html").read_text()
    scripts = re.findall(r"<script[^>]*>(.*?)</script>", page, flags=re.DOTALL)
    hashes = [
        "'sha256-"
        + base64.b64encode(hashlib.sha256(s.encode()).digest()).decode()
        + "'"
        for s in scripts
        if s
    ]
    if not hashes:
        raise ValueError(
            "Missing Next.js bootstrap scripts. Rebuild and check the static page."
        )
    values = dict(
        ORIGIN=production.origin,
        AUTHORITY=production.authority,
        HOST=url.hostname,
        BIND=bind,
        SOCKET=production.socket,
        HTTP_AUTHORITY=url.hostname + (f":{http_port}" if http_port != 80 else ""),
        TLS_PORT=port,
        HTTP_PORT=http_port,
        CERT=safe_path(str(certificate)),
        KEY=safe_path(str(key)),
        SITE=site,
        HASHES=" ".join(hashes),
    )
    template = (BASE / "deploy/nginx.conf.in").read_text()
    config = re.sub(r"@([A-Z_]+)@", lambda m: str(values[m[1]]), template)
    release.mkdir(mode=0o750)
    site.mkdir()
    (site / "index.html").write_text(page)
    for src, dest in ((".next/static", "_next/static"), ("public/vs", "vs")):
        source = BASE / src
        if source.is_symlink() or any(p.is_symlink() for p in source.rglob("*")):
            raise ValueError("Unexpected symlink in browser assets")
        shutil.copytree(source, site / dest, ignore=shutil.ignore_patterns("*.map"))
    shutil.copyfile(BASE / "public/elk-worker.min.js", site / "elk-worker.min.js")
    (release / "nginx.conf").write_text(config)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("release", type=Path, help="New absolute release directory")
    parser.add_argument("--certificate", required=True)
    parser.add_argument("--key", required=True)
    parser.add_argument("--bind", default="127.0.0.1")
    parser.add_argument("--http-port", type=int, default=80)
    package(**vars(parser.parse_args()))
