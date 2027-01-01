"""Create a local, single-layer tool image from pinned tools on Debian x86-64."""

from pathlib import Path
import subprocess as sp, sys, re, shutil, tempfile, os

base = Path(__file__).resolve().parents[1]
with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)

    def copy(src, dest):
        dest = root / dest.lstrip("/")
        dest.parent.mkdir(parents=True, exist_ok=True)
        if Path(src).is_dir():
            shutil.copytree(
                src,
                dest,
                ignore=shutil.ignore_patterns(
                    "site-packages", "_tkinter*", "__pycache__", "test", "tests"
                ),
            )
        else:
            shutil.copyfile(src, dest)
            dest.chmod(0o755)

    for f in ("tar", "sh", "cat", "mkdir"):
        copy("/bin/" + f, "bin/" + f)
    for f in ("yosys", "openroad", "berkeley-abc"):
        copy(base / "eda/usr/bin" / f, "usr/bin/" + f)
    copy(base / "eda/usr/share/yosys", "usr/share/yosys")
    copy("/usr/share/tcltk/tcl8.6", "usr/share/tcltk/tcl8.6")
    copy(sys.executable, "usr/bin/python3")
    version = f"python{sys.version_info.major}.{sys.version_info.minor}"
    copy(Path(sys.base_prefix) / "lib" / version, "usr/lib/" + version)
    copy(base / "eda/py", "opt/py")
    elf = [
        *root.glob("bin/*"),
        *root.glob("usr/bin/*"),
        *root.glob("opt/py/klayout/*.so"),
        *root.glob("usr/lib/python*/lib-dynload/*.so"),
    ]
    deps = sp.run(["ldd", *elf], capture_output=True, text=True).stdout
    if "not found" in deps:
        raise RuntimeError([l for l in deps.splitlines() if "not found" in l])
    for f in set(re.findall(r"(/(?:lib64|lib|usr/lib)/[^ \n]+) \(0x", deps)):
        copy(f, f)
    (root / "tmp").mkdir()
    sp.run(["chmod", "-R", "a+rX", root], check=True)
    with sp.Popen(["tar", "-C", root, "-cf", "-", "."], stdout=sp.PIPE) as archive:
        sp.run(
            ["docker", "import", "-", "silicon-physical:1"],
            stdin=archive.stdout,
            check=True,
        )
        if archive.wait():
            raise RuntimeError("Image archive failed")
