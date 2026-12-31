"""Poll a Pytes console and report persistent module deviations."""

import asyncio
import logging
from dataclasses import dataclass
from datetime import timedelta
from time import perf_counter

from homeassistant.components import persistent_notification
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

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

    async def _async_update_data(self) -> MonitorSnapshot:
        retry = self._retry_pending
        self._retry_pending = False
        self.update_interval = self.normal_interval
        previous_options = self.reader.options
        try:
            try:
                snapshot = await self.reader.read()
            except (OSError, ValueError):
                self._pending.clear()
                # The previous session has closed. Give late serial replies time to drain.
                await asyncio.sleep(1)
                snapshot = await self.reader.read()
        except (OSError, ValueError) as err:
            self._pending.clear()
            message = str(err) or type(err).__name__
            raise UpdateFailed(
                f"Pytes console at {self.reader.host}:{self.reader.port}: {message}"
            ) from err
        finally:
            increased = any(
                getattr(self.reader.options, key) > getattr(previous_options, key)
                for key in TIMEOUT_LIMITS
            )
            if increased:
                self._notify_optimization()

        if self.first_snapshot_ms is None:
            self.first_snapshot_ms = round((perf_counter() - self.started) * 1000, 2)
        if snapshot.details_incomplete and not retry:
            # Reconnect once soon, keeping the partial poll visible in the meantime.
            self._retry_pending = True
            self.update_interval = timedelta(seconds=5)
        if self.first_complete_ms is None and not snapshot.details_incomplete:
            self.first_complete_ms = round((perf_counter() - self.started) * 1000, 2)
        summary = summarize(snapshot.modules)
        self._check_deviations(summary)
        return MonitorSnapshot(
            snapshot.modules, snapshot.details_incomplete, summary, self._active.copy()
        )

    def _check_deviations(self, summary: StackSummary) -> None:
        previous = self._active.copy()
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

        if self._active == previous:
            return
        notification_id = f"{self.entry.entry_id}_module_deviations"
        if not self._active:
            persistent_notification.async_dismiss(self.hass, notification_id)
            return
        german = self.hass.config.language.startswith("de")
        labels = {
            "voltage": "Batteriespannung" if german else "Battery voltage",
            "soc": "SOC",
            "soh": "SOH",
        }
        lines = [
            f"- {labels[key]} · " + (
                f"Module {low} und {high}" if german else f"Modules {low} and {high}"
            )
            for key, (low, high) in sorted(self._active.items())
        ]
        title = "Modulabweichungen" if german else "Module deviations"
        self._notify(title, "\n".join(lines), notification_id)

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
        for suffix in ("module_deviations", "communication_tuning"):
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
