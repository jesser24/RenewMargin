"""Produce a portable, deterministic Python archive in the current directory."""

from pathlib import Path
import sys
from tempfile import NamedTemporaryFile
from zipfile import ZipFile, ZipInfo


ROOT = Path(__file__).resolve().parents[1]
MODULES = ("__init__.py", "__main__.py", "config.py", "model.py")
LAUNCHER = b'import runpy\nrunpy.run_module("renewmargin", run_name="__main__")\n'


def entry(name: str) -> ZipInfo:
    """Keep the same ZIP header even if the build host uses DOS attributes."""
    info = ZipInfo(name)
    info.create_system = 3  # Unix file mode, independent of the host OS.
    info.external_attr = 0o600 << 16
    return info


def build() -> Path:
    destination = Path("dist") / "renewmargin.pyz"
    destination.parent.mkdir(exist_ok=True)
    # Write beside the target, then replace it only after the ZIP is complete.
    temp = NamedTemporaryFile(dir=destination.parent, delete=False)
    path = Path(temp.name)
    try:
        with temp, ZipFile(temp, "w") as archive:
            # ZipInfo uses a fixed date. Stored entries avoid compression differences.
            archive.writestr(entry("__main__.py"), LAUNCHER)
            for name in MODULES:
                member = f"renewmargin/{name}"
                source = (ROOT / member).read_text(encoding="utf-8")
                compile(source, member, "exec")
                archive.writestr(entry(member), source.encode("utf-8"))
        path.replace(destination)
    finally:
        path.unlink(missing_ok=True)
    return destination


def main(argv):
    usage = "Usage: build_zipapp.py [-h | --help]"
    if argv in (["-h"], ["--help"]):
        print(usage)
        print("With no arguments, build or replace dist/renewmargin.pyz in the current directory.")
        return 0
    if argv:
        print(usage, file=sys.stderr)
        return 2
    print(build())
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
