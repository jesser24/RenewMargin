"""Render renewal simulations to any text stream without parsing command-line arguments."""

from dataclasses import asdict, dataclass, fields, replace
import json
from typing import TextIO

from .config import MAX_DIGITS, scenario_schema
from .model import (
    Plan, Result, Scenario, Summary, attempts, minimum_input, minimum_validity_days,
    plan, simulate, summarize,
)

_INPUT_LIMIT = 10**MAX_DIGITS
_OVERRIDE_KEYS = {
    "validity_days": "validity_days_override",
    "failures": "failure_override",
    "first_attempt": "first_attempt_override",
    "interval_hours": "interval_hours_override",
    "deployment_hours": "deployment_hours_override",
    "minimum_hours": "minimum_hours_override",
}
SIMULATION_FIELDS = tuple(_OVERRIDE_KEYS)


def validate_overrides(changes: dict[str, int | str]) -> None:
    """Apply the same bounds to the Python API and to options before reading stdin."""
    for name, value in changes.items():
        if name not in _OVERRIDE_KEYS:
            raise ValueError("paramètre de simulation inconnu")
        if name == "first_attempt" and type(value) is str and value == "two_thirds":
            continue
        lower = minimum_input(name)
        if type(value) is not int or not lower <= value < _INPUT_LIMIT:
            option = "--" + name.replace("_", "-")
            hint = " ou two_thirds" if name == "first_attempt" else ""
            raise ValueError(f"{option} exige un entier >= {lower} de {MAX_DIGITS} chiffres au maximum{hint}")


def validate_hours(interval_hours: int | None, deployment_hours: int | None) -> None:
    """Validate a pair of optional durations independently of a full report."""
    hours = {"interval_hours": interval_hours, "deployment_hours": deployment_hours}
    validate_overrides({name: value for name, value in hours.items() if value is not None})


def validate_durations(days: tuple[int, ...], original: int | None = None,
                       *, simulated: int | None = None) -> None:
    """Check additional lifetimes even when a piped scenario is not available yet."""
    seen = set()
    for position, day in enumerate(days, start=1):
        location = f"--also-days, position {position}"
        if type(day) is not int or day < 1:
            raise ValueError(f"{location} — indiquez au moins un jour")
        if day >= _INPUT_LIMIT:
            raise ValueError(f"{location} — {MAX_DIGITS} chiffres au maximum")
        if day == simulated:
            raise ValueError(f"{location} — durée déjà indiquée avec --validity-days")
        if simulated is None and day == original:
            raise ValueError(f"{location} — durée déjà indiquée dans le fichier")
        if day in seen:
            raise ValueError(f"{location} — durée répétée dans la liste")
        seen.add(day)


@dataclass(frozen=True, kw_only=True)
class Report:
    """One validated, reusable request. Keep the source separate from any simulation."""

    source: Scenario
    validity_days: int | None = None
    also_days: tuple[int, ...] = ()
    failures: int | None = None
    first_attempt: int | str | None = None
    interval_hours: int | None = None
    deployment_hours: int | None = None
    minimum_hours: int | None = None
    json: bool = False
    compare: bool = False
    attempts: bool = False
    plan: bool = False
    summary: bool = False

    def __post_init__(self):
        if not isinstance(self.source, Scenario):
            raise TypeError("source doit être un scénario")
        # A Python caller may have bypassed the bounded JSON reader. Check even
        # overridden fields before streaming any output, without formatting them.
        for field in fields(Scenario):
            value = getattr(self.source, field.name)
            if type(value) is int and value >= _INPUT_LIMIT:
                raise ValueError(f"{field.name} — {MAX_DIGITS} chiffres au maximum")
        if type(self.also_days) is not tuple:
            raise TypeError("also_days exige un tuple")
        for flag in (self.json, self.compare, self.attempts, self.plan, self.summary):
            if type(flag) is not bool:
                raise TypeError("option de rapport non booléenne")
        if self.summary and (self.plan or self.attempts):
            raise ValueError("Retirez --summary pour afficher --plan ou --attempts.")
        validate_overrides(self._changes())
        validate_durations(self.also_days, self.source.validity_days, simulated=self.validity_days)

    @property
    def failure_override(self) -> dict[str, int] | None:
        return self.overrides().get("failure_override")

    def _changes(self) -> dict[str, int | str]:
        """Use the same explicit fields for simulation and provenance."""
        return {name: value for name in _OVERRIDE_KEYS
                if (value := getattr(self, name)) is not None}

    def overrides(self) -> dict:
        """Record explicit choices, even when they match the original value."""
        return {
            _OVERRIDE_KEYS[name]: {"original": getattr(self.source, name), "simulated": value}
            for name, value in self._changes().items()
        }

    def write(self, out: TextIO) -> bool:
        """Return the primary verdict after each write reports its full length.

        The caller owns flushing and closing. A short write raises OSError.
        """
        if not callable(getattr(out, "write", None)):
            raise TypeError("un flux texte en écriture est nécessaire")
        changes = self._changes()
        base = replace(self.source, **changes) if changes else self.source
        return _write_reports(base, (base.validity_days, *self.also_days), self, out)


def _emit(out: TextIO, text: str) -> None:
    # Retrying the whole chunk would duplicate any prefix already written.
    try:
        written = out.write(text)
    except UnicodeEncodeError:
        raise  # Keep the CLI's UTF-8 guidance.
    except ValueError:
        # A text stream may close between chunks of a multi-lifetime report.
        raise OSError("flux de sortie indisponible") from None
    if type(written) is not int or written != len(text):
        raise OSError("écriture incomplète du rapport")


def write_schema(out: TextIO) -> bool:
    """Write the editor schema. A successful export never evaluates a schedule."""
    _emit(out, json.dumps(scenario_schema(), ensure_ascii=False, indent=2) + "\n")
    return True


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


def _render(case: Scenario, result: Result, options: Report) -> str:
    if options.compare:
        alternative = replace(case, first_attempt="two_thirds")
        other = simulate(alternative)
        gain = other.margin_hours - result.margin_hours

    if options.json:
        report = _json_summary(case, result, options)
        report["scenario"] = asdict(case)
        report.update(options.overrides())
        # Additional lifetimes are explicit inputs, not replacements of the first one.
        if case.validity_days != options.validity_days:
            report.pop("validity_days_override", None)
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
        report.update(options.overrides())
        if other is not None:
            report["two_thirds"] = asdict(other)
        _emit(out, json.dumps(report, sort_keys=True) + "\n")
    else:
        label = "Simulation" if options._changes() else "Fichier"
        _emit(out, _summary_line(label, original) + "\n")
        if other is not None:
            _emit(out, _summary_line("Deux tiers", other) + "\n")
    return original.passed


def _write_reports(base: Scenario, days: tuple[int, ...], options: Report, out: TextIO) -> bool:
    if options.validity_days is not None and not options.json:
        _emit(out, f"Validité simulée — {base.validity_days} j | Validité initiale — "
                   f"{options.source.validity_days} j\n")
    if options.first_attempt is not None and not options.json:
        def rule(value):
            return "deux tiers" if value == "two_thirds" else f"J+{value}"

        _emit(out, f"Départ simulé — {rule(base.first_attempt)} | "
                   f"Départ initial — {rule(options.source.first_attempt)}\n")
    if options.failures is not None and not options.json:
        _emit(out, f"Échecs simulés — {base.failures} | Valeur du fichier — "
                   f"{options.source.failures}\n")
    if options.interval_hours is not None and not options.json:
        _emit(out, f"Intervalle simulé — {base.interval_hours} h | Intervalle initial — "
                   f"{options.source.interval_hours} h\n")
    if options.deployment_hours is not None and not options.json:
        _emit(out, f"Déploiement simulé — {base.deployment_hours} h | Durée initiale — "
                   f"{options.source.deployment_hours} h\n")
    if options.minimum_hours is not None and not options.json:
        _emit(out, f"Seuil simulé — {base.minimum_hours} h | Seuil initial — "
                   f"{options.source.minimum_hours} h\n")
    if options.summary:
        return _write_summary(base, days, options, out)
    if len(days) == 1:
        result = simulate(base)
        _emit(out, _render(base, result, options) + "\n")
        return result.passed

    cases = (replace(base, validity_days=d) for d in days)
    if options.json:
        # The sorted JSON envelope needs its verdict before the first row.
        # Only the lifetime changes, so the shortest one determines success.
        passed = min(days) >= minimum_validity_days(base)
        _emit(out, '{"passed": ' + json.dumps(passed) + ', "results": [')
        for index, case in enumerate(cases):
            if index:
                _emit(out, ", ")
            _emit(out, _render(case, simulate(case), options))
        _emit(out, "]}\n")
        return passed

    accepted = 0
    for case in cases:
        result = simulate(case)
        accepted += result.passed
        _emit(out, f"Validité de {case.validity_days} jours\n")
        _emit(out, _render(case, result, options) + "\n\n")
    _emit(out, f"Bilan — {accepted}/{len(days)} calendriers acceptés\n")
    return accepted == len(days)
