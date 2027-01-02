"""Read battery telemetry from a Pytes serial console."""

from collections.abc import Mapping
from dataclasses import asdict
from pathlib import Path
from time import perf_counter
from typing import Any

from homeassistant.components.frontend import add_extra_js_url
from homeassistant.components.http import StaticPathConfig
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_HOST, CONF_PORT, EVENT_HOMEASSISTANT_STOP, Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.storage import Store
from homeassistant.helpers.typing import ConfigType
from homeassistant.loader import async_get_integration

from .coordinator import PytesCoordinator
from .protocol import DEFAULT_READ_OPTIONS, AdaptiveReader, ReadOptions

DOMAIN = "pytes_console"
PLATFORMS = [Platform.SENSOR, Platform.BUTTON]

CONF_SCAN_INTERVAL = "scan_interval"
DEFAULT_SCAN_INTERVAL = 30
READ_DEFAULTS = asdict(DEFAULT_READ_OPTIONS)

type PytesConfigEntry = ConfigEntry[PytesCoordinator]


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Serve the bundled dashboard card once for all console entries."""
    if "frontend" in hass.config.components:
        integration = await async_get_integration(hass, DOMAIN)
        card = "pytes-battery-card.js"
        url = f"/{DOMAIN}/{card}"
        path = Path(__file__).parent / "www" / card
        await hass.http.async_register_static_paths([StaticPathConfig(url, str(path), True)])
        add_extra_js_url(hass, f"{url}?v={integration.version}")
    return True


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
    """Set up diagnostics and start the first poll in the background."""
    started = perf_counter()
    host = entry.data[CONF_HOST]
    port = entry.data[CONF_PORT]
    reader = AdaptiveReader(
        host, port, get_read_options(entry.options), keep_alive=entry.options.get("keep_alive", False)
    )
    scan_interval = entry.options.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL)

    coordinator = PytesCoordinator(hass, entry, reader, scan_interval, started)
    entry.runtime_data = coordinator
    first_poll = entry.async_create_background_task(
        hass, coordinator.async_refresh(), name="Pytes initial poll"
    )
    entry.async_on_unload(first_poll.cancel)
    try:
        await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    except BaseException:
        first_poll.cancel()
        await coordinator.close()
        raise
    entry.async_on_unload(hass.bus.async_listen_once(EVENT_HOMEASSISTANT_STOP, coordinator.stop))
    coordinator.setup_ms = round((perf_counter() - started) * 1000, 2)
    if first_poll.done():
        coordinator.async_update_listeners()
    return True


async def async_unload_entry(hass: HomeAssistant, entry: PytesConfigEntry) -> bool:
    """Unload the entities and their polling listeners."""
    if not await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        return False
    await entry.runtime_data.close()
    return True


async def async_remove_entry(hass: HomeAssistant, entry: PytesConfigEntry) -> None:
    """Remove private monitoring history when the console is deleted."""
    await Store(hass, 1, f"{DOMAIN}.{entry.entry_id}", private=True).async_remove()
