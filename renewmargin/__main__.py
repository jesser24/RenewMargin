"""Command line interface for python -m renewmargin."""

import argparse
from contextlib import suppress
import errno
import json
import sys
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from typing import TextIO

from .config import MAX_DIGITS, load_scenario
from .model import Plan, Result, Scenario, Summary, attempts, plan, simulate, summarize


OUTPUT_ERROR = 3


@dataclass(frozen=True, kw_only=True)
class Report:
    """One validated, reusable request. Keep the source separate from any simulation."""

    source: Scenario
    also_days: tuple[int, ...] = ()
    failures: int | None = None
    json: bool = False
    compare: bool = False
    attempts: bool = False
    plan: bool = False
    summary: bool = False

    def __post_init__(self):
        if not isinstance(self.source, Scenario):
            raise TypeError("source doit être un scénario")
        if type(self.also_days) is not tuple:
            raise TypeError("also_days exige un tuple")
        for flag in (self.json, self.compare, self.attempts, self.plan, self.summary):
            if type(flag) is not bool:
                raise TypeError("option de rapport non booléenne")
        if self.summary and (self.plan or self.attempts):
            raise ValueError("Retirez --summary pour afficher --plan ou --attempts.")
        if self.failures is not None and (
            type(self.failures) is not int or not 0 <= self.failures < 10**MAX_DIGITS
        ):
            raise ValueError("nombre d’échecs invalide")
        seen = set()
        for position, day in enumerate(self.also_days, start=1):
            location = f"--also-days, position {position}"
            if type(day) is not int or day < 1:
                raise ValueError(f"{location} — indiquez au moins un jour")
            if day >= 10**MAX_DIGITS:
                raise ValueError(f"{location} — {MAX_DIGITS} chiffres au maximum")
            if day == self.source.validity_days:
                raise ValueError(f"{location} — durée déjà indiquée dans le fichier")
            if day in seen:
                raise ValueError(f"{location} — durée répétée dans la liste")
            seen.add(day)

    @property
    def failure_override(self) -> dict[str, int] | None:
        if self.failures is None:
            return None
        return {"original": self.source.failures, "simulated": self.failures}

    def write(self, out: TextIO) -> bool:
        """Stream to a caller-owned text sink and return the primary verdict."""
        base = self.source if self.failures is None else replace(self.source, failures=self.failures)
        return _write_reports(base, (base.validity_days, *self.also_days), self, out)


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
    def deadline(hour: int | None) -> str:
        return "impossible dès l’émission" if hour is None else _when(hour)

    start = ("impossible même à J+0" if limits.latest_start_day is None
             else f"J+{limits.latest_start_day}")
    failures = ("même un succès immédiat ne suffit pas" if limits.max_failures is None
                else str(limits.max_failures))
    if not case.failures:
        interval = "sans effet, le premier essai réussit"
    elif limits.max_interval_hours is None:
        interval = "impossible même avec un essai par heure"
    else:
        interval = f"{limits.max_interval_hours} h"
    deployment = ("même un déploiement immédiat ne suffit pas"
                  if limits.max_deployment_hours is None
                  else f"{limits.max_deployment_hours} h")
    unit = "jour" if limits.min_validity_days == 1 else "jours"
    return (f"Validité minimale pour cette règle de départ — {limits.min_validity_days} {unit}\n"
            f"Dernier départ possible pour le nombre d’échecs prévu — {start}\n"
            f"Renouvellement réussi au plus tard — {deadline(limits.latest_success_hour)}\n"
            f"Mise en service au plus tard — {deadline(limits.latest_deployment_hour)}\n"
            f"Échecs tolérés à J+{case.first_day} — {failures}\n"
            f"Intervalle maximal entre tentatives — {interval}\n"
            f"Durée maximale du déploiement — {deployment}\n"
            f"Temps à gagner pour réussir le contrôle — {limits.shortfall_hours} h")


def _json_summary(case: Scenario, result: Result, options: Report) -> dict:
    report = asdict(result)
    if options.plan:
        report["plan"] = asdict(plan(case))
    if options.attempts:
        rows = attempts(case)
        report["attempts"] = [asdict(row) for row in rows]
        report["omitted_attempts"] = case.failures + 1 - len(rows)
    return report


def _text_summary(case: Scenario, result: Result, options: Report) -> list[str]:
    lines = [_describe(case, result)]
    if options.attempts:
        lines.append("Essai | Heure | Résultat simulé | Marge si succès | Contrôle si succès")
        previous = 0
        for row in attempts(case):
            gap = row.number - previous - 1
            if gap:
                lines.append(f"… {gap} essai{'s' if gap > 1 else ''} omis …")
            outcome = "succès" if row.succeeded else "échec"
            verdict = "accepté" if row.would_pass else "refusé"
            lines.append(f"{row.number} | {_when(row.hour)} | {outcome} | "
                         f"{row.margin_if_success_hours:+d} h | {verdict}")
            previous = row.number
    if options.plan:
        lines.append(_describe_plan(case, plan(case)))
    return lines


def _render(case: Scenario, options: Report) -> str:
    result = simulate(case)
    if options.compare:
        alternative = replace(case, first_attempt="two_thirds")
        other = simulate(alternative)
        gain = other.margin_hours - result.margin_hours

    if options.json:
        report = _json_summary(case, result, options)
        report["scenario"] = asdict(case)
        if options.failures is not None:
            report["failure_override"] = options.failure_override
        if options.compare:
            report["two_thirds"] = _json_summary(alternative, other, options)
            report["gain_hours"] = gain
        return json.dumps(report, sort_keys=True)

    lines = _text_summary(case, result, options)
    if options.compare:
        lines.extend(["", "Comparaison aux deux tiers"])
        lines.extend(_text_summary(alternative, other, options))
        lines.append(f"Variation de marge {gain:+d} h")
    return "\n".join(lines)


def _summary_line(label: str, stats: Summary) -> str:
    verdict = "OK" if stats.passed else "ÉCHEC"
    return (f"{label} | {verdict} | Acceptés {stats.accepted}/{stats.total} | "
            f"Marge minimale {stats.minimum_margin_hours:+d} h "
            f"pour {stats.worst_validity_days} j")


def _write_summary(base: Scenario, days: tuple[int, ...], options: Report, out: TextIO) -> bool:
    original = summarize(replace(base, validity_days=d) for d in days)
    other = None
    if options.compare:
        other = summarize(replace(base, validity_days=d, first_attempt="two_thirds") for d in days)
    if options.json:
        report = asdict(original)
        if options.failures is not None:
            report["failure_override"] = options.failure_override
        if other is not None:
            report["two_thirds"] = asdict(other)
        print(json.dumps(report, sort_keys=True), file=out)
    else:
        label = "Simulation" if options.failures is not None else "Fichier"
        print(_summary_line(label, original), file=out)
        if other is not None:
            print(_summary_line("Deux tiers", other), file=out)
    return original.passed


def _write_reports(base: Scenario, days: tuple[int, ...], options: Report, out: TextIO) -> bool:
    if options.failures is not None and not options.json:
        print(f"Échecs simulés — {base.failures} | Valeur du fichier — "
              f"{options.source.failures}", file=out)
    if options.summary:
        return _write_summary(base, days, options, out)
    if len(days) == 1:
        print(_render(base, options), file=out)
        return simulate(base).passed
    # Only the lifetime changes, so the minimum is common to all cases.
    # Compute the leading JSON verdict without materializing every scenario.
    minimum = plan(base).min_validity_days
    accepted = sum(d >= minimum for d in days)
    passed = accepted == len(days)
    cases = (replace(base, validity_days=d) for d in days)
    if options.json:
        out.write('{"passed": ' + json.dumps(passed) + ', "results": [')
        for index, case in enumerate(cases):
            if index:
                out.write(", ")
            out.write(_render(case, options))
        print("]}", file=out)
    else:
        for case in cases:
            print(f"Validité de {case.validity_days} jours", file=out)
            print(_render(case, options), file=out)
            print(file=out)
        print(f"Bilan — {accepted}/{len(days)} calendriers acceptés", file=out)
    return passed


def _unsigned(token: str, location: str) -> int:
    """Parse bounded CLI integers without reflecting arbitrary text in diagnostics."""
    if not (token.isascii() and token.isdecimal()):
        raise ValueError(f"{location} — utilisez les chiffres de 0 à 9 sans espaces")
    if len(token) > MAX_DIGITS:
        raise ValueError(f"{location} — {MAX_DIGITS} chiffres au maximum")
    return int(token)


def _validities(extra: list[str] | None) -> tuple[int, ...]:
    tokens = (token for group in extra or () for token in group.split(","))
    days = []
    for position, token in enumerate(tokens, start=1):
        location = f"--also-days, position {position}"
        if not token:
            raise ValueError(f"{location} — durée manquante")
        days.append(_unsigned(token, location))
    return tuple(days)


class _Parser(argparse.ArgumentParser):
    """Keep raw argument values out of the terminal and machine-readable logs."""

    def __init__(self, *, json_errors: bool):
        super().__init__(
            prog="renewmargin", allow_abbrev=False, exit_on_error=False,
            description="Simuler un calendrier de renouvellement TLS hors ligne.",
        )
        self.json_errors = json_errors

    def fail(self, hint):
        if self.json_errors:
            self.exit(2, json.dumps({"error": hint}) + "\n")
        self.print_usage(sys.stderr)
        self.exit(2, f"Commande invalide — {hint}\n")

    def error(self, message=None):
        # argparse may include user-supplied values in its localized messages.
        self.fail("Indiquez un seul fichier de scénario. Consultez --help pour les options.")

    def parse_command(self, argv):
        try:
            args, extra = self.parse_known_args(argv)
        except argparse.ArgumentError as exc:
            option = exc.argument_name
            if option == "--also-days":
                self.fail("--also-days attend une liste de durées, par exemple 64,45.")
            if option == "--failures":
                self.fail("--failures attend un nombre d’échecs, par exemple 2.")
            if option == "--output":
                self.fail("--output attend le nom d’un nouveau fichier.")
            if option in ("--json", "--compare", "--plan", "--attempts", "--summary"):
                self.fail(f"L’option {option} ne prend aucune valeur.")
            self.error()
        if extra:
            self.fail("Argument en trop ou option inconnue. Consultez --help.")
        if args.summary and (args.plan or args.attempts):
            self.fail("Retirez --summary pour afficher --plan ou --attempts.")
        if args.failures is not None and len(args.failures) != 1:
            self.fail("Indiquez --failures une seule fois.")
        if args.output is not None and (len(args.output) != 1 or not args.output[0]):
            self.fail("Indiquez un seul nom de fichier non vide avec --output.")
        return args


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    # After the option terminator a file can literally be named --json.
    options = argv[:argv.index("--")] if "--" in argv else argv
    parser = _Parser(json_errors="--json" in options)
    parser.add_argument("scenario", type=Path, help="fichier JSON local")
    parser.add_argument("--json", action="store_true", help="sortie JSON")
    parser.add_argument("--summary", action="store_true",
                        help="résumer les verdicts et la marge minimale, sans --plan ni --attempts")
    parser.add_argument("--compare", action="store_true",
                        help="comparer aux deux tiers sans changer le verdict principal")
    parser.add_argument("--plan", action="store_true",
                        help="calculer la validité minimale et les heures limites du calendrier")
    parser.add_argument("--attempts", action="store_true",
                        help="montrer la marge si chaque essai réussissait (8 lignes maximum)")
    parser.add_argument("--also-days", metavar="JOURS", action="append",
                        help="tester aussi d’autres durées en jours, par exemple 64,45")
    parser.add_argument("--failures", metavar="N", action="append",
                        help="simuler N échecs au lieu de la valeur du fichier, sans le modifier")
    parser.add_argument("--output", metavar="FICHIER", action="append",
                        help="enregistrer le rapport UTF-8 dans un nouveau fichier")
    args = parser.parse_command(argv)
    try:
        base = load_scenario(args.scenario)
        # Validate the complete file first so an override cannot hide an invalid value.
        report = Report(
            source=base, failures=_unsigned(args.failures[0], "--failures") if args.failures else None,
            also_days=_validities(args.also_days), json=args.json, compare=args.compare,
            attempts=args.attempts, plan=args.plan, summary=args.summary,
        )
    except (ValueError, OSError) as exc:
        error = str(exc)
        print(json.dumps({"error": error}) if args.json else f"Entrée invalide — {error}",
              file=sys.stderr)
        return 2

    try:
        if args.output:
            # Exclusive creation after all validation. Never check existence then truncate.
            with open(args.output[0], "x", encoding="utf-8") as out:
                passed = report.write(out)
        else:
            if sys.stdout is None or getattr(sys.stdout, "closed", False):
                raise OSError(errno.EBADF, "stdout unavailable")
            passed = report.write(sys.stdout)
            # A buffered stream can accept every write and fail only at flush.
            sys.stdout.flush()
    except OSError as exc:
        message = "Écriture du rapport impossible"
        if exc.errno == errno.ENOSPC:
            message += " — espace insuffisant"
        elif exc.errno == errno.ENAMETOOLONG:
            message += " — raccourcissez le chemin de destination"
        elif exc.errno == errno.ENOTDIR:
            message += " — un élément du chemin n’est pas un dossier"
        elif exc.errno == errno.EROFS:
            message += " — destination en lecture seule"
        elif exc.errno == errno.EISDIR:
            message += " — indiquez un nom de fichier dans ce dossier"
        elif isinstance(exc, FileExistsError):
            message += " — le fichier existe déjà, choisissez un autre nom"
        elif isinstance(exc, FileNotFoundError):
            message += " — dossier de destination introuvable"
        elif isinstance(exc, PermissionError):
            message += " — accès refusé"
        elif isinstance(exc, BrokenPipeError):
            message += " — canal de sortie fermé"
        print(json.dumps({"error": message}) if args.json else message, file=sys.stderr)
        return OUTPUT_ERROR
    return 0 if passed else 1


if __name__ == "__main__":
    # Keep redirected CI reports readable even on ASCII-only build agents.
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="backslashreplace")
    status = main()
    if status == OUTPUT_ERROR and sys.stdout is not None:
        # Avoid a second flush at interpreter shutdown overriding the exit code.
        # Only the standalone command owns the process stream.
        with suppress(OSError):
            sys.stdout.close()
    sys.exit(status)
