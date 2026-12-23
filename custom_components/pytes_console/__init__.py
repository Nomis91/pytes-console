"""Read battery telemetry from a Pytes serial console."""

import logging
from datetime import timedelta

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_HOST, CONF_PORT, Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .protocol import read_battery

DOMAIN = "pytes_console"
PLATFORMS = [Platform.SENSOR, Platform.BUTTON]
LOGGER = logging.getLogger(__name__)

type BatteryData = dict[int, dict[str, int | float | str]]
type PytesConfigEntry = ConfigEntry[DataUpdateCoordinator[BatteryData]]


async def async_setup_entry(hass: HomeAssistant, entry: PytesConfigEntry) -> bool:
    """Fetch the first snapshot before setting up entities."""
    host = entry.data[CONF_HOST]
    port = entry.data[CONF_PORT]

    async def async_read() -> BatteryData:
        """Read the full module list and telemetry, including new arrivals."""
        try:
            return await read_battery(host, port)
        except (OSError, ValueError) as err:
            message = str(err) or type(err).__name__
            raise UpdateFailed(f"Pytes console at {host}:{port}: {message}") from err

    coordinator = DataUpdateCoordinator(
        hass,
        LOGGER,
        config_entry=entry,
        name=DOMAIN,
        update_interval=timedelta(seconds=30),
        update_method=async_read,
        always_update=False,
    )
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: PytesConfigEntry) -> bool:
    """Unload the entities and their polling listeners."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
