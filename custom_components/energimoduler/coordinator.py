"""Holder tallene for ét prisområde opdateret."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util
from homeassistant.util.hass_dict import HassKey

from .beregn import byg_data, dansk_midnat
from .bil import Biler
from .const import (
    ALDER,
    CONF_MOMS,
    CONF_OMRAADE,
    CONF_TILLAEG,
    DOMAIN,
    KILDE,
    OPDATER_HVERT,
    STANDARD_MOMS,
    STANDARD_TILLAEG,
)
from .energinet import Energinet, EnerginetFejl, EnerginetPause

_LOGGER = logging.getLogger(__name__)

# Luft efter en pause, så vi ikke er tilbage et øjeblik for tidligt.
PAUSE_LUFT = timedelta(seconds=5)


@dataclass
class Lager:
    """Hentede tal pr. område og den fælles pause.

    Energinet tæller kald for hele husets forbindelse, så områderne skal holde
    pause sammen. Tallene overlever, at indstillingerne ændres, så et område
    ikke hentes forfra, blot fordi momsen slås fra.
    """

    raa: dict[str, dict[str, Any]] = field(default_factory=dict)
    hentet: dict[str, dict[str, datetime]] = field(default_factory=dict)
    pause_til: datetime | None = None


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
        self._energinet = Energinet(async_get_clientsession(hass), self.omraade)
        self._lager = hass.data.setdefault(LAGER, Lager())
        self._raa = self._lager.raa.setdefault(self.omraade, {})
        self._hentet = self._lager.hentet.setdefault(self.omraade, {})

    def _skal_hentes(self, navn: str, nu: datetime) -> bool:
        sidst = self._hentet.get(navn)
        if sidst is None or sidst < dansk_midnat(nu):
            return True  # aldrig hentet, eller det er blevet en ny dag
        # Et halvt minuts luft, så en opdatering ikke springes over på få sekunder.
        return nu - sidst >= ALDER[navn] - timedelta(seconds=30)

    async def _async_update_data(self) -> dict[str, Any]:
        nu = dt_util.utcnow()
        fejl: Exception | None = None
        for navn in ALDER:
            if not self._skal_hentes(navn, nu):
                continue
            if self._lager.pause_til and nu < self._lager.pause_til:
                break
            try:
                self._raa[navn] = await self._energinet.hent(navn, nu)
                self._hentet[navn] = nu
            except EnerginetPause as err:
                self._lager.pause_til = nu + timedelta(seconds=err.sekunder) + PAUSE_LUFT
                fejl = err
            except EnerginetFejl as err:
                # Ét datasæt, der fejler, må ikke tage de andre med. Det gamle beholdes.
                fejl = err
                _LOGGER.debug("Kunne ikke hente %s: %s", navn, err)
        # Blev vi bedt om at vente, prøves der igen, så snart pausen er slut.
        rest = (self._lager.pause_til or nu) - nu
        self.update_interval = min(rest, OPDATER_HVERT) if rest > timedelta() else OPDATER_HVERT
        data = self.byg(nu)
        if not data["timer"] and not data["mix"]:
            raise UpdateFailed(f"Ingen tal fra Energinet: {fejl or 'afventer pause'}")
        return data

    def byg(self, nu: datetime) -> dict[str, Any]:
        """Dataformatet ud fra det, der allerede er hentet."""
        valg = self.config_entry.options
        live = [self._hentet[n] for n in ("priser", "co2") if n in self._hentet]
        return byg_data(
            omraade=self.omraade,
            raa=self._raa,
            nu=nu,
            moms=valg.get(CONF_MOMS, STANDARD_MOMS),
            tillaeg=valg.get(CONF_TILLAEG, STANDARD_TILLAEG),
            hentet=min(live) if live else None,
            kilde=KILDE,
        )
