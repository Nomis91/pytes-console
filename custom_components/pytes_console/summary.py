"""Summarize comparable readings from the modules reported by the master."""

from collections.abc import Mapping
from dataclasses import dataclass
from math import isclose, isfinite
from statistics import mean
from typing import Final

DEVIATION_THRESHOLDS: Final = {"voltage": 0.5, "soc": 10.0, "soh": 10.0}
IDLE_CURRENT: Final = 0.1


@dataclass(frozen=True)
class StackSummary:
    """Mean values and deviations for the current snapshot."""

    average_voltage: float | None
    average_soc: float | None
    average_soh: float | None
    charge_status: str | None
    deviations: dict[str, tuple[int, int]]
    compared: frozenset[str]


def _read_number(fields: Mapping[str, int | float | str], key: str) -> float | None:
    value = fields.get(key)
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not isfinite(value):
        return None
    if key in {"soc", "soh"} and not 0 <= value <= 100:
        return None
    if key == "voltage" and value <= 0:
        return None
    return float(value)


def _read_soh(fields: Mapping[str, int | float | str]) -> float | None:
    soh = _read_number(fields, "soh")
    if soh is not None:
        return soh

    actual = _read_number(fields, "capacity_actual")
    nominal = _read_number(fields, "capacity_nominal")
    if actual is None or nominal is None or actual <= 0 or nominal <= 0:
        return None
    # A measured capacity above nominal is possible for a new module.
    return 100.0 if actual >= nominal else 100 * (actual / nominal)


def summarize(modules: Mapping[int, Mapping[str, int | float | str]]) -> StackSummary:
    """Calculate each metric only when all reported modules provide that reading."""
    averages: dict[str, float] = {}
    deviations: dict[str, tuple[int, int]] = {}
    compared: set[str] = set()

    for key in (*DEVIATION_THRESHOLDS, "current"):
        readings: dict[int, float] = {}
        for module, fields in modules.items():
            value = _read_soh(fields) if key == "soh" else _read_number(fields, key)
            if value is not None:
                readings[module] = value
        if not readings or len(readings) != len(modules):
            continue

        averages[key] = mean(readings.values())
        if key == "current" or len(readings) < 2:
            continue

        compared.add(key)
        lowest = min(readings, key=readings.__getitem__)
        highest = max(readings, key=readings.__getitem__)
        spread = readings[highest] - readings[lowest]
        threshold = DEVIATION_THRESHOLDS[key]
        if spread >= threshold or isclose(spread, threshold, abs_tol=1e-9, rel_tol=0):
            deviations[key] = (lowest, highest)

    current = averages.get("current")
    status = None
    if current is not None:
        if current > IDLE_CURRENT:
            status = "charging"
        elif current < -IDLE_CURRENT:
            status = "discharging"
        else:
            status = "idle"

    return StackSummary(
        average_voltage=averages.get("voltage"),
        average_soc=averages.get("soc"),
        average_soh=averages.get("soh"),
        charge_status=status,
        deviations=deviations,
        compared=frozenset(compared),
    )
