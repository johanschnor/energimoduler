"""Hvad der er hentet fra Energinet, og hvornår der må hentes igen. Ingen Home Assistant her."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

from .beregn import byg_data, dansk_midnat
from .const import ALDER, KILDE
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

    def _skal_hentes(self, sidst: datetime | None, navn: str, nu: datetime) -> bool:
        if sidst is None or sidst < dansk_midnat(nu):
            return True  # aldrig hentet, eller det er blevet en ny dag
        # Et halvt minuts luft, så en opdatering ikke springes over på få sekunder.
        return nu - sidst >= ALDER[navn] - timedelta(seconds=30)

    async def opdater(self, energinet: Energinet, nu: datetime) -> Exception | None:
        """Hent det, der er blevet for gammelt. Giver den sidste fejl."""
        raa = self.raa.setdefault(energinet.omraade, {})
        hentet = self.hentet.setdefault(energinet.omraade, {})
        fejl: Exception | None = None
        for navn in ALDER:
            if not self._skal_hentes(hentet.get(navn), navn, nu):
                continue
            if self.pause_til and nu < self.pause_til:
                break
            try:
                raa[navn] = await energinet.hent(navn, nu)
                hentet[navn] = nu
            except EnerginetPause as err:
                self.pause_til = nu + timedelta(seconds=err.sekunder) + PAUSE_LUFT
                fejl = err
            except EnerginetFejl as err:
                # Ét datasæt, der fejler, må ikke tage de andre med. Det gamle beholdes.
                fejl = err
                _LOGGER.debug("Kunne ikke hente %s: %s", navn, err)
        return fejl

    def byg(self, omraade: str, nu: datetime, moms: bool, tillaeg: float) -> dict[str, Any]:
        """Dataformatet ud fra det, der allerede er hentet."""
        hentet = self.hentet.get(omraade, {})
        live = [hentet[n] for n in ("priser", "co2") if n in hentet]
        return byg_data(
            omraade=omraade,
            raa=self.raa.get(omraade, {}),
            nu=nu,
            moms=moms,
            tillaeg=tillaeg,
            hentet=min(live) if live else None,
            kilde=KILDE,
        )
