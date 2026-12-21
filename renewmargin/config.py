"""Decode one small, unambiguous JSON object."""

import errno
import io
import json
import os
import stat
from dataclasses import fields
from pathlib import Path
from typing import BinaryIO

from .model import Scenario, minimum_input

MAX_BYTES = 65536
MAX_DIGITS = 18
FIELDS = frozenset(field.name for field in fields(Scenario))


def scenario_schema() -> dict:
    """Return a fresh, self-contained JSON Schema for decoded scenario objects."""
    descriptions = {
        "validity_days": "Durée de validité en jours.",
        "first_attempt": "Jour du premier essai depuis J+0 ou deux tiers arrondis au jour supérieur.",
        "failures": "Nombre d’échecs avant le premier succès.",
        "interval_hours": "Intervalle entre deux tentatives en heures.",
        "deployment_hours": "Durée de mise en service après le succès en heures.",
        "minimum_hours": "Marge exigée en heures. Le déploiement doit toujours précéder l’échéance.",
    }
    properties = {}
    for field in fields(Scenario):
        name = field.name
        rule = {"type": "integer", "minimum": minimum_input(name), "maximum": 10**MAX_DIGITS - 1}
        if name == "first_attempt":
            rule = {"oneOf": [rule, {"const": "two_thirds"}]}
        properties[name] = {"description": descriptions[name], **rule}
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "title": "Scénario de renouvellement TLS pour RenewMargin",
        "type": "object",
        "additionalProperties": False,
        "required": list(properties),
        "properties": properties,
    }


def _unique_pairs(pairs):
    values = {}
    for position, (key, value) in enumerate(pairs, start=1):
        if key in values:
            label = key if key in FIELDS else f"en position {position}"
            raise ValueError(f"clé répétée {label}")
        values[key] = value
    return values


def _integer(raw):
    if len(raw.lstrip("-")) > MAX_DIGITS:
        raise ValueError(f"entier de plus de {MAX_DIGITS} chiffres")
    return int(raw)


def _open_input(path: str, flags: int) -> int:
    # A FIFO substituted after stat() must not wait for a writer on POSIX.
    return os.open(path, flags | getattr(os, "O_NONBLOCK", 0))


def load_scenario(path: Path) -> Scenario:
    try:
        if not stat.S_ISREG(path.stat().st_mode):
            raise ValueError("fichier de scénario non ordinaire")
        with io.open(path, "rb", opener=_open_input) as stream:
            # The name may now refer to another object. Check the actual handle.
            if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
                raise ValueError("fichier de scénario non ordinaire")
            return read_scenario(stream)
    except FileNotFoundError:
        raise ValueError("fichier de scénario introuvable") from None
    except NotADirectoryError:
        raise ValueError("un élément du chemin du scénario n’est pas un dossier") from None
    except PermissionError:
        raise ValueError("accès refusé au fichier du scénario") from None
    except OSError as exc:
        if exc.errno == errno.ENAMETOOLONG:
            raise ValueError("chemin du scénario trop long") from None
        if exc.errno == errno.ELOOP:
            raise ValueError("trop de liens symboliques dans le chemin du scénario") from None
        raise ValueError("lecture du fichier du scénario impossible") from None


def read_scenario(stream: BinaryIO) -> Scenario:
    """Read one bounded UTF-8 document to EOF without closing the caller's stream."""
    raw = bytearray()
    # A short read need not mark EOF. Reserve one byte to detect excess data
    # even when the first 64 KiB already form a valid JSON document.
    while len(raw) <= MAX_BYTES:
        remaining = MAX_BYTES + 1 - len(raw)
        try:
            chunk = stream.read(remaining)
        except (OSError, ValueError):
            raise ValueError("lecture du scénario impossible") from None
        if not isinstance(chunk, bytes) or len(chunk) > remaining:
            raise ValueError("flux binaire du scénario illisible")
        if not chunk:
            break
        raw.extend(chunk)
    if len(raw) > MAX_BYTES:
        raise ValueError("scénario de plus de 64 Kio")
    try:
        data = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=_unique_pairs,
                          parse_int=_integer)
    except UnicodeDecodeError:
        raise ValueError("fichier illisible en UTF-8") from None
    except json.JSONDecodeError as exc:
        raise ValueError(f"JSON invalide à la ligne {exc.lineno}, colonne {exc.colno}") from None
    except RecursionError as exc:
        raise ValueError("JSON trop imbriqué") from exc
    if not isinstance(data, dict):
        raise ValueError("un objet JSON est attendu")
    # Report where to look without copying arbitrary file content into CI logs.
    for position, key in enumerate(data, start=1):
        if key not in FIELDS:
            raise ValueError(f"champ inconnu en position {position}")
    missing = FIELDS - data.keys()
    if missing:
        raise ValueError(f"champ manquant {min(missing)}")
    return Scenario(**data)
