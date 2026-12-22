"""Kommunens og Danmarks elforbrug. Energinet opgør tallene med 9-15 dages forsinkelse."""

from __future__ import annotations

import asyncio
from collections import defaultdict
from collections.abc import Callable
from datetime import datetime, timedelta
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.util import dt as dt_util
from homeassistant.util.hass_dict import HassKey

from .beregn import DANSK_TID, laes_utc
from .const import DOMAIN, KILDE
from .energinet import EnerginetFejl, EnerginetPause, hent_raekker

FORMAT = 1
# Energinet opdaterer én gang i døgnet.
FRISK = timedelta(hours=6)
MANGLER = {"fejl": "ingen_data"}
type Hent = Callable[[datetime], Any]


def hele_dage(raekker: list[dict], antal: int) -> dict[str, list[dict]]:
    """De seneste `antal` hele danske døgn med rækkerne i hvert, ældste først."""
    dage: dict[str, list[dict]] = defaultdict(list)
    for r in raekker:
        tid = laes_utc(r.get("HourUTC") or r["TimeUTC"])
        dage[tid.astimezone(DANSK_TID).date().isoformat()].append(r)
    # Døgnet er 23 timer, når uret stilles frem.
    hele = [d for d, r in dage.items() if len({x.get("HourUTC") or x["TimeUTC"] for x in r}) >= 23]
    return {d: dage[d] for d in sorted(hele)[-antal:]}


def byg_kommune(kommune: str, raekker: list[dict]) -> dict[str, Any]:
    """Hvor stor en del af forbruget kommunens egen vedvarende energi dækker."""
    dage = []
    for dato, r in hele_dage(raekker, 30).items():
        kwh = sum(float(x["ConsumptionkWh"] or 0) for x in r)
        ve = sum(float(x["REekWhKeep"] or 0) for x in r)
        if kwh > 0:
            dage.append({"dato": dato, "kwh": round(kwh), "veKwh": round(ve), "andel": round(ve / kwh * 100, 1)})
    if not dage:
        return MANGLER
    kwh = sum(d["kwh"] for d in dage)
    return {
        "format": FORMAT,
        "kommune": kommune,
        "andel": round(sum(d["veKwh"] for d in dage) / kwh * 100, 1),
        "kwhPrDag": round(kwh / len(dage)),
        "dage": dage,
        "kilde": KILDE,
    }


def _andele(raekker: list[dict], felt: str) -> list[dict[str, Any]]:
    summer: dict[str, float] = defaultdict(float)
    for r in raekker:
        summer[r[felt] or "Andet"] += float(r["ConsumptionkWh"] or 0)
    ialt = sum(summer.values()) or 1
    return [
        {"navn": n, "kwh": round(v), "andel": round(v / ialt * 100, 1)}
        for n, v in sorted(summer.items(), key=lambda x: -x[1])
    ]


def byg_danmark(forbrug: list[dict], boliger: list[dict]) -> dict[str, Any]:
    """Den seneste hele uges forbrug fordelt på forbrugere, regioner og boliger."""
    uge = hele_dage(forbrug, 7)
    if not uge:
        return MANGLER
    alle = [r for d in uge.values() for r in d]
    datoer = list(uge)
    # De samme dage for boligerne, så tallene passer sammen.
    b = [
        {**r, "HousingCategory": "Andet" if r["HousingCategory"] == "Ukendt" else r["HousingCategory"]}
        for d, raekker in hele_dage(boliger, 14).items()
        if d in uge
        for r in raekker
    ]
    varme = {v["navn"]: v["andel"] for v in _andele(b, "HeatingCategory")} if b else {}
    return {
        "format": FORMAT,
        "fra": datoer[0],
        "til": datoer[-1],
        "dage": len(datoer),
        "kwhPrDag": round(sum(float(r["ConsumptionkWh"] or 0) for r in alle) / len(datoer)),
        "forbrugere": _andele(alle, "ConsumerCategory3"),
        "regioner": _andele([r for r in alle if (r["RegionName"] or "-") != "-"], "RegionName"),
        "boliger": _andele(b, "HousingCategory") if b else [],
        "elvarme": varme.get("Elvarme eller varmepumpe"),
        "kilde": KILDE,
    }


class Land:
    """Henter, når et kort beder om det, og husker svaret, så flere kort deles om det."""

    def __init__(self, hass: HomeAssistant, lager: Any) -> None:
        self._session = async_get_clientsession(hass)
        self._lager = lager
        self._laas = asyncio.Lock()
        self._gemt: dict[str, tuple[datetime, dict[str, Any]]] = {}

    async def kommune(self, kommune: str) -> tuple[dict[str, Any], int]:
        """Kommunens tal, og hvor mange sekunder der går, før man bør spørge igen."""

        async def hent(nu: datetime) -> dict[str, Any]:
            r = await hent_raekker(
                self._session,
                "ReCoverageMunicipality",
                nu - timedelta(days=50),
                filter_={"MunicipalityNo": [kommune]},
                columns="HourUTC,REekWhKeep,ConsumptionkWh",
            )
            return byg_kommune(kommune, r)

        return await self._hent(kommune, hent)

    async def danmark(self) -> tuple[dict[str, Any], int]:
        """Hele landets tal."""

        async def hent(nu: datetime) -> dict[str, Any]:
            # Kun de nyeste rækker: 5 regioner x 3 og 5 boligtyper x 2 pr. time i lidt over en uge.
            fra, nyeste = nu - timedelta(days=35), {"sort": "TimeUTC DESC"}
            forbrug = await hent_raekker(
                self._session, "ConsumptionConsumerCategoryHour", fra,
                columns="TimeUTC,RegionName,ConsumerCategory3,ConsumptionkWh", limit=str(18 * 24 * 9), **nyeste,
            )
            boliger = await hent_raekker(
                self._session, "PrivateConsumptionHeatingNationalHour", fra,
                columns="TimeUTC,HousingCategory,HeatingCategory,ConsumptionkWh", limit=str(10 * 24 * 12), **nyeste,
            )
            return byg_danmark(forbrug, boliger)

        return await self._hent("danmark", hent)

    async def _hent(self, navn: str, hent: Hent) -> tuple[dict[str, Any], int]:
        async with self._laas:
            nu = dt_util.utcnow()
            gemt = self._gemt.get(navn)
            if gemt and nu - gemt[0] < FRISK:
                return gemt[1], int((gemt[0] + FRISK - nu).total_seconds()) + 60
            vent = 300
            pause = self._lager.pause_til
            if not pause or nu >= pause:
                try:
                    data = await hent(nu)
                    if data is not MANGLER:
                        self._gemt[navn] = (nu, data)
                        return data, int(FRISK.total_seconds()) + 60
                except EnerginetPause as err:
                    self._lager.pause_til = pause = nu + timedelta(seconds=err.sekunder + 5)
                except (EnerginetFejl, KeyError, TypeError, ValueError):
                    pass  # det gamle vises, og der prøves igen om lidt
            if pause and pause > nu:
                vent = int((pause - nu).total_seconds()) + 5
            return (gemt[1] if gemt else MANGLER), vent


LAND: HassKey[Land] = HassKey(f"{DOMAIN}_land")
