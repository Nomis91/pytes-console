"""Derived readings and bounded, JSON-compatible history for the Pytes monitor."""

from dataclasses import dataclass
from statistics import median

CELLS = tuple(f"cell_{index:02}_voltage" for index in range(1, 17))
JUMPS = {"voltage": 1.0, "temperature": 5.0, "soc": 5.0}
LEVELS = ("ok", "info", "warning", "critical")


def cells(fields):
    """Only compare complete 16S sets."""
    if all(key in fields for key in CELLS):
        return [fields[key] for key in CELLS]
    return []


def suspicious(modules, previous):
    """Identify observations needing an independent second read."""
    issues = set()
    for module, fields in modules.items():
        before = previous.get(module, {})
        if (fields.get("serial_number") and before.get("serial_number")
                and fields["serial_number"] != before["serial_number"]):
            before = {}  # A replacement at this address has no comparable prior reading.
        for key, threshold in JUMPS.items():
            if key in fields and key in before and abs(fields[key] - before[key]) >= threshold:
                issues.add((module, key))
        volts = cells(fields)
        if volts and "voltage" in fields and round(abs(sum(volts) - fields["voltage"]) * 1000) > 100:
            issues.add((module, "sum"))
    return issues


def load_imbalance(modules):
    """Ignore small loads and distinguish unequal sharing from missing readings."""
    if len(modules) < 2 or any("current" not in f for f in modules.values()):
        return None
    currents = {n: f["current"] for n, f in modules.items()}
    avg = sum(currents.values()) / len(currents)
    if abs(avg) < 2:
        return ()
    return tuple(sorted(n for n, value in currents.items() if value / avg < 0.5))


def stack_metrics(modules, reserve, soh):
    """Power is summed per pack. Energy is a DC estimate at the measured voltage."""
    result = {}
    if not modules:
        return result
    fields = list(modules.values())
    if all("current" in f for f in fields):
        result["total_current"] = round(sum(f["current"] for f in fields), 3)
    if all("power" in f for f in fields):
        result["total_power"] = round(sum(f["power"] for f in fields), 3)
    if all("soc" in f and "voltage" in f and
           (f.get("capacity_actual", 0) > 0 or f.get("capacity_nominal", 0) > 0)
           for f in fields):
        usable = free = 0.0
        for f in fields:
            capacity = f.get("capacity_actual", 0)
            if capacity <= 0:
                capacity = f["capacity_nominal"]
            wh = capacity * f["voltage"]
            usable += wh * max(f["soc"] - reserve, 0) / 100
            free += wh * (100 - f["soc"]) / 100
        result.update(usable_energy=round(usable / 1000, 3), free_energy=round(free / 1000, 3))
        power = result.get("total_power", 0)
        if abs(power) >= 50:
            result["time_to_limit"] = round(60 * (free if power > 0 else usable) / abs(power), 1)
    if soh is not None and not suspicious(modules, {}) and all(cells(f) and "temperature" in f and "current" in f
                               and "soc" in f and "voltage" in f for f in fields):
        spread = max((max(v) - min(v)) * 1000 for v in map(cells, fields))
        temps = [f["temperature"] for f in fields]
        soc = [f["soc"] for f in fields]
        penalties = {
            "cell_spread": round(min(25, max(0, spread - 20) / 2), 1),
            "temperature_spread": round(min(15, max(0, max(temps) - min(temps) - 5)), 1),
            "soc_spread": round(min(15, max(0, max(soc) - min(soc) - 3)), 1),
            "uneven_load": 10 if load_imbalance(modules) else 0,
        }
        result["health_score"] = round(max(0, soh - sum(penalties.values())), 1)
        result["health_details"] = {"base_soh": round(soh, 2), **penalties}
    return result


def poll_delay(options, watts):
    normal = options.get("scan_interval", 30)
    if not options.get("adaptive_polling", False) or watts is None:
        return normal
    if abs(watts) >= options.get("active_power", 500):
        return min(normal, options.get("active_interval", 10))
    if abs(watts) < 50:
        return max(normal, options.get("idle_interval", 60))
    return normal


class History:
    """Minute buckets for communication and daily per-cell observations."""

    def __init__(self):
        self.link = {}
        self.daily = {}

    def record(self, now, success, elapsed):
        minute = int(now // 60)
        key = str(minute)
        count, errors, duration, longest = self.link.get(key, [0, 0, 0, 0])
        self.link[key] = [count + 1, errors + int(not success), duration + elapsed,
                          max(longest, elapsed)]
        return self.quality(now)

    def quality(self, now):
        minute = int(now // 60)
        self.link = {k: v for k, v in self.link.items() if minute - 1440 < int(k) <= minute}
        if not self.link:
            return {}
        counts, errors, times, maxima = zip(*self.link.values(), strict=True)
        total = sum(counts)
        return {"link_quality": round(100 * (total - sum(errors)) / total, 2),
                "attempts": total, "errors": sum(errors),
                "mean_ms": round(sum(times) / total, 1), "max_ms": round(max(maxima), 1)}

    def observe(self, now, modules):
        day = int(now // 86400)
        self.daily = {k: v for k, v in self.daily.items() if day - 7 < int(k) <= day}
        today = self.daily.setdefault(str(day), {})
        findings = []
        for module, fields in modules.items():
            volts = cells(fields)
            if not volts:
                continue
            identity = str(module) + "/" + str(fields.get("serial_number", ""))
            center = median(volts)
            row = today.setdefault(identity, [0] * 17)
            row[0] += 1
            for index, value in enumerate(volts, 1):
                row[index] += int(round(abs(value - center) * 1000, 3) >= 30)
                days = sum(1 for data in self.daily.values() if identity in data
                           and data[identity][0] >= 5
                           and data[identity][index] * 2 >= data[identity][0])
                if days >= 2:
                    findings.append(f"M{module} · Z{index:02} ({days} d)")
        return findings

    def restore(self, raw, now):
        """Discard malformed or out-of-window buckets before using a cache."""
        def valid(row, length):
            return isinstance(row, list) and len(row) == length and all(
                type(x) in (float, int) and 0 <= x < 1e15 for x in row) and row[0] > 0

        self.link = {k: row for k, row in raw.get("link", {}).items()
                     if k.isdecimal() and len(k) <= 10 and valid(row, 4) and row[1] <= row[0]}
        self.daily = {k: {name: row for name, row in data.items() if valid(row, 17)}
                      for k, data in raw.get("daily", {}).items()
                      if k.isdecimal() and len(k) <= 10 and isinstance(data, dict)
                      and now // 86400 - 7 < int(k) <= now // 86400}
        return self.quality(now)


@dataclass
class Recovery:
    """Back off after repeated failures and probe details after two good basics."""

    failures: int = 0
    basics: int = 0

    def finish(self, success, enabled):
        if not success:
            self.failures += 1
            if enabled and self.failures >= 3:
                self.basics = 2
        elif self.basics:
            self.basics -= 1
        else:
            self.failures = 0
