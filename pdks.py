"""Administrator-maintained, versioned PDK registry. No browser-provided scripts."""

import argparse, hashlib, json, re, tempfile, shutil, subprocess
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor

BASE = Path(__file__).parent.resolve()
ROOT = BASE / "eda" / "kits"
CATALOG = json.loads((BASE / "flow" / "platforms.json").read_text())

BUILTIN = frozenset(CATALOG)
REQUIRED = set(CATALOG["nangate45"]["files"])


def validate_manifest(key, meta):
    if key in BUILTIN or not re.fullmatch(r"[a-z0-9_]{1,32}", key):
        raise ValueError("Use a unique profile identifier")
    template = CATALOG["nangate45"]
    if set(meta) != set(template) or any(
        type(meta[k]) is not type(template[k]) for k in meta
    ):
        raise ValueError("Profile must follow the digital platform schema")
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._-]{0,79}", meta["revision"]):
        raise ValueError("Invalid revision")
    files = meta["files"]
    if REQUIRED - files.keys():
        raise ValueError("Missing digital flow files")
    for name, (source, sha) in files.items():
        if (
            not re.fullmatch(r"[A-Za-z_][a-zA-Z_0-9.]{0,95}", name)
            or name == "active"
            or not re.fullmatch("[a-f0-9]{64}", sha)
        ):
            raise ValueError("Invalid profile filename or checksum")
        if name not in REQUIRED and not name.startswith(("models.", "devices.")):
            raise ValueError("Use models.* or devices.* for auxiliary technology files")
        if Path(source).is_absolute() or ".." in Path(source).parts:
            raise ValueError(
                "Manifest sources must be relative to the import directory"
            )
    if (
        not 1 <= meta["minimum"] <= 500
        or len(meta["ties"].split()) != 4
        or len(meta["buf"].split()) != 3
    ):
        raise ValueError("Invalid grid minimum, tie cells or buffer")
    return meta


def register(key, meta, local):
    if not local or key in CATALOG:
        raise ValueError("Choose a new key and specify --from-directory")
    CATALOG[key] = validate_manifest(key, meta)
    try:
        status = install(key, local)
        config = ROOT / (key + ".json")
        temp = config.with_suffix(".tmp")
        temp.write_text(json.dumps(meta, indent=2))
        temp.replace(config)
        return status
    except Exception:
        del CATALOG[key]
        raise


for profile in ROOT.glob("*.json"):
    CATALOG[profile.stem] = validate_manifest(
        profile.stem, json.loads(profile.read_text())
    )


def technology(key):
    # Report real dimensions and names from the validated physical libraries.
    lef = (folder(key) / "tech.lef").read_text(errors="replace")
    cells = (folder(key) / "cells.lef").read_text(errors="replace")
    layers = []
    for name, body in re.findall(r"^LAYER (\S+)(.*?)^END \1\s*$", lef, re.M | re.S):
        props = dict(
            re.findall(r"^\s*(TYPE|DIRECTION|WIDTH|PITCH)\s+([^;\n]+)", body, re.M)
        )
        layers.append(dict(name=name, **{k: v.strip() for k, v in props.items()}))
    macros = set(re.findall(r"^MACRO\s+(\S+)", cells, re.M))
    config = CATALOG[key]
    required = {
        config["buffer"],
        config["buf"].split()[0],
        *config["ties"].split()[::2],
        *config["fillers"].split(),
    }
    routing = {l["name"] for l in layers if l.get("TYPE") == "ROUTING"}
    missing = sorted(
        required - macros
        | (
            {
                config[k]
                for k in (
                    "horizontal",
                    "vertical",
                    "MIN_ROUTING_LAYER",
                    "MAX_ROUTING_LAYER",
                    "MIN_CLK_ROUTING_LAYER",
                )
            }
            - routing
        )
    )
    if config["site"] not in re.findall(r"^SITE\s+(\S+)", lef + "\n" + cells, re.M):
        missing.append(config["site"])
    return dict(layers=layers, macros=len(macros), incompatible=missing)


def folder(key):
    return ROOT / key / CATALOG[key]["revision"]


def digest(data):
    return hashlib.sha256(data).hexdigest()


def inspect(key):
    profile = CATALOG[key]
    files = []
    for alias, (source, expected) in profile["files"].items():
        path = folder(key) / alias
        state = "Missing"
        if path.is_file() and not path.is_symlink():
            state = "Valid" if digest(path.read_bytes()) == expected else "Mismatch"
        files.append(dict(name=alias, source=source, sha256=expected, state=state))
    active = (folder(key) / "active").exists()
    valid = all(f["state"] == "Valid" for f in files)
    details = technology(key) if valid and REQUIRED <= profile["files"].keys() else {}
    return {
        **profile,
        **details,
        "key": key,
        "files": files,
        "active": active,
        "valid": valid and not details.get("incompatible"),
        "builtin": key in BUILTIN,
    }


def activate(key, enable):
    if enable:
        if not inspect(key)["valid"]:
            raise ValueError("Reinstall the missing or mismatched kit first")
        (folder(key) / "active").touch()
    else:
        (folder(key) / "active").unlink(missing_ok=True)
    return inspect(key)


def payload(key):
    if not (folder(key) / "active").is_file():
        raise ValueError("Register this PDK first")
    result = {}
    for alias, (_, sha) in CATALOG[key]["files"].items():
        path = folder(key) / alias
        if (
            path.is_symlink()
            or not path.is_file()
            or digest(data := path.read_bytes()) != sha
        ):
            raise ValueError("Invalid PDK file: " + alias)
        if alias in REQUIRED:
            result[alias] = data
    return result


def install(key, local=None):
    if not local and key not in BUILTIN:
        raise ValueError("Local directory required for private profiles")
    profile = CATALOG[key]
    folder(key).mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=folder(key)) as tmp:

        def fetch(item):
            alias, (path, sha) = item
            dest = Path(tmp) / alias
            if local:
                shutil.copyfile(Path(local) / path, dest)
            else:
                subprocess.run(
                    [
                        "curl",
                        "-fsSL",
                        "--max-time",
                        "120",
                        "--retry",
                        "2",
                        f"https://raw.githubusercontent.com/The-OpenROAD-Project/OpenROAD-flow-scripts/{profile['revision']}/{path}",
                        "-o",
                        str(dest),
                    ],
                    check=True,
                )
            if digest(dest.read_bytes()) != sha:
                raise ValueError("Incorrect revision: " + path)

        with ThreadPoolExecutor(5) as pool:
            list(pool.map(fetch, profile["files"].items()))
        for f in Path(tmp).iterdir():
            f.replace(folder(key) / f.name)
    return activate(key, True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "action", choices=["install", "register", "validate", "enable", "disable"]
    )
    parser.add_argument("key")
    parser.add_argument("--manifest")
    parser.add_argument("--from-directory")
    args = parser.parse_args()
    if args.action == "register":
        if not args.manifest:
            parser.error("Specify --manifest <profile.json>")
        status = register(
            args.key, json.loads(Path(args.manifest).read_text()), args.from_directory
        )
    elif args.key not in CATALOG:
        parser.error("Unknown technology")
    elif args.action == "install":
        status = install(args.key, args.from_directory)
    elif args.action == "validate":
        status = inspect(args.key)
    else:
        status = activate(args.key, args.action == "enable")
    print(json.dumps(status, indent=2))
    if not status["valid"]:
        raise SystemExit(1)
