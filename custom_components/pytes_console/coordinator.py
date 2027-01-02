"""Poll a Pytes console and report persistent module deviations."""

import asyncio
import logging
from dataclasses import asdict, dataclass
from datetime import UTC, datetime, timedelta
from time import perf_counter, time

from homeassistant.components import persistent_notification
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import device_registry
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .monitoring import (
    LEVELS,
    History,
    Recovery,
    cells,
    load_imbalance,
    poll_delay,
    stack_metrics,
    suspicious,
)
from .protocol import TIMEOUT_LIMITS, AdaptiveReader, Snapshot
from .summary import StackSummary, summarize

LOGGER = logging.getLogger(__name__)
CONFIRMATION_POLLS = 3


@dataclass(frozen=True)
class MonitorSnapshot:
    """Values and confirmed deviations from the same poll."""

    modules: Snapshot
    details_incomplete: bool
    summary: StackSummary
    deviations: dict[str, tuple[int, int]]
    metrics: dict
    cycle_id: int
    sample_time: str
    phase: str


class PytesCoordinator(DataUpdateCoordinator[MonitorSnapshot]):
    """Hold the learned communication settings and track confirmed deviations."""

    def __init__(
        self, hass: HomeAssistant, entry: ConfigEntry, reader: AdaptiveReader, interval: int,
        started: float,
    ) -> None:
        super().__init__(
            hass, LOGGER, config_entry=entry, name=entry.domain,
            update_interval=timedelta(seconds=interval), always_update=False,
        )
        self.reader = reader
        self.started = started
        self.setup_ms: float | None = None
        self.first_snapshot_ms: float | None = None
        self.first_complete_ms: float | None = None
        self.normal_interval = timedelta(seconds=interval)
        self._retry_pending = False
        self.entry = entry
        self._active: dict[str, tuple[int, int]] = {}
        self._pending: dict[str, tuple[tuple[int, int] | None, int]] = {}

        self.history = History()
        self.recovery = Recovery()
        self.quality = {}
        self.cached = None
        self.level = "ok"
        self.messages = []
        self._cycle = 0
        self._lock = asyncio.Lock()
        self._load_count = 0
        self._low = ()
        self._loaded = False
        self._closing = False
        self._running = None
        self._save_due = 0.0
        self.store = Store(hass, 1, f"{entry.domain}.{entry.entry_id}", private=True)

    def _stored_data(self):
        return {
            "endpoint": [self.reader.host, self.reader.port],
            "baseline": asdict(self.reader.baseline), "learned": asdict(self.reader.options),
            "cached": self.cached, "link": self.history.link, "daily": self.history.daily,
        }

    async def _restore(self):
        try:
            raw = await self.store.async_load()
            if not raw or raw.get("endpoint") != [self.reader.host, self.reader.port]:
                return
            if raw.get("baseline") == asdict(self.reader.baseline):
                self.reader.restore(raw.get("learned", {}))
            self.quality = self.history.restore(raw, time())
            cache = raw.get("cached")
            if isinstance(cache, dict) and isinstance(cache.get("timestamp"), str):
                stamp = datetime.fromisoformat(cache["timestamp"])
                if stamp.tzinfo and stamp.timestamp() <= time() and all(
                    type(cache.get(k)) in (int, float) for k in ("soc", "voltage", "power", "modules")
                ):
                    self.cached = cache
                    self.async_update_listeners()
        except (ValueError, TypeError, AttributeError, OSError, OverflowError, HomeAssistantError):
            LOGGER.warning("Discarding invalid Pytes monitor cache")
        finally:
            self._loaded = True

    async def stop(self, event):
        """Release the serial bridge on Home Assistant shutdown."""
        await self.close()

    async def close(self):
        if self._closing:
            return
        self._closing = True
        if self._running is not None:
            self._running.cancel()
        async with self._lock:
            self.reader.reset()
            if self._loaded:
                try:
                    await self.store.async_save(self._stored_data())
                except (HomeAssistantError, OSError):
                    LOGGER.warning("Could not save Pytes monitoring history")
            self.clear_notifications()

    def _snapshot(self, modules, phase, stamp):
        summary = summarize(modules)
        metrics = stack_metrics(modules, self.entry.options.get("reserve_soc", 10), summary.average_soh)
        return MonitorSnapshot(modules, phase != "complete", summary, self._active.copy(),
                               metrics, self._cycle, stamp, phase)

    async def _attempt(self, basic):
        self._cycle += 1
        start = perf_counter()
        stamp = datetime.now(UTC).isoformat()
        success = False

        def overview(modules):
            nonlocal stamp
            stamp = datetime.now(UTC).isoformat()
            if self.first_snapshot_ms is None:
                self.first_snapshot_ms = round((perf_counter() - self.started) * 1000, 2)
            # Never blank previously published details on a routine refresh.
            if self.data is None and self.reader.options.read_details and not basic:
                self.data = self._snapshot(modules, "overview", stamp)
                self.async_update_listeners()

        options = self.reader.options
        budget = options.connect_timeout + options.command_timeout + options.overview_timeout + 5
        if not basic and options.read_details:
            budget += options.detail_timeout
        try:
            async with asyncio.timeout(budget):
                result = await self.reader.read(overview, basic=basic)
            success = not result.details_incomplete and all(
                "voltage" in f and (basic or not options.read_details or cells(f))
                for f in result.modules.values()
            )
            if not success:
                self.reader.reset()
            return result.modules, stamp, success
        except (OSError, ValueError):
            self.reader.reset()
            raise
        finally:
            self.quality = self.history.record(time(), success, (perf_counter() - start) * 1000)

    async def _async_update_data(self) -> MonitorSnapshot:
        async with self._lock:
            if self._closing:
                raise UpdateFailed("Pytes monitor unloaded")
            try:
                if not self._loaded:
                    await self._restore()
                previous_options = self.reader.options
                try:
                    self._running = asyncio.create_task(self._poll())
                    return await self._running
                finally:
                    if not self._closing:
                        self._save_changes(previous_options)
            finally:
                self._running = None

    def _save_changes(self, previous_options):
        if previous_options != self.reader.options:
            if self.reader.options == self.reader.baseline:
                persistent_notification.async_dismiss(
                    self.hass, f"{self.entry.entry_id}_communication_tuning"
                )
            else:
                self._notify_optimization()
        if perf_counter() >= self._save_due or previous_options != self.reader.options:
            self.store.async_delay_save(self._stored_data, 5)
            self._save_due = perf_counter() + 60

    async def _poll(self):
        retry = self._retry_pending
        self._retry_pending = False
        self.update_interval = self.normal_interval
        basic = bool(self.recovery.basics)
        previous = self.data.modules if self.data and self.last_update_success else {}
        try:
            try:
                modules, stamp, success = await self._attempt(basic)
            except (OSError, ValueError):
                self._pending.clear()
                await asyncio.sleep(1)
                modules, stamp, success = await self._attempt(basic)
            issues = suspicious(modules, previous)
            if issues:
                # Reject a suspect frame. Never splice a repeat into the earlier data.
                self.reader.reset()
                modules, stamp, success = await self._attempt(basic)
                issues = suspicious(modules, previous)
        except (OSError, ValueError) as err:
            self._pending.clear()
            self._load_count = 0
            self.recovery.finish(False, self.reader.options.read_details)
            self._alerts("offline", set(), [], {})
            if not self.last_update_success:
                self.hass.loop.call_soon(self.async_update_listeners)
            raise UpdateFailed(str(err) or type(err).__name__) from err

        self.recovery.finish(success, self.reader.options.read_details)
        phase = "fallback" if basic else "complete" if success else "partial"
        mismatches = {module for module, key in issues if key == "sum"}
        if mismatches:
            phase = "partial"
        if phase == "complete" and self.first_complete_ms is None:
            self.first_complete_ms = round((perf_counter() - self.started) * 1000, 2)
        self._check_deviations(summarize(modules))
        low = load_imbalance(modules)
        self._load_count = self._load_count + 1 if low and low == self._low else int(bool(low))
        self._low = low
        findings = self.history.observe(time(), {
            n: values for n, values in modules.items() if n not in mismatches
        })
        self._alerts(phase, issues, findings, modules)
        snapshot = self._snapshot(modules, phase, stamp)
        power = snapshot.metrics.get("total_power")
        if (not mismatches and power is not None and snapshot.summary.average_soc is not None
                and snapshot.summary.average_voltage is not None):
            self.cached = {"timestamp": stamp, "soc": snapshot.summary.average_soc,
                           "voltage": snapshot.summary.average_voltage, "power": power,
                           "modules": len(modules)}
        delay = poll_delay(self.entry.options, power)
        if not success and not retry and not self.recovery.basics:
            self._retry_pending = True
            delay = 5
        self.update_interval = timedelta(seconds=delay)
        return snapshot

    def _alerts(self, phase, issues, findings, modules):
        german = self.hass.config.language.startswith("de")
        def tr(de, en):
            return de if german else en

        events = []
        if phase == "offline":
            events.append((3 if self.recovery.failures >= 3 else 2,
                           tr("Kommunikation unterbrochen", "Communication lost")))
        elif phase == "fallback":
            events.append((2, tr("Notbetrieb · nur Übersicht", "Fallback · overview only")))
        elif phase == "partial":
            events.append((1, tr("Unvollständige Messung", "Incomplete reading")))
        for module, values in sorted(modules.items()):
            if str(values.get("status", "")).lower() == "syserror":
                events.append((3, f"M{module} · " + tr("BMS-Systemfehler", "BMS system error")))
        labels = {"sum": tr("Zellsumme weicht ab", "Cell sum mismatch"),
                  "voltage": tr("Spannungssprung", "Voltage jump"),
                  "temperature": tr("Temperatursprung", "Temperature jump"),
                  "soc": tr("SOC-Sprung", "SOC jump")}
        for module, key in sorted(issues):
            events.append((2 if key == "sum" else 1, f"M{module} · {labels[key]}"))
        for key, (low, high) in sorted(self._active.items()):
            events.append((2, f"{tr('Modulabweichung', 'Module deviation')} · {key} · M{low}/M{high}"))
        if self._load_count >= CONFIRMATION_POLLS:
            events.append((2, tr("Geringer Lastanteil", "Low load share") + " · " +
                           ", ".join(f"M{n}" for n in self._low)))
        if findings:
            events.append((2, tr("Auffällige Zellen", "Persistent cell deviations") +
                           " · " + ", ".join(findings)))
        level = LEVELS[max((n for n, _ in events), default=0)]
        messages = [message for _, message in events]
        if (level, messages) == (self.level, self.messages):
            return
        self.level, self.messages = level, messages
        notification_id = f"{self.entry.entry_id}_monitor"
        if not messages:
            persistent_notification.async_dismiss(self.hass, notification_id)
            return
        titles = ["OK", "Info", tr("Warnung", "Warning"), tr("Kritisch", "Critical")]
        self._notify(titles[LEVELS.index(level)], "\n".join(f"- {m}" for m in messages), notification_id)

    def _check_deviations(self, summary: StackSummary) -> None:
        for key in set(self._pending) - summary.compared:
            self._pending.pop(key)
        for key in sorted(summary.compared):
            observed = summary.deviations.get(key)
            if observed == self._active.get(key):
                self._pending.pop(key, None)
                continue
            candidate, count = self._pending.get(key, (None, 0))
            count = count + 1 if candidate == observed else 1
            if count < CONFIRMATION_POLLS:
                self._pending[key] = (observed, count)
                continue
            self._pending.pop(key, None)
            if observed is None:
                self._active.pop(key, None)
            else:
                self._active[key] = observed

    def _notify_optimization(self) -> None:
        options = self.reader.options
        german = self.hass.config.language.startswith("de")
        labels = (
            ("TCP-Verbindung", "Modulliste", "Detailbefehl", "Detailabfragen gesamt")
            if german else ("TCP connection", "Module list", "Detail command", "All detail queries")
        )
        lines = [
            f"- {label} · {getattr(options, key):.2f} s"
            for key, label in zip(TIMEOUT_LIMITS, labels, strict=True)
        ]
        title = (
            "Kommunikation automatisch angepasst" if german else "Communication adjusted automatically"
        )
        self._notify(title, "\n".join(lines), f"{self.entry.entry_id}_communication_tuning")

    def clear_notifications(self) -> None:
        """Clear messages tied to this instance's observations and learned settings."""
        for suffix in ("module_deviations", "communication_tuning", "monitor"):
            persistent_notification.async_dismiss(self.hass, f"{self.entry.entry_id}_{suffix}")

    def _notify(self, title: str, message: str, notification_id: str) -> None:
        device = device_registry.async_get(self.hass).async_get_device(
            identifiers={(self.entry.domain, f"{self.entry.entry_id}_console")}
        )
        if device is not None:
            message += f"\n\n[{self.entry.title}](/config/devices/device/{device.id})"
        persistent_notification.async_create(
            self.hass, message, title=f"{self.entry.title} · {title}", notification_id=notification_id
        )
