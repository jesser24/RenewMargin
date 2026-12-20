"""Run one CLI in a disposable interpreter with Python socket events blocked."""

from pathlib import Path
import runpy
import sys


def main():
    target = Path(sys.argv.pop(1))
    attempts = []

    def deny_socket(event, args):
        if event.startswith("socket."):
            attempts.append(event)
            raise RuntimeError("Unexpected socket event")

    sys.addaudithook(deny_socket)
    try:
        if target.is_dir():
            sys.path.insert(0, str(target))
            runpy.run_module("renewmargin", run_name="__main__")
        else:
            runpy.run_path(str(target), run_name="__main__")
    finally:
        # A caller that catches the exception still fails the offline check.
        if attempts:
            print(attempts[0], file=sys.stderr)
            raise SystemExit(97)


if __name__ == "__main__":
    main()
