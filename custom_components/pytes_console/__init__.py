"""Read battery telemetry from a Pytes serial console."""

import logging
from collections.abc import Mapping
from dataclasses import asdict
from datetime import timedelta
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_HOST, CONF_PORT, Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .protocol import DEFAULT_READ_OPTIONS, BatterySnapshot, ReadOptions, read_battery

DOMAIN = "pytes_console"
PLATFORMS = [Platform.SENSOR, Platform.BUTTON]
LOGGER = logging.getLogger(__name__)

CONF_SCAN_INTERVAL = "scan_interval"
DEFAULT_SCAN_INTERVAL = 30
READ_DEFAULTS = asdict(DEFAULT_READ_OPTIONS)

type PytesConfigEntry = ConfigEntry[DataUpdateCoordinator[BatterySnapshot]]


def get_read_options(options: Mapping[str, Any]) -> ReadOptions:
    """Use protocol defaults for option keys absent from existing entries."""
    return ReadOptions(**{
        key: options.get(key, default) for key, default in READ_DEFAULTS.items()
    })


def console_device_info(entry: PytesConfigEntry) -> DeviceInfo:
    """Identify the shared console device for controls and diagnostics."""
    return DeviceInfo(
        identifiers={(DOMAIN, f"{entry.entry_id}_console")},
        name=entry.title,
    )


async def async_setup_entry(hass: HomeAssistant, entry: PytesConfigEntry) -> bool:
    """Fetch the first snapshot before setting up entities."""
    host = entry.data[CONF_HOST]
    port = entry.data[CONF_PORT]
    read_options = get_read_options(entry.options)
    scan_interval = entry.options.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL)

    async def async_read() -> BatterySnapshot:
        """Read the full module list and telemetry, including new arrivals."""
        try:
            return await read_battery(host, port, options=read_options)
        except (OSError, ValueError) as err:
            message = str(err) or type(err).__name__
            raise UpdateFailed(f"Pytes console at {host}:{port}: {message}") from err

    coordinator = DataUpdateCoordinator(
        hass,
        LOGGER,
        config_entry=entry,
        name=DOMAIN,
        update_interval=timedelta(seconds=scan_interval),
        update_method=async_read,
        always_update=False,
    )
    # The console diagnostics must load even if the gateway is down at startup.
    await coordinator.async_refresh()
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: PytesConfigEntry) -> bool:
    """Unload the entities and their polling listeners."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
