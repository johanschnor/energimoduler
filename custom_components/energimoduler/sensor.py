"""Sensorer til automatiseringer: de samme tal, som kortene viser."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import PERCENTAGE
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from homeassistant.util import dt as dt_util

from .beregn import bedste_time, laes_utc, time_nu
from .const import DOMAIN, KILDE
from .coordinator import EnergiCoordinator, EnergimodulerEntry


@dataclass(frozen=True, kw_only=True)
class Beskrivelse(SensorEntityDescription):
    """Hvordan værdien findes i dataformatet."""

    vaerdi: Callable[[dict[str, Any], datetime], Any]


def _pris_nu(d: dict[str, Any], nu: datetime) -> float | None:
    t = time_nu(d["timer"], nu)
    return t["pris"] if t else None


def _co2_nu(d: dict[str, Any], nu: datetime) -> int | None:
    if d["co2Nu"] is not None:
        return d["co2Nu"]
    t = time_nu(d["timer"], nu)
    return t["co2"] if t else None


def _bedste(felt: str) -> Callable[[dict[str, Any], datetime], datetime | None]:
    def find(d: dict[str, Any], nu: datetime) -> datetime | None:
        t = bedste_time(d["timer"], felt, nu)
        return laes_utc(t["tid"]) if t else None

    return find


SENSORER = (
    Beskrivelse(
        key="elpris",
        native_unit_of_measurement="DKK/kWh",
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=2,
        vaerdi=_pris_nu,
    ),
    Beskrivelse(
        key="co2",
        native_unit_of_measurement="g/kWh",
        state_class=SensorStateClass.MEASUREMENT,
        vaerdi=_co2_nu,
    ),
    Beskrivelse(
        key="vedvarende",
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=1,
        vaerdi=lambda d, _: d["mix"]["vedvarende"] if d["mix"] else None,
    ),
    Beskrivelse(
        key="billigste_time", device_class=SensorDeviceClass.TIMESTAMP, vaerdi=_bedste("pris")
    ),
    Beskrivelse(
        key="groenneste_time", device_class=SensorDeviceClass.TIMESTAMP, vaerdi=_bedste("co2")
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: EnergimodulerEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Tilføj sensorerne."""
    async_add_entities(EnergiSensor(entry.runtime_data, b) for b in SENSORER)


class EnergiSensor(CoordinatorEntity[EnergiCoordinator], SensorEntity):
    """Ét tal."""

    entity_description: Beskrivelse
    _attr_has_entity_name = True
    _attr_attribution = f"{KILDE['navn']} ({KILDE['licens']})"

    def __init__(self, coordinator: EnergiCoordinator, beskrivelse: Beskrivelse) -> None:
        super().__init__(coordinator)
        self.entity_description = beskrivelse
        self._attr_translation_key = beskrivelse.key
        self._attr_unique_id = f"{coordinator.omraade}_{beskrivelse.key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, coordinator.omraade)},
            name=f"Elnettet {coordinator.omraade}",
            manufacturer="Energinet",
            entry_type=DeviceEntryType.SERVICE,
        )

    @property
    def native_value(self) -> Any:
        """Værdien lige nu."""
        return self.entity_description.vaerdi(self.coordinator.data, dt_util.utcnow())
