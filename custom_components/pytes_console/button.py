"""Expose a manual module search for each Pytes console."""

from homeassistant.components.button import ButtonEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import DOMAIN, PytesConfigEntry


async def async_setup_entry(
    hass: HomeAssistant,
    entry: PytesConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Add the search button for this console."""
    async_add_entities([PytesModuleSearchButton(entry)])


class PytesModuleSearchButton(ButtonEntity):
    """Refresh the module list on demand."""

    _attr_has_entity_name = True
    _attr_entity_category = EntityCategory.CONFIG
    _attr_translation_key = "scan_modules"

    def __init__(self, entry: PytesConfigEntry) -> None:
        self._coordinator = entry.runtime_data
        self._attr_unique_id = f"{entry.entry_id}_scan_modules"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, f"{entry.entry_id}_console")},
            name=entry.title,
        )

    async def async_press(self) -> None:
        """Wait for a fresh poll so the search can report a failed read."""
        await self._coordinator.async_refresh()
        if not self._coordinator.last_update_success:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="module_scan_failed",
            )
