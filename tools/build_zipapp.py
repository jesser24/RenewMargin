"""Produce a portable, deterministic Python archive in the current directory."""

from pathlib import Path
from tempfile import NamedTemporaryFile
from zipfile import ZipFile, ZipInfo


ROOT = Path(__file__).resolve().parents[1]
MODULES = ("__init__.py", "__main__.py", "config.py", "model.py")
LAUNCHER = b'import runpy\nrunpy.run_module("renewmargin", run_name="__main__")\n'


def build() -> Path:
    destination = Path("dist") / "renewmargin.pyz"
    destination.parent.mkdir(exist_ok=True)
    # Write beside the target, then replace it only after the ZIP is complete.
    temp = NamedTemporaryFile(dir=destination.parent, delete=False)
    path = Path(temp.name)
    try:
        with temp, ZipFile(temp, "w") as archive:
            # ZipInfo uses a fixed date. Stored entries avoid compression differences.
            archive.writestr(ZipInfo("__main__.py"), LAUNCHER)
            for name in MODULES:
                member = f"renewmargin/{name}"
                source = (ROOT / member).read_text(encoding="utf-8")
                compile(source, member, "exec")
                archive.writestr(ZipInfo(member), source.encode("utf-8"))
        path.replace(destination)
    finally:
        path.unlink(missing_ok=True)
    return destination


if __name__ == "__main__":
    print(build())
