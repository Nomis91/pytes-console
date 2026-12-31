"""Expose the live values returned by each Pytes module."""

import re
from dataclasses import dataclass
from typing import ClassVar, Final

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.const import (
    PERCENTAGE,
    EntityCategory,
    UnitOfElectricCurrent,
    UnitOfElectricPotential,
    UnitOfPower,
    UnitOfTemperature,
    UnitOfTime,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from . import DOMAIN, PytesConfigEntry, console_device_info


@dataclass(frozen=True)
class Reading:
    """Display name and Home Assistant metadata for a measurement."""

    name: str
    unit: str | None = None
    device_class: SensorDeviceClass | None = None
    state_class: SensorStateClass | None = None


MEASUREMENT = SensorStateClass.MEASUREMENT
VOLTAGE = UnitOfElectricPotential.VOLT
CELSIUS = UnitOfTemperature.CELSIUS
READINGS: Final = {
    "voltage": Reading("Spannung", VOLTAGE, SensorDeviceClass.VOLTAGE, MEASUREMENT),
    "current": Reading("Strom", UnitOfElectricCurrent.AMPERE, SensorDeviceClass.CURRENT, MEASUREMENT),
    "power": Reading("Leistung", UnitOfPower.WATT, SensorDeviceClass.POWER, MEASUREMENT),
    "temperature": Reading("Temperatur", CELSIUS, SensorDeviceClass.TEMPERATURE, MEASUREMENT),
    "temperature_min": Reading("Minimale Zelltemperatur", CELSIUS, SensorDeviceClass.TEMPERATURE, MEASUREMENT),
    "temperature_max": Reading("Maximale Zelltemperatur", CELSIUS, SensorDeviceClass.TEMPERATURE, MEASUREMENT),
    "cell_voltage_min": Reading("Minimale Zellspannung", VOLTAGE, SensorDeviceClass.VOLTAGE, MEASUREMENT),
    "cell_voltage_max": Reading("Maximale Zellspannung", VOLTAGE, SensorDeviceClass.VOLTAGE, MEASUREMENT),
    "soc": Reading("Ladezustand", PERCENTAGE, SensorDeviceClass.BATTERY, MEASUREMENT),
    "soh": Reading("Batteriegesundheit", PERCENTAGE, state_class=MEASUREMENT),
    "charge_remaining": Reading("Restkapazität", "Ah", state_class=MEASUREMENT),
    "capacity_nominal": Reading("Nennkapazität", "Ah"),
    "capacity_actual": Reading("Gemessene Kapazität", "Ah"),
    "voltage_limit": Reading("Spannungsgrenze", VOLTAGE, SensorDeviceClass.VOLTAGE),
    "voltage_soc": Reading("SOC-Spannung laut BMS", VOLTAGE, SensorDeviceClass.VOLTAGE, MEASUREMENT),
    "status": Reading("Betriebszustand"),
    "temperature_status": Reading("Temperaturstatus"),
    "voltage_status": Reading("Spannungsstatus"),
    "current_status": Reading("Stromstatus"),
    "battery_voltage_status": Reading("Batteriespannungsstatus"),
    "battery_temperature_status": Reading("Batterietemperaturstatus"),
    "serial_number": Reading("Seriennummer"),
    "model": Reading("Modellkennung"),
    "firmware_version": Reading("Firmwareversion"),
    "charge_count": Reading("Ladezyklen"),
    "charge_total": Reading("Ladung gesamt", "Ah"),
    "discharge_total": Reading("Entladung gesamt", "Ah"),
    "discharge_duration": Reading("Entladedauer", UnitOfTime.SECONDS, SensorDeviceClass.DURATION),
    "charge_status": Reading("Ladestatus"),
    "battery_status": Reading("Batteriestatus"),
    "charge_mos_status": Reading("Lade-MOSFET-Status"),
    "discharge_mos_status": Reading("Entlade-MOSFET-Status"),
    "heater_status": Reading("Heizungsstatus"),
    "battery_events": Reading("Batterieereignisse"),
    "power_events": Reading("Leistungsereignisse"),
    "system_fault": Reading("Systemfehler"),
    "extended_status": Reading("Erweiterter Batteriestatus"),
    "work_status_code": Reading("Betriebsstatuscode"),
}
CELL_KEY = re.compile(r"cell_(\d{2})_(.+)")


def describe(key: str) -> Reading:
    """Apply the same units to cell and module readings."""
    cell = CELL_KEY.fullmatch(key)
    if cell is None:
        return READINGS.get(key, Reading(key.replace("_", " ").capitalize()))
    index, field = cell.groups()
    reading = READINGS.get(field, Reading(field.replace("_", " ").capitalize()))
    return Reading(
        f"Zelle {index} {reading.name}",
        reading.unit,
        reading.device_class,
        reading.state_class,
    )


async def async_setup_entry(
    hass: HomeAssistant,
    entry: PytesConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Add entities for available fields and discover later arrivals."""
    coordinator = entry.runtime_data
    known: set[tuple[int, str]] = set()
    async_add_entities([
        PytesCommunicationStatus(entry),
        PytesModuleCount(entry),
        PytesStackSensor(entry, "average_voltage", VOLTAGE, SensorDeviceClass.VOLTAGE),
        PytesStackSensor(entry, "average_soc", PERCENTAGE, SensorDeviceClass.BATTERY),
        PytesStackSensor(entry, "average_soh", PERCENTAGE),
        PytesStackSensor(entry, "charge_status"),
        PytesDeviationStatus(entry),
    ])

    @callback
    def async_discover() -> None:
        if not coordinator.last_update_success or coordinator.data is None:
            return
        fresh = [
            (module, key)
            for module, values in coordinator.data.modules.items()
            for key in values
            if (module, key) not in known
        ]
        if fresh:
            known.update(fresh)
            async_add_entities(PytesSensor(entry, module, key) for module, key in fresh)

    async_discover()
    entry.async_on_unload(coordinator.async_add_listener(async_discover))


class PytesConsoleSensor(CoordinatorEntity, SensorEntity):
    """A diagnostic sensor shared by the modules of a console."""

    _attr_has_entity_name = True
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, entry: PytesConfigEntry) -> None:
        super().__init__(entry.runtime_data)
        self._attr_unique_id = f"{entry.entry_id}_{self._attr_translation_key}"
        self._attr_device_info = console_device_info(entry)


class PytesCommunicationStatus(PytesConsoleSensor):
    """Distinguish a failed poll from incomplete module readings."""

    _attr_translation_key = "communication_status"
    _attr_unrecorded_attributes = frozenset({"setup_ms", "first_snapshot_ms", "first_complete_ms"})

    @property
    def extra_state_attributes(self) -> dict[str, float | None]:
        """Show integration setup and first valid data latency separately."""
        return {
            "setup_ms": self.coordinator.setup_ms,
            "first_snapshot_ms": self.coordinator.first_snapshot_ms,
            "first_complete_ms": self.coordinator.first_complete_ms,
        }
    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options: ClassVar[list[str]] = ["connected", "degraded", "disconnected"]

    @property
    def available(self) -> bool:
        """Keep the explicit disconnection state visible while polling fails."""
        return True

    @property
    def native_value(self) -> str:
        """Report the state of the most recent poll."""
        snapshot = self.coordinator.data
        if not self.coordinator.last_update_success or snapshot is None:
            return "disconnected"
        if snapshot.details_incomplete or any(
            "voltage" not in values for values in snapshot.modules.values()
        ):
            return "degraded"
        return "connected"


class PytesModuleCount(PytesConsoleSensor):
    """Count the modules that the master reports in its latest list."""

    _attr_translation_key = "module_count"

    @property
    def native_value(self) -> int | None:
        """Return the number of known modules once the first list has arrived."""
        snapshot = self.coordinator.data
        return None if snapshot is None else len(snapshot.modules)


class PytesStackSensor(PytesConsoleSensor):
    """Publish a value calculated across the modules on the console device."""

    _attr_entity_category = None

    def __init__(
        self, entry: PytesConfigEntry, key: str, unit: str | None = None,
        device_class: SensorDeviceClass | None = None,
    ) -> None:
        self._attr_translation_key = key
        super().__init__(entry)
        if unit is None:
            self._attr_device_class = SensorDeviceClass.ENUM
            self._attr_options = ["charging", "discharging", "idle"]
        else:
            self._attr_device_class = device_class
            self._attr_native_unit_of_measurement = unit
            self._attr_state_class = SensorStateClass.MEASUREMENT
            self._attr_suggested_display_precision = 2 if unit == VOLTAGE else 1

    @property
    def native_value(self) -> float | str | None:
        """Return the mean or charge direction when the relevant readings exist."""
        snapshot = self.coordinator.data
        return None if snapshot is None else getattr(snapshot.summary, self._attr_translation_key)


class PytesDeviationStatus(PytesConsoleSensor):
    """Expose confirmed deviations and the module pairs involved."""

    _attr_translation_key = "module_deviations"
    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options: ClassVar[list[str]] = ["normal", "deviation", "insufficient_data"]

    @property
    def native_value(self) -> str:
        snapshot = self.coordinator.data
        if snapshot is None:
            return "insufficient_data"
        if snapshot.deviations:
            return "deviation"
        return "normal" if snapshot.summary.compared else "insufficient_data"

    @property
    def extra_state_attributes(self) -> dict[str, list[int] | list[str]]:
        snapshot = self.coordinator.data
        if snapshot is None:
            return {}
        return {
            "compared": sorted(snapshot.summary.compared),
            **{key: list(pair) for key, pair in snapshot.deviations.items()},
        }


class PytesSensor(CoordinatorEntity, SensorEntity):
    """A read-only value of a module or one of its cells."""

    _attr_has_entity_name = True

    def __init__(self, entry: PytesConfigEntry, module: int, key: str) -> None:
        super().__init__(entry.runtime_data, context=(module, key))
        reading = describe(key)
        self.module = module
        self.key = key
        self._attr_unique_id = f"{entry.entry_id}_{module}_{key}"
        self._attr_name = reading.name
        self._attr_native_unit_of_measurement = reading.unit
        self._attr_device_class = reading.device_class
        self._attr_state_class = reading.state_class
        if key in {"cell_voltage_min", "cell_voltage_max"} or re.fullmatch(
            r"cell_\d{2}_voltage", key
        ):
            self._attr_suggested_display_precision = 3
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, f"{entry.entry_id}_{module}")},
            manufacturer="Pytes",
            name=f"Pytes Modul {module}",
        )

    @property
    def available(self) -> bool:
        """A missing field is unavailable until it next appears."""
        return super().available and self.native_value is not None

    @property
    def native_value(self) -> int | float | str | None:
        """Return the most recent value for the field."""
        snapshot = self.coordinator.data
        return None if snapshot is None else snapshot.modules.get(self.module, {}).get(self.key)
