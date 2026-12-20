"""Decode one small, unambiguous JSON object."""

import json
from dataclasses import fields
from pathlib import Path

from .model import Scenario

MAX_BYTES = 65536


def _unique_pairs(pairs):
    values = {}
    for key, value in pairs:
        if key in values:
            raise ValueError(f"clé répétée {ascii(key)}")
        values[key] = value
    return values


def _integer(raw):
    if len(raw.lstrip("-")) > 18:
        raise ValueError("entier de plus de 18 chiffres")
    return int(raw)


def load_scenario(path: Path) -> Scenario:
    if not path.is_file():
        raise ValueError("fichier local introuvable ou non ordinaire")
    with path.open("rb") as stream:
        raw = stream.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise ValueError("fichier de plus de 64 Kio")
    try:
        data = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=_unique_pairs,
                          parse_int=_integer)
    except RecursionError as exc:
        raise ValueError("JSON trop imbriqué") from exc
    if not isinstance(data, dict):
        raise ValueError("un objet JSON est attendu")
    names = {field.name for field in fields(Scenario)}
    if data.keys() - names:
        raise ValueError(f"champ inconnu {ascii(min(data.keys() - names))}")
    if names - data.keys():
        raise ValueError(f"champ manquant {min(names - data.keys())}")
    return Scenario(**data)
