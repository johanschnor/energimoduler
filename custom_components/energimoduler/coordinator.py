"""Holder tallene for ét prisområde opdateret."""

from __future__ import annotations

import logging
from datetime import timedelta
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util
from homeassistant.util.hass_dict import HassKey

from .bil import Biler
from .const import (
    CONF_MOMS,
    CONF_OMRAADE,
    CONF_TILLAEG,
    DOMAIN,
    OPDATER_HVERT,
    STANDARD_MOMS,
    STANDARD_TILLAEG,
)
from .energinet import Energinet
from .hentning import Lager
from .net import http

_LOGGER = logging.getLogger(__name__)

LAGER: HassKey[Lager] = HassKey(DOMAIN)

type EnergimodulerEntry = ConfigEntry[EnergiCoordinator]


class EnergiCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    """Hvert datasæt hentes kun så tit, som det ændrer sig (ALDER)."""

    config_entry: EnergimodulerEntry

    def __init__(self, hass: HomeAssistant, entry: EnergimodulerEntry) -> None:
        self.omraade: str = entry.data[CONF_OMRAADE]
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=f"{DOMAIN} {self.omraade}",
            update_interval=OPDATER_HVERT,
        )
        self.biler = Biler(hass, entry)
        self._energinet = Energinet(http(hass), self.omraade)
        self._lager = hass.data.setdefault(LAGER, Lager())

    async def _async_update_data(self) -> dict[str, Any]:
        nu = dt_util.utcnow()
        fejl = await self._lager.opdater(self._energinet, nu)
        # Blev vi bedt om at vente, prøves der igen, så snart pausen er slut.
        rest = (self._lager.pause_til or nu) - nu
        self.update_interval = min(rest, OPDATER_HVERT) if rest > timedelta() else OPDATER_HVERT
        valg = self.config_entry.options
        data = self._lager.byg(
            self.omraade,
            nu,
            valg.get(CONF_MOMS, STANDARD_MOMS),
            valg.get(CONF_TILLAEG, STANDARD_TILLAEG),
        )
        if not data["timer"] and not data["mix"]:
            raise UpdateFailed(f"Ingen tal fra Energinet: {fejl or 'afventer pause'}")
        return data
