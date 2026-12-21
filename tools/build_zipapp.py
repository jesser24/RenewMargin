"""Produce a portable, deterministic Python archive in the current directory."""

from io import BytesIO
from pathlib import Path
import sys
from tempfile import NamedTemporaryFile
from zipfile import ZipFile, ZipInfo


ROOT = Path(__file__).resolve().parents[1]
MODULES = ("__init__.py", "__main__.py", "config.py", "model.py", "report.py")
LAUNCHER = b'import runpy\nrunpy.run_module("renewmargin", run_name="__main__")\n'


def entry(name: str) -> ZipInfo:
    """Keep the same ZIP header even if the build host uses DOS attributes."""
    info = ZipInfo(name)
    info.create_system = 3  # Unix file mode, independent of the host OS.
    info.external_attr = 0o600 << 16
    return info


def archive_bytes() -> bytes:
    """Compile the exact bytes packaged and finish the ZIP before touching dist/."""
    buffer = BytesIO()
    with ZipFile(buffer, "w") as archive:
        # ZipInfo uses a fixed date. Stored entries avoid compression differences.
        archive.writestr(entry("__main__.py"), LAUNCHER)
        for name in MODULES:
            member = f"renewmargin/{name}"
            source = (ROOT / member).read_text(encoding="utf-8").encode("utf-8")
            compile(source, member, "exec")
            archive.writestr(entry(member), source)
    return buffer.getvalue()


def build() -> Path:
    content = archive_bytes()
    destination = Path("dist") / "renewmargin.pyz"
    destination.parent.mkdir(exist_ok=True)
    # Write beside the target, then replace it only after the ZIP is complete.
    temp = NamedTemporaryFile(dir=destination.parent, delete=False)
    path = Path(temp.name)
    try:
        with temp:
            if temp.write(content) != len(content):
                raise OSError("incomplete archive write")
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
    try:
        destination = build()
    except (SyntaxError, UnicodeError):
        print("Build failed: check Python syntax and UTF-8 encoding in renewmargin/.", file=sys.stderr)
        return 1
    except FileNotFoundError:
        print("Build failed: check source files and the output directory.", file=sys.stderr)
        return 1
    except OSError as exc:
        print(f"Build failed ({type(exc).__name__}): check source access and dist/.", file=sys.stderr)
        return 1
    print(destination)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
