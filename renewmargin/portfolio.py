"""Bounded offline certificate inventory and stress testing using the core model."""

import argparse
import csv
import io
import json
from dataclasses import asdict, replace
from pathlib import Path
import sys

from .config import FIELDS, MAX_BYTES, _integer, _unique_pairs, _open_input
from .model import Scenario, plan, simulate

MAX_SERVICES = 100
MAX_STRESS = 100


def load_portfolio(raw: bytes) -> list[tuple[str, Scenario]]:
    """Validate the entire inventory before simulating it. Names are unique."""
    if len(raw) > MAX_BYTES:
        raise ValueError("inventaire de plus de 64 Kio")
    try:
        obj = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=_unique_pairs,
                         parse_int=_integer)
    except (UnicodeDecodeError, json.JSONDecodeError, RecursionError):
        raise ValueError("inventaire JSON UTF-8 invalide") from None
    if not isinstance(obj, dict) or set(obj) != {"services"}:
        raise ValueError("un objet contenant uniquement services est attendu")
    services = obj["services"]
    if not isinstance(services, list) or not 1 <= len(services) <= MAX_SERVICES:
        raise ValueError(f"services doit contenir 1 à {MAX_SERVICES} entrées")
    result = []
    seen = set()
    for i, entry in enumerate(services, 1):
        if not isinstance(entry, dict) or set(entry) != {"name", "scenario"}:
            raise ValueError(f"service {i}: name et scenario requis")
        name, fields = entry["name"], entry["scenario"]
        if (not isinstance(name, str) or not 1 <= len(name) <= 80 or
                name.strip() != name or not name.isprintable() or name in seen):
            raise ValueError(f"service {i}: nom invalide ou dupliqué")
        if not isinstance(fields, dict) or set(fields) != FIELDS:
            raise ValueError(f"service {i}: champs du scénario invalides")
        try:
            case = Scenario(**fields)
        except ValueError as exc:
            raise ValueError(f"service {i}: {exc}") from None
        seen.add(name)
        result.append((name, case))
    return result


def assess(services: list[tuple[str, Scenario]], stress_failures: int | None = None) -> dict:
    """Return sorted risk rows, comparing declared and two-thirds starts.

    Stress uses exactly N consecutive failed attempts before the first success.
    Exit verdict always includes the declared schedule and optional stress case.
    """
    if not services or len(services) > MAX_SERVICES:
        raise ValueError("nombre de services invalide")
    if stress_failures is not None and (type(stress_failures) is not int or
                                       not 0 <= stress_failures <= MAX_STRESS):
        raise ValueError(f"stress doit être compris entre 0 et {MAX_STRESS}")
    rows = []
    for name, case in services:
        base = simulate(case)
        candidate = replace(case, first_attempt="two_thirds")
        alt = simulate(candidate)
        limits = plan(case)
        stress = simulate(replace(case, failures=stress_failures)) if stress_failures is not None else None
        stress_alt = simulate(replace(candidate, failures=stress_failures)) if stress_failures is not None else None
        effective_margin = min(base.margin_hours, stress.margin_hours) if stress else base.margin_hours
        passed = base.passed and (stress is None or stress.passed)
        rows.append({"name": name, "scenario": asdict(case), "baseline": asdict(base),
                     "two_thirds": asdict(alt), "plan": asdict(limits),
                     "stress": asdict(stress) if stress else None,
                     "stress_two_thirds": asdict(stress_alt) if stress_alt else None,
                     "worst_margin_hours": effective_margin, "passed": passed})
    rows.sort(key=lambda row: (row["passed"], row["worst_margin_hours"], row["name"]))
    return {"total": len(rows), "accepted": sum(row["passed"] for row in rows),
            "passed": all(row["passed"] for row in rows),
            "minimum_margin_hours": min(row["worst_margin_hours"] for row in rows),
            "stress_failures": stress_failures, "services": rows}


def csv_report(report: dict) -> str:
    """Quote untrusted names and neutralize spreadsheet formula prefixes."""
    output = io.StringIO(newline="")
    writer = csv.writer(output)
    writer.writerow(["service", "margin_hours", "two_thirds_hours", "stress_hours",
                     "worst_margin_hours", "max_failures", "passed"])
    for row in report["services"]:
        name = row["name"]
        if name[0] in "=+-@":
            name = "'" + name
        writer.writerow([name, row["baseline"]["margin_hours"], row["two_thirds"]["margin_hours"],
                         row["stress"]["margin_hours"] if row["stress"] else "",
                         row["worst_margin_hours"], row["plan"]["max_failures"],
                         str(row["passed"]).lower()])
    return output.getvalue()


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Évaluer un portefeuille TLS hors ligne.", allow_abbrev=False)
    parser.add_argument("inventory", type=Path, help="inventaire JSON local")
    parser.add_argument("--stress", type=int, help="nombre d'échecs consécutifs pour le stress test (0 à 100)")
    parser.add_argument("--format", choices=("json", "csv"), default="json")
    args = parser.parse_args(argv)
    try:
        # Bounded read, and a regular-file check prevents waits on FIFOs.
        import io
        import os
        import stat
        if not stat.S_ISREG(args.inventory.stat().st_mode):
            raise ValueError("inventaire non ordinaire")
        with io.open(args.inventory, "rb", opener=_open_input) as stream:
            if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
                raise ValueError("inventaire non ordinaire")
            raw = stream.read(MAX_BYTES + 1)
        report = assess(load_portfolio(raw), args.stress)
    except (ValueError, OSError):
        print("Inventaire ou stress invalide (voir --help et docs/portfolio.md).", file=sys.stderr)
        return 2
    try:
        sys.stdout.write(csv_report(report) if args.format == "csv" else json.dumps(report, ensure_ascii=False, indent=2) + "\n")
        sys.stdout.flush()
    except (OSError, ValueError):
        return 3
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
