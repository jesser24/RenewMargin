"""Command line interface for python -m renewmargin."""

import argparse
import json
import sys
from dataclasses import asdict, replace
from pathlib import Path

from .config import load_scenario
from .model import Plan, Result, Scenario, plan, simulate


def _when(hour: int) -> str:
    day, remainder = divmod(hour, 24)
    return f"J+{day} {remainder:02d} h"


def _describe(case: Scenario, result: Result) -> str:
    verdict = "OK" if result.passed else "ÉCHEC"
    reason = ""
    if result.late_hours:
        reason = f" (retard de {result.late_hours} h)"
    elif result.margin_hours == 0:
        reason = " (à l’échéance)"
    elif not result.passed:
        reason = " (sous le seuil)"
    return (
        f"Émission J+0 | Échéance {_when(result.expiry_hour)}\n"
        f"Première tentative {_when(result.first_hour)} | "
        f"Échecs {case.failures} | Intervalle {case.interval_hours} h\n"
        f"Succès {_when(result.success_hour)} | "
        f"Déploiement {_when(result.deployed_hour)}\n"
        f"{verdict} | Marge {result.margin_hours:+d} h{reason} | "
        f"Seuil {case.minimum_hours} h"
    )


def _describe_plan(case: Scenario, limits: Plan) -> str:
    start = ("impossible même à J+0" if limits.latest_start_day is None
             else f"J+{limits.latest_start_day}")
    failures = ("même un succès immédiat ne suffit pas" if limits.max_failures is None
                else str(limits.max_failures))
    return (f"Dernier départ possible pour le nombre d’échecs prévu — {start}\n"
            f"Échecs tolérés à J+{case.first_day} — {failures}")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        description="Simuler un calendrier de renouvellement TLS hors ligne.",
        allow_abbrev=False,
    )
    parser.add_argument("scenario", type=Path, help="fichier JSON local")
    parser.add_argument("--json", action="store_true", help="sortie JSON")
    parser.add_argument("--compare", action="store_true",
                        help="comparer aux deux tiers sans changer le verdict principal")
    parser.add_argument("--plan", action="store_true",
                        help="calculer le dernier départ et le nombre maximal d’échecs")
    args = parser.parse_args(argv)
    try:
        case = load_scenario(args.scenario)
    except (ValueError, OSError) as exc:
        error = str(exc)
        print(json.dumps({"error": error}) if args.json else f"Entrée invalide — {error}",
              file=sys.stderr)
        return 2

    result = simulate(case)
    report = {"scenario": asdict(case), **asdict(result)}
    lines = [_describe(case, result)]
    if args.plan:
        limits = plan(case)
        report["plan"] = asdict(limits)
        lines.append(_describe_plan(case, limits))
    if args.compare:
        alternative = replace(case, first_attempt="two_thirds")
        other = simulate(alternative)
        gain = other.margin_hours - result.margin_hours
        report.update(two_thirds=asdict(other), gain_hours=gain)
        lines.extend(["", "Comparaison aux deux tiers", _describe(alternative, other),
                      f"Variation de marge {gain:+d} h"])
    print(json.dumps(report, sort_keys=True) if args.json else "\n".join(lines))
    return 0 if result.passed else 1


if __name__ == "__main__":
    sys.exit(main())
