"""Read battery telemetry from a Pytes serial console."""

from collections.abc import Mapping
from dataclasses import asdict
from pathlib import Path
from typing import Any

from homeassistant.components.frontend import add_extra_js_url
from homeassistant.components.http import StaticPathConfig
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_HOST, CONF_PORT, Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceInfo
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
    """Fetch the first snapshot before setting up entities."""
    host = entry.data[CONF_HOST]
    port = entry.data[CONF_PORT]
    reader = AdaptiveReader(host, port, get_read_options(entry.options))
    scan_interval = entry.options.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL)

    coordinator = PytesCoordinator(hass, entry, reader, scan_interval)
    # The console diagnostics must load even if the gateway is down at startup.
    await coordinator.async_refresh()
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: PytesConfigEntry) -> bool:
    """Unload the entities and their polling listeners."""
    if not await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        return False
    entry.runtime_data.clear_notifications()
    return True
