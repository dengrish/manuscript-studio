"""Prioritize the next experiment with its independent verification reserved."""
from __future__ import annotations

from fractions import Fraction


UNITS = ("wall_seconds", "cpu_seconds", "gpu_seconds", "api_calls", "cost_cents")
_BONUS = {"falsification": 3, "replication": 2, "sensitivity": 1, "exploration": 0}


def cost(raw, *, estimate=False):
    """Expand omitted resources to zero. Each planned stage needs time and work."""
    if not isinstance(raw, dict) or not raw.keys() <= set(UNITS):
        raise ValueError(f"Expected a resource object using only {', '.join(UNITS)}.")
    values = {unit: raw.get(unit, 0) for unit in UNITS}
    for unit, value in values.items():
        if type(value) is not int or value < 0:
            raise ValueError(f"{unit} must be a nonnegative integer.")
    if estimate and (not values["wall_seconds"] or not any(
            values[k] for k in ("cpu_seconds", "gpu_seconds", "api_calls"))):
        raise ValueError("Estimate positive wall_seconds and at least one of cpu_seconds, "
                         "gpu_seconds or api_calls.")
    return values


def add(*costs):
    """Sum resource vectors without allowing a negative entry to cancel a cost."""
    parts = [cost(raw) for raw in costs]
    return {unit: sum(part[unit] for part in parts) for unit in UNITS}


def rank(queue, remaining):
    """Rank against one budget snapshot. Recompute after each reservation.

    Divide 1,000 times the value points by one plus the largest fraction of
    any balance needed for both stages. A required exhausted resource gives
    zero. The ratings assess the question independently of result direction.
    """
    budget = cost(remaining)
    if not isinstance(queue, list):
        raise ValueError("Expected a list of experiments.")
    seen = set()
    rows = []
    for item in queue:
        key = item.get("id") if isinstance(item, dict) else None
        if not isinstance(key, str) or not key.strip() or key in seen:
            raise ValueError("Experiments need distinct nonempty string IDs.")
        seen.add(key)
        for field in ("impact", "information", "feasibility"):
            value = item.get(field)
            if type(value) is not int or not 1 <= value <= 5:
                raise ValueError(f"{key}: {field} must be an integer from 1 to 5.")
        purpose = item.get("purpose")
        if not isinstance(purpose, str) or purpose not in _BONUS:
            raise ValueError(f"{key}: expected a purpose in {', '.join(_BONUS)}.")
        estimates = []
        for stage in ("run", "verify"):
            try:
                estimates.append(cost(item.get(stage), estimate=True))
            except ValueError as exc:
                raise ValueError(f"{key} {stage}: {exc}") from exc
        reserve = add(*estimates)
        blocked = [unit for unit in UNITS if reserve[unit] > budget[unit]]
        if min(item["impact"], item["information"]) <= 1:
            blocked.append("low_value")
        points = 4 * (item["impact"] + item["information"]) + item["feasibility"] + _BONUS[purpose]
        # Floor only at the end. Ignoring unused resources avoids 0/0.
        score = min(1000 * points * budget[k] // (budget[k] + reserve[k])
                    for k in UNITS if reserve[k])
        rows.append(dict(id=key, score=score, blocked=blocked, reserve=reserve))
    # For equal priority prefer the lower total draw on remaining allowances.
    def ordering(row):
        pressure = sum(Fraction(row["reserve"][k], budget[k]) for k in UNITS if budget[k])
        return (bool(row["blocked"]), -row["score"], pressure, row["id"])

    return sorted(rows, key=ordering)
