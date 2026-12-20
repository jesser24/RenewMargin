"""Elapsed hours from issuance in UTC. No system clock or network."""

from dataclasses import dataclass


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
    first = case.first_day * 24
    success = first + case.failures * case.interval_hours
    deployed = success + case.deployment_hours
    expiry = case.validity_days * 24
    margin = expiry - deployed
    return Result(first, success, deployed, expiry, margin, max(0, -margin),
                  margin >= case.required_hours)


@dataclass(frozen=True)
class Plan:
    """Independent limits. None means infeasible or, for zero failures, no interval."""

    latest_start_day: int | None
    max_failures: int | None
    max_deployment_hours: int | None
    shortfall_hours: int
    max_interval_hours: int | None
    min_validity_days: int


def _min_validity_days(case: Scenario) -> int:
    """Keep the start rule fixed, recalculating the day for relative starts."""
    hours = case.failures * case.interval_hours + case.deployment_hours + case.required_hours
    days_needed = (hours + 23) // 24
    if isinstance(case.first_attempt, int):
        return case.first_attempt + days_needed
    # D - ceil(2D/3) = floor(D/3) whole days remain after the first attempt.
    return 3 * days_needed


def plan(case: Scenario) -> Plan:
    """Hold all other inputs fixed when solving for each limit."""
    result = simulate(case)
    latest_deployment = result.expiry_hour - case.required_hours
    latest_success = latest_deployment - case.deployment_hours
    start_budget = latest_success - case.failures * case.interval_hours
    retry_budget = latest_success - result.first_hour
    deployment_budget = latest_deployment - result.success_hour
    # There is no interval before the first attempt. Each retry takes at
    # least one whole hour, even if the remaining budget is positive.
    interval = None
    if case.failures and retry_budget >= case.failures:
        interval = retry_budget // case.failures
    return Plan(
        latest_start_day=start_budget // 24 if start_budget >= 0 else None,
        max_failures=retry_budget // case.interval_hours if retry_budget >= 0 else None,
        max_deployment_hours=deployment_budget if deployment_budget >= 0 else None,
        shortfall_hours=max(0, result.deployed_hour - latest_deployment),
        max_interval_hours=interval,
        min_validity_days=_min_validity_days(case),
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
    cutoff = plan(case).max_failures
    if cutoff is not None and cutoff < last:
        indices.update((cutoff, cutoff + 1))

    rows = []
    for index in sorted(indices):
        hour = case.first_day * 24 + index * case.interval_hours
        margin = case.validity_days * 24 - hour - case.deployment_hours
        rows.append(Attempt(index + 1, hour, index == last, margin,
                            margin >= case.required_hours))
    return tuple(rows)
