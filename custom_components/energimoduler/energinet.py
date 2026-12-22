"""Henter fra Energinets Energi Data Service. Ingen nøgle er nødvendig."""

from __future__ import annotations

import json
import re
from datetime import datetime, timedelta
from typing import Any

from aiohttp import ClientError, ClientSession, ClientTimeout

from .beregn import byg_snit, dansk_midnat

BASE = "https://api.energidataservice.dk/dataset"
STANDARD_PAUSE = 60


class EnerginetFejl(Exception):
    """Energinet svarede ikke, som det skulle."""


class EnerginetPause(EnerginetFejl):
    """Energinet beder os vente (429). Kald før tid bliver også afvist."""

    def __init__(self, sekunder: int) -> None:
        super().__init__(f"Energinet beder om {sekunder} sekunders pause")
        self.sekunder = sekunder


def pause_fra_svar(retry_after: str | None, tekst: str) -> int:
    """Antal sekunder fra Retry-After eller "Try again in X seconds"."""
    if retry_after and retry_after.isdigit():
        return max(1, min(int(retry_after), 3600))
    m = re.search(r"try again in\s+(\d+)", tekst or "", re.IGNORECASE)
    return max(1, min(int(m.group(1)), 3600)) if m else STANDARD_PAUSE


async def hent_raekker(
    session: ClientSession,
    datasaet: str,
    fra: datetime,
    til: datetime | None = None,
    *,
    filter_: dict[str, list[str]] | None = None,
    **mere: str,
) -> list[dict]:
    """Rækkerne i et datasæt. Uden `til` hentes alt til nu og frem."""
    params = {"start": _tid(fra), "timezone": "UTC", "limit": "10000", **mere}
    if til:
        params["end"] = _tid(til)
    if filter_:
        params["filter"] = json.dumps(filter_)
    try:
        async with session.get(
            f"{BASE}/{datasaet}", params=params, timeout=ClientTimeout(total=30)
        ) as svar:
            if svar.status == 429:
                raise EnerginetPause(
                    pause_fra_svar(svar.headers.get("Retry-After"), await svar.text())
                )
            if svar.status != 200:
                raise EnerginetFejl(f"{datasaet} svarede {svar.status}")
            return (await svar.json()).get("records") or []
    except (ClientError, TimeoutError, ValueError) as fejl:
        raise EnerginetFejl(f"{datasaet}: {fejl!r}") from fejl


class Energinet:
    """Ét prisområde."""

    def __init__(self, session: ClientSession, omraade: str) -> None:
        self._session = session
        self._omraade = omraade

    async def _hent(
        self, datasaet: str, fra: datetime, til: datetime | None = None, **mere: str
    ) -> list[dict]:
        return await hent_raekker(
            self._session, datasaet, fra, til, filter_={"PriceArea": [self._omraade]}, **mere
        )

    async def _priser(self, fra: datetime, til: datetime) -> list[dict]:
        return await self._hent(
            "DayAheadPrices", fra, til, columns="TimeUTC,DayAheadPriceDKK"
        )

    async def _co2(self, datasaet: str, fra: datetime, til: datetime) -> list[dict]:
        return await self._hent(datasaet, fra, til, columns="Minutes5UTC,CO2Emission")

    async def hent(self, navn: str, nu: datetime) -> Any:
        """Ét af datasættene i const.ALDER."""
        i_dag, slut = dansk_midnat(nu), dansk_midnat(nu, 2)
        if navn == "priser":
            return await self._priser(i_dag, slut)
        if navn == "co2":
            return await self._co2("CO2Emis", i_dag, slut)
        if navn == "prognose":
            return await self._co2("CO2EmisProg", i_dag, slut)
        if navn == "mix":
            # Kan være flere timer forsinket, så der ledes efter den nyeste.
            r = await self._hent(
                "GenerationProdTypeExchange",
                nu - timedelta(hours=24),
                sort="TimeUTC DESC",
                limit="1",
            )
            return r[0] if r else None
        if navn == "snit":
            fra = dansk_midnat(nu, -30)
            return byg_snit(await self._priser(fra, i_dag), await self._co2("CO2Emis", fra, i_dag))
        raise ValueError(navn)


def _tid(t: datetime) -> str:
    return t.strftime("%Y-%m-%dT%H:%M")
