"""Command line interface for python -m renewmargin."""

import argparse
import json
import sys
from dataclasses import asdict, replace
from pathlib import Path

from .config import load_scenario
from .model import Plan, Result, Scenario, attempts, plan, simulate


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
    deployment = ("même un déploiement immédiat ne suffit pas"
                  if limits.max_deployment_hours is None
                  else f"{limits.max_deployment_hours} h")
    return (f"Dernier départ possible pour le nombre d’échecs prévu — {start}\n"
            f"Échecs tolérés à J+{case.first_day} — {failures}\n"
            f"Durée maximale du déploiement — {deployment}\n"
            f"Temps à gagner pour réussir le contrôle — {limits.shortfall_hours} h")


def _summary(case: Scenario, include_attempts: bool) -> tuple[dict, list[str]]:
    result = simulate(case)
    report = asdict(result)
    lines = [_describe(case, result)]
    if include_attempts:
        rows = attempts(case)
        report["attempts"] = [asdict(row) for row in rows]
        report["omitted_attempts"] = case.failures + 1 - len(rows)
        lines.append("Essai | Heure | Résultat simulé | Marge si succès | Contrôle si succès")
        previous = 0
        for row in rows:
            gap = row.number - previous - 1
            if gap:
                lines.append(f"… {gap} essai{'s' if gap > 1 else ''} omis …")
            outcome = "succès" if row.succeeded else "échec"
            verdict = "accepté" if row.would_pass else "refusé"
            lines.append(f"{row.number} | {_when(row.hour)} | {outcome} | "
                         f"{row.margin_if_success_hours:+d} h | {verdict}")
            previous = row.number
    return report, lines


def _evaluate(case: Scenario, options: argparse.Namespace) -> tuple[dict, str]:
    report, lines = _summary(case, options.attempts)
    report["scenario"] = asdict(case)
    if options.plan:
        limits = plan(case)
        report["plan"] = asdict(limits)
        lines.append(_describe_plan(case, limits))
    if options.compare:
        alternative = replace(case, first_attempt="two_thirds")
        other, detail = _summary(alternative, options.attempts)
        gain = other["margin_hours"] - report["margin_hours"]
        report.update(two_thirds=other, gain_hours=gain)
        lines.extend(["", "Comparaison aux deux tiers", *detail,
                      f"Variation de marge {gain:+d} h"])
    return report, "\n".join(lines)


def _scenarios(base: Scenario, extra: list[str] | None) -> list[Scenario]:
    """Always include the declared validity, even if it fails the check."""
    cases = [base]
    if extra is None:
        return cases
    seen = {base.validity_days}
    for token in ",".join(extra).split(","):
        if not (token.isascii() and token.isdecimal() and len(token) <= 18):
            raise ValueError("--also-days exige des entiers positifs séparés par des virgules")
        days = int(token)
        if days in seen:
            raise ValueError(f"durée répétée de {days} jours")
        cases.append(replace(base, validity_days=days))
        seen.add(days)
    return cases


class _JsonParser(argparse.ArgumentParser):
    """Use one JSON document on stderr, including for parser-level errors."""

    def error(self, message):
        self.exit(2, json.dumps({"error": message}) + "\n")


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    # After the option terminator a file can literally be named --json.
    options = argv[:argv.index("--")] if "--" in argv else argv
    parser_class = _JsonParser if "--json" in options else argparse.ArgumentParser
    parser = parser_class(
        description="Simuler un calendrier de renouvellement TLS hors ligne.",
        allow_abbrev=False,
    )
    parser.add_argument("scenario", type=Path, help="fichier JSON local")
    parser.add_argument("--json", action="store_true", help="sortie JSON")
    parser.add_argument("--compare", action="store_true",
                        help="comparer aux deux tiers sans changer le verdict principal")
    parser.add_argument("--plan", action="store_true",
                        help="calculer les limites de départ, d’échecs et de déploiement")
    parser.add_argument("--attempts", action="store_true",
                        help="montrer la marge si chaque essai réussissait (8 lignes maximum)")
    parser.add_argument("--also-days", metavar="JOURS", action="append",
                        help="tester aussi d’autres durées en jours, par exemple 64,45")
    args = parser.parse_args(argv)
    try:
        cases = _scenarios(load_scenario(args.scenario), args.also_days)
    except (ValueError, OSError) as exc:
        error = str(exc)
        print(json.dumps({"error": error}) if args.json else f"Entrée invalide — {error}",
              file=sys.stderr)
        return 2

    reports = [_evaluate(item, args) for item in cases]
    passed = all(row["passed"] for row, _ in reports)
    if args.also_days is None:
        report, output = reports[0]
    else:
        report = {"passed": passed, "results": [row for row, _ in reports]}
        blocks = [
            f"Validité de {case.validity_days} jours\n{description}"
            for case, (_, description) in zip(cases, reports, strict=True)
        ]
        accepted = sum(row["passed"] for row, _ in reports)
        blocks.append(f"Bilan — {accepted}/{len(cases)} calendriers acceptés")
        output = "\n\n".join(blocks)
    print(json.dumps(report, sort_keys=True) if args.json else output)
    return 0 if passed else 1


if __name__ == "__main__":
    # Keep redirected CI reports readable even on ASCII-only build agents.
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="backslashreplace")
    sys.exit(main())
