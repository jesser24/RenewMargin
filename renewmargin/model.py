"""Elapsed hours from issuance in UTC. No system clock or network."""

from dataclasses import dataclass
from typing import Union


@dataclass(frozen=True)
class Scenario:
    validity_days: int
    first_attempt: Union[int, str]
    failures: int
    interval_hours: int
    deployment_hours: int
    minimum_hours: int

    def __post_init__(self):
        for name, value in vars(self).items():
            if name == "first_attempt" and value == "two_thirds":
                continue
            minimum = 1 if name in ("validity_days", "interval_hours") else 0
            # bool is an int subclass, but JSON true cannot stand for one hour.
            if type(value) is not int or value < minimum:
                hint = ' ou "two_thirds"' if name == "first_attempt" else ""
                raise ValueError(f"{name} exige un entier >= {minimum}{hint}")


@dataclass(frozen=True)
class Result:
    first_hour: int
    success_hour: int
    deployed_hour: int
    expiry_hour: int
    margin_hours: int
    late_hours: int
    passed: bool


def simulate(case: Scenario) -> Result:
    """The first success occurs after exactly 'failures' retry intervals."""
    day = case.first_attempt
    if day == "two_thirds":
        day = (2 * case.validity_days + 2) // 3
    first = day * 24
    success = first + case.failures * case.interval_hours
    deployed = success + case.deployment_hours
    expiry = case.validity_days * 24
    margin = expiry - deployed
    return Result(first, success, deployed, expiry, margin, max(0, -margin),
                  margin > 0 and margin >= case.minimum_hours)
