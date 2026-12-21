"""Command line interface for python -m renewmargin."""

import argparse
from contextlib import suppress
import errno
import json
import sys
from pathlib import Path

from .config import MAX_DIGITS, load_scenario, read_scenario
from .report import SIMULATION_FIELDS, Report, validate_durations, validate_overrides, write_schema


OUTPUT_ERROR = 3
MAX_RANGE_DAYS = 366


def _diagnose(message: str, as_json: bool, *, prefix: str = "") -> None:
    """Keep the original exit status even if the diagnostic channel is gone."""
    stream = sys.stderr
    if stream is None:
        return
    line = json.dumps({"error": message}) if as_json else prefix + message
    # Never fall back to stdout, which may contain a machine-readable report.
    with suppress(OSError, ValueError):
        stream.write(line + "\n")
        stream.flush()


def _unsigned(token: str, location: str) -> int:
    """Parse bounded CLI integers without reflecting arbitrary text in diagnostics."""
    if not (token.isascii() and token.isdecimal()):
        raise ValueError(f"{location} — utilisez les chiffres de 0 à 9 sans espaces")
    if len(token) > MAX_DIGITS:
        raise ValueError(f"{location} — {MAX_DIGITS} chiffres au maximum")
    return int(token)


def _simulation_values(args: argparse.Namespace) -> dict[str, int | str]:
    """Parse each override once before waiting for a scenario on stdin."""
    values = {}
    for field in SIMULATION_FIELDS:
        supplied = getattr(args, field)
        if supplied is not None:
            option = "--" + field.replace("_", "-")
            token = supplied[0]
            if field == "first_attempt" and token == "two_thirds":
                values[field] = token
            else:
                values[field] = _unsigned(token, option)
    validate_overrides(values)
    return values


def _validities(extra: list[str] | None) -> tuple[int, ...]:
    tokens = (token for group in extra or () for token in group.split(","))
    days = []
    # Only compact ranges amplify input. Preserve the existing explicit list API.
    remaining = MAX_RANGE_DAYS
    for token in tokens:
        location = f"--also-days, position {len(days) + 1}"
        if not token:
            raise ValueError(f"{location} — durée manquante")
        start, separator, stop = token.partition("..")
        if not separator:
            days.append(_unsigned(token, location))
            continue
        if not start or not stop or ".." in stop:
            raise ValueError(f"{location} — indiquez les deux bornes, par exemple 65..68")
        first = _unsigned(start, location)
        last = _unsigned(stop, location)
        if not first or last < first:
            raise ValueError(f"{location} — indiquez une plage croissante à partir de 1 jour")
        count = last - first + 1
        if count > remaining:
            raise ValueError(f"{location} — les plages peuvent ajouter {MAX_RANGE_DAYS} durées au total")
        remaining -= count
        days.extend(range(first, last + 1))
    return tuple(days)


class _Parser(argparse.ArgumentParser):
    """Keep raw argument values out of the terminal and machine-readable logs."""

    def __init__(self, *, json_errors: bool):
        super().__init__(
            prog="renewmargin", allow_abbrev=False, exit_on_error=False,
            description="Simuler un calendrier de renouvellement TLS hors ligne.",
        )
        self.json_errors = json_errors

    def print_help(self, file=None):
        """Check the help stream before argparse exits with a success status."""
        stream = sys.stdout if file is None else file
        text = self.format_help()
        try:
            if stream is None or stream.write(text) != len(text):
                raise OSError("incomplete help output")
            stream.flush()
        except (OSError, ValueError):
            _diagnose("Écriture de l’aide impossible", self.json_errors)
            self.exit(OUTPUT_ERROR)

    def fail(self, hint):
        # argparse can send usage to stdout when stderr is unavailable.
        prefix = "" if self.json_errors else self.format_usage() + "Commande invalide — "
        _diagnose(hint, self.json_errors, prefix=prefix)
        self.exit(2)

    def error(self, message=None):
        # argparse may include user-supplied values in its localized messages.
        self.fail("Indiquez un fichier de scénario ou utilisez --stdin. Consultez --help pour les options.")

    def parse_command(self, argv):
        try:
            args, extra = self.parse_known_args(argv)
        except argparse.ArgumentError as exc:
            option = exc.argument_name
            if option == "--also-days":
                self.fail("--also-days attend une liste de durées, par exemple 64,45.")
            if option == "--validity-days":
                self.fail("--validity-days attend une durée en jours entiers, par exemple 64.")
            if option == "--failures":
                self.fail("--failures attend un nombre d’échecs, par exemple 2.")
            if option == "--first-attempt":
                self.fail("--first-attempt attend un jour ou two_thirds.")
            if option in ("--interval-hours", "--deployment-hours", "--minimum-hours"):
                self.fail(f"{option} attend une durée en heures entières.")
            if option == "--output":
                self.fail("--output attend le nom d’un nouveau fichier.")
            if option in ("--json", "--compare", "--plan", "--attempts", "--summary", "--schema", "--stdin"):
                self.fail(f"L’option {option} ne prend aucune valeur.")
            self.error()
        if extra:
            self.fail("Argument en trop ou option inconnue. Consultez --help.")
        if args.schema:
            if (args.scenario is not None or args.stdin or args.compare or args.plan or args.attempts
                    or args.summary or args.also_days or any(getattr(args, f) for f in SIMULATION_FIELDS)):
                self.fail("Utilisez --schema sans scénario ni option de simulation.")
        elif args.stdin:
            if args.scenario is not None:
                self.fail("Utilisez --stdin sans nom de fichier de scénario.")
        elif args.scenario is None:
            self.error()
        if args.summary and (args.plan or args.attempts):
            self.fail("Retirez --summary pour afficher --plan ou --attempts.")
        for field in SIMULATION_FIELDS:
            supplied = getattr(args, field)
            if supplied is not None and len(supplied) != 1:
                self.fail(f"Indiquez --{field.replace('_', '-')} une seule fois.")
        if args.output is not None and (len(args.output) != 1 or not args.output[0]):
            self.fail("Indiquez un seul nom de fichier non vide avec --output.")
        return args


def _create_output(path: str):
    """Keep path decoding errors separate from report generation failures."""
    try:
        return open(path, "x", encoding="utf-8")
    except ValueError:
        # Embedded NUL and filenames that cannot be encoded on this platform.
        raise OSError(errno.EINVAL, "invalid destination") from None


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    # After the option terminator a file can literally be named --json.
    options = argv[:argv.index("--")] if "--" in argv else argv
    parser = _Parser(json_errors="--json" in options)
    parser.add_argument("scenario", nargs="?", type=Path, help="fichier JSON local sauf avec --stdin ou --schema")
    parser.add_argument("--stdin", action="store_true",
                        help="lire un scénario JSON UTF-8 sur l’entrée standard jusqu’à la fin du flux")
    parser.add_argument("--schema", action="store_true",
                        help="exporter le schéma JSON des scénarios sans lancer de simulation")
    parser.add_argument("--json", action="store_true", help="sortie JSON")
    parser.add_argument("--summary", action="store_true",
                        help="résumer les verdicts et la marge minimale, sans --plan ni --attempts")
    parser.add_argument("--compare", action="store_true",
                        help="comparer aux deux tiers sans changer le verdict principal")
    parser.add_argument("--plan", action="store_true",
                        help="calculer la validité minimale et les heures limites du calendrier")
    parser.add_argument("--attempts", action="store_true",
                        help="montrer la marge si chaque essai réussissait (8 lignes maximum)")
    parser.add_argument("--validity-days", metavar="JOURS", action="append",
                        help="remplacer la validité du fichier pour cette simulation (au moins 1 jour)")
    parser.add_argument("--also-days", metavar="JOURS", action="append",
                        help="ajouter des durées en jours, par exemple 45,65..68 (bornes incluses)")
    parser.add_argument("--failures", metavar="N", action="append",
                        help="simuler N échecs au lieu de la valeur du fichier, sans le modifier")
    parser.add_argument("--first-attempt", metavar="DÉPART", action="append",
                        help="simuler un départ à un jour fixe (0 ou plus) ou aux deux tiers (two_thirds)")
    parser.add_argument("--interval-hours", metavar="H", action="append",
                        help="simuler un intervalle entre tentatives (au moins 1 h)")
    parser.add_argument("--deployment-hours", metavar="H", action="append",
                        help="simuler un délai de déploiement (0 h ou plus)")
    parser.add_argument("--minimum-hours", metavar="H", action="append",
                        help="simuler une marge minimale (0 h ou plus) en exigeant un déploiement avant expiration")
    parser.add_argument("--output", metavar="FICHIER", action="append",
                        help="enregistrer le rapport ou le schéma en UTF-8 dans un nouveau fichier")
    args = parser.parse_command(argv)
    try:
        if args.schema:
            write = write_schema
        else:
            changes = _simulation_values(args)
            days = _validities(args.also_days)
            # Reject invalid lists before touching either input source.
            primary = changes.get("validity_days")
            validate_durations(days, simulated=primary if isinstance(primary, int) else None)
            if args.stdin:
                stream = getattr(sys.stdin, "buffer", None)
                if not callable(getattr(stream, "read", None)):
                    raise ValueError("entrée standard indisponible")
                base = read_scenario(stream)
            else:
                base = load_scenario(args.scenario)
            # Only apply overrides after validating the complete document.
            report = Report(
                source=base, also_days=days, **changes,
                json=args.json, compare=args.compare,
                attempts=args.attempts, plan=args.plan, summary=args.summary,
            )
            write = report.write
    except (ValueError, OSError) as exc:
        _diagnose(str(exc), args.json, prefix="Entrée invalide — ")
        return 2

    try:
        if args.output:
            # Exclusive creation after all validation. Never check existence then truncate.
            with _create_output(args.output[0]) as out:
                passed = write(out)
        else:
            if sys.stdout is None or getattr(sys.stdout, "closed", False):
                raise OSError(errno.EBADF, "stdout unavailable")
            passed = write(sys.stdout)
            # A buffered stream can accept every write and fail only at flush.
            try:
                sys.stdout.flush()
            except ValueError:
                raise OSError(errno.EBADF, "stdout unavailable") from None
    except (OSError, UnicodeEncodeError) as exc:
        message = "Écriture du schéma impossible" if args.schema else "Écriture du rapport impossible"
        if isinstance(exc, UnicodeEncodeError):
            message += " — utilisez un flux texte UTF-8"
        elif exc.errno == errno.EINVAL and args.output:
            message += " — vérifiez le nom du fichier de destination"
        elif exc.errno == errno.ENOSPC:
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
        _diagnose(message, args.json)
        return OUTPUT_ERROR
    return 0 if passed else 1


if __name__ == "__main__":
    # Keep redirected CI reports readable even on ASCII-only build agents.
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="backslashreplace")
    try:
        status = main()
    except SystemExit as exc:
        # argparse handles both help and syntax errors before simulation.
        status = exc.code
    finally:
        # A failed buffered write may be retried at shutdown, replacing the
        # intended status with 120. Only the standalone process owns stderr.
        if sys.stderr is not None:
            try:
                sys.stderr.flush()
            except (OSError, ValueError):
                with suppress(OSError, ValueError):
                    sys.stderr.close()
    if status == OUTPUT_ERROR and sys.stdout is not None:
        # Avoid a second flush at interpreter shutdown overriding the exit code.
        # Only the standalone command owns the process stream.
        with suppress(OSError, ValueError):
            sys.stdout.close()
    sys.exit(status)
