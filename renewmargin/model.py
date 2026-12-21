"""Elapsed hours from issuance in UTC. No system clock or network."""

from collections.abc import Iterable
from dataclasses import dataclass


def minimum_input(name: str) -> int:
    """Lower bound for an integer scenario field."""
    return 1 if name in ("validity_days", "interval_hours") else 0


@dataclass(frozen=True)
class Scenario:
    validity_days: int
    first_attempt: int | str
    failures: int
    interval_hours: int
    deployment_hours: int
    minimum_hours: int

    @property
    def first_day(self) -> int:
        if isinstance(self.first_attempt, int):
            return self.first_attempt
        return (2 * self.validity_days + 2) // 3

    @property
    def required_hours(self) -> int:
        # Even with a zero threshold, deployment at expiry is too late.
        return max(1, self.minimum_hours)

    @property
    def deployment_deadline(self) -> int:
        """Inclusive hour from issuance. A negative value means infeasible."""
        return self.validity_days * 24 - self.required_hours

    @property
    def success_deadline(self) -> int:
        """Reserve the full deployment duration after a successful renewal."""
        return self.deployment_deadline - self.deployment_hours

    def __post_init__(self):
        for name, value in vars(self).items():
            if name == "first_attempt" and value == "two_thirds":
                continue
            minimum = minimum_input(name)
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
    first = case.first_day * 24
    success = first + case.failures * case.interval_hours
    deployed = success + case.deployment_hours
    expiry = case.validity_days * 24
    margin = expiry - deployed
    return Result(first, success, deployed, expiry, margin, max(0, -margin),
                  margin >= case.required_hours)


@dataclass(frozen=True)
class Summary:
    total: int
    accepted: int
    passed: bool
    minimum_margin_hours: int
    worst_validity_days: int


def summarize(cases: Iterable[Scenario]) -> Summary:
    """Keep the first lifetime with the lowest margin, including ties."""
    accepted = 0
    minimum = None
    for total, case in enumerate(cases, start=1):
        result = simulate(case)
        accepted += result.passed
        if minimum is None or result.margin_hours < minimum:
            minimum = result.margin_hours
            worst = case.validity_days
    if minimum is None:
        raise ValueError("au moins un scénario est nécessaire")
    return Summary(total, accepted, accepted == total, minimum, worst)


@dataclass(frozen=True)
class Plan:
    """Independent limits. None means infeasible or, for zero failures, no interval."""

    latest_start_day: int | None
    max_failures: int | None
    max_deployment_hours: int | None
    shortfall_hours: int
    max_interval_hours: int | None
    min_validity_days: int
    latest_success_hour: int | None
    latest_deployment_hour: int | None


def minimum_validity_days(case: Scenario) -> int:
    """Keep the start rule fixed, recalculating the day for relative starts."""
    hours = case.failures * case.interval_hours + case.deployment_hours + case.required_hours
    days_needed = (hours + 23) // 24
    if isinstance(case.first_attempt, int):
        return case.first_attempt + days_needed
    # D - ceil(2D/3) = floor(D/3) whole days remain after the first attempt.
    return 3 * days_needed


def _retry_budget(case: Scenario) -> int:
    """Hours available for retries after reserving deployment and margin."""
    return case.success_deadline - case.first_day * 24


def _failure_limit(hours: int, interval: int) -> int | None:
    return hours // interval if hours >= 0 else None


def plan(case: Scenario) -> Plan:
    """Hold all other inputs fixed when solving for each limit."""
    retry_budget = _retry_budget(case)
    slack = retry_budget - case.failures * case.interval_hours
    start_budget = case.first_day * 24 + slack
    deployment_budget = case.deployment_hours + slack
    # There is no interval before the first attempt. Each retry takes at
    # least one whole hour, even if the remaining budget is positive.
    interval = None
    if case.failures and retry_budget >= case.failures:
        interval = retry_budget // case.failures
    return Plan(
        latest_start_day=start_budget // 24 if start_budget >= 0 else None,
        max_failures=_failure_limit(retry_budget, case.interval_hours),
        max_deployment_hours=deployment_budget if deployment_budget >= 0 else None,
        shortfall_hours=max(0, -slack),
        max_interval_hours=interval,
        min_validity_days=minimum_validity_days(case),
        latest_success_hour=case.success_deadline if case.success_deadline >= 0 else None,
        latest_deployment_hour=case.deployment_deadline if case.deployment_deadline >= 0 else None,
    )


@dataclass(frozen=True)
class Attempt:
    """Outcome of one attempt, plus the margin had it succeeded."""

    number: int
    hour: int
    succeeded: bool
    margin_if_success_hours: int
    would_pass: bool


def attempts(case: Scenario) -> tuple[Attempt, ...]:
    """Show at most eight rows, preserving the cutoff even for huge retry counts."""
    # The zero-based index is the number of failures before this attempt.
    last = case.failures
    indices = set(range(min(3, last + 1)))
    indices.update(range(max(0, last - 2), last + 1))
    cutoff = _failure_limit(_retry_budget(case), case.interval_hours)
    if cutoff is not None and cutoff < last:
        indices.update((cutoff, cutoff + 1))

    first = case.first_day * 24
    success_at_expiry = case.validity_days * 24 - case.deployment_hours
    required = case.required_hours
    rows = []
    for index in sorted(indices):
        hour = first + index * case.interval_hours
        margin = success_at_expiry - hour
        rows.append(Attempt(index + 1, hour, index == last, margin, margin >= required))
    return tuple(rows)
