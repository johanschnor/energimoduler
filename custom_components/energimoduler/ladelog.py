"""Ladeloggen: en tæller i kWh ind, ladninger ud.

Ingen Home Assistant her, så reglerne kan testes alene. Tælleren må gerne være
bilens eller ladeboksens samlede forbrug, eller en tæller, der begynder forfra
ved hver ladning.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from .beregn import DANSK_TID, TIME, iso, laes_utc
from .maaler import BIL_FELTER, Maaler, fordel

FORMAT = 1
# En pause i ladningen, der er kortere end dette, deler den ikke i to.
PAUSE = timedelta(minutes=60)
# En tæller, der begyndte ved nul, hører til én ladning, også når boksen venter på billig strøm.
SMART_PAUSE = timedelta(hours=24)
# Nulstilles tælleren midt i en ladning, er det stadig den samme.
NULSTIL_PAUSE = timedelta(minutes=10)
IGANG = timedelta(minutes=15)
# Ingen elbil lader langsommere end dette (6 A), i kW.
MINDSTE_KW = 1.4
MINDSTE_KWH = 0.1
GEM_LADNINGER = timedelta(days=800)
VIS_LADNINGER = 20


def _dansk(tid: str) -> datetime:
    return laes_utc(tid).astimezone(DANSK_TID)


class Ladelog(Maaler):
    """Én bils ladninger. Hele tilstanden ligger i `d` og kan gemmes som JSON."""

    def __init__(self, gemt: dict[str, Any] | None = None, *, nu: datetime) -> None:
        self.d: dict[str, Any] = {
            "siden": iso(nu),
            "ladninger": [],
            "aaben": None,
            "sidst": None,
            "timer": {},
            **(gemt or {}),
        }
        # Om bilen lader lige nu: ja, nej eller ukendt. Læses igen efter en genstart.
        self.lader: bool | None = None
        self.lader_siden: datetime | None = None

    def saet_lader(self, lader: bool | None, nu: datetime) -> None:
        """Ladestatus fra bilen eller boksen."""
        if lader and not self.lader:
            self.lader_siden = nu
        elif not lader:
            self.lader_siden = None
        self.lader = lader

    def maal(
        self, kwh: float, nu: datetime, *, uaendret_til: datetime | None, sted: str, fastpris: float | None
    ) -> None:
        """Tælleren viser `kwh`. `uaendret_til` er sidste gang, den viste det gamle tal."""
        nyt = self.laes(kwh, nu)
        if nyt is None:
            return
        ny, foer_tid, nulstillet = nyt
        kandidater = [foer_tid, uaendret_til, self.lader_siden, nu - ny / MINDSTE_KW * TIME]
        fra = min(max(t for t in kandidater if t), nu)
        aaben = self.d["aaben"]
        if aaben and not self._samme(aaben, fra, nulstillet):
            self.luk(fastpris)
            aaben = None
        if not aaben:
            aaben = self.d["aaben"] = {
                "start": iso(fra),
                "kwh": 0.0,
                "sted": "ukendt",
                "timer": {},
                "fraNul": kwh - ny < MINDSTE_KWH,
            }
        aaben["slut"] = iso(nu)
        aaben["kwh"] = round(aaben["kwh"] + ny, 3)
        if aaben["sted"] == "ukendt":
            aaben["sted"] = sted
        for time, del_kwh in fordel(fra, nu, ny).items():
            aaben["timer"][time] = aaben["timer"].get(time, 0) + del_kwh

    @staticmethod
    def _samme(aaben: dict[str, Any], fra: datetime, nulstillet: bool) -> bool:
        pause = fra - laes_utc(aaben["slut"])
        if nulstillet:
            return pause <= NULSTIL_PAUSE
        return pause <= (SMART_PAUSE if aaben["fraNul"] else PAUSE)

    def _regn(self, l: dict[str, Any], fastpris: float | None) -> dict[str, Any]:
        """Ladningen med pris og CO2. Et beløb, der ikke kan regnes helt ud, er None."""

        def sum_af(felt: int) -> float | None:
            v = [(kwh, (self.d["timer"].get(t) or [None, None])[felt]) for t, kwh in l["timer"].items()]
            return None if any(x is None for _, x in v) else sum(kwh * x for kwh, x in v)

        # Ude bestemmer ladestanderen prisen, og den kender vi ikke.
        kr = None if l["sted"] == "ude" else l["kwh"] * fastpris if fastpris is not None else sum_af(0)
        g = sum_af(1)
        return {
            "start": l["start"],
            "slut": l["slut"],
            "kwh": round(l["kwh"], 2),
            "sted": l["sted"],
            "kr": round(kr, 2) if kr is not None else None,
            "co2Kg": round(g / 1000, 3) if g is not None else None,
        }

    def luk(self, fastpris: float | None) -> None:
        """Skriv den åbne ladning i loggen."""
        aaben = self.d["aaben"]
        if aaben and aaben["kwh"] >= MINDSTE_KWH:
            self.d["ladninger"].append(self._regn(aaben, fastpris))
        self.d["aaben"] = None

    def ryd_op(self, nu: datetime, fastpris: float | None) -> None:
        """Luk en ladning, der er slut, og glem de helt gamle."""
        aaben = self.d["aaben"]
        if aaben and not self._samme(aaben, nu, False):
            self.luk(fastpris)
        graense = iso(nu - GEM_LADNINGER)
        self.d["ladninger"] = [l for l in self.d["ladninger"] if l["start"] >= graense]

    def _igang(self, nu: datetime) -> bool:
        aaben = self.d["aaben"]
        if not aaben or self.lader is False:
            return False
        slut = laes_utc(aaben["slut"])
        return nu - slut < IGANG or bool(self.lader_siden and slut >= self.lader_siden)

    def _alle(self, fastpris: float | None) -> list[dict[str, Any]]:
        """Loggen med den åbne ladning til sidst."""
        aaben = self.d["aaben"]
        med = aaben and aaben["kwh"] >= MINDSTE_KWH
        return [*self.d["ladninger"], *([self._regn(aaben, fastpris)] if med else [])]

    def pr_maaned(self) -> dict[str, dict[str, float]]:
        """Bilens ladning i hver måned, fra loggen begyndte."""
        ud: dict[str, dict[str, float]] = {}
        for l in self._alle(None):
            m = ud.setdefault(_dansk(l["start"]).strftime("%Y-%m"), dict.fromkeys(BIL_FELTER, 0.0))
            m["kwh"] += l["kwh"]
            if l["co2Kg"] is not None:
                m["co2Kg"] += l["co2Kg"]
                m["co2Kwh"] += l["kwh"]
            if l["sted"] == "hjemme":
                m["hjemmeKwh"] += l["kwh"]
                m["hjemmeCo2Kg"] += l["co2Kg"] or 0
        return ud

    def sidste_maaned(self, nu: datetime, fastpris: float | None) -> dict[str, Any] | None:
        """Hvad ladningen kostede i den seneste hele måned, hvis loggen dækker den."""
        slut = nu.astimezone(DANSK_TID).replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        start = (slut - timedelta(days=1)).replace(day=1)
        if laes_utc(self.d["siden"]) > start:
            return None
        i = [l for l in self._alle(fastpris) if start <= _dansk(l["start"]) < slut]
        kendt = [l for l in i if l["kr"] is not None]
        return {
            "maaned": start.strftime("%Y-%m"),
            "kr": round(sum(l["kr"] for l in kendt), 2) if kendt or not i else None,
            "kwh": round(sum(l["kwh"] for l in i), 1),
            "kwhUdenPris": round(sum(l["kwh"] for l in i if l["kr"] is None), 1),
        }

    def oversigt(self, nu: datetime, fastpris: float | None) -> dict[str, Any]:
        """Det, bilens kort tegnes ud fra (docs/dataformat.md)."""
        alle = self._alle(fastpris)
        if len(alle) > len(self.d["ladninger"]):
            alle[-1]["igang"] = self._igang(nu)
        her = nu.astimezone(DANSK_TID)
        i_aar = [l for l in alle if _dansk(l["start"]).year == her.year]
        maaned = [l for l in i_aar if _dansk(l["start"]).month == her.month]

        def kwh(liste: list[dict]) -> float:
            return round(sum(l["kwh"] for l in liste), 2)

        def sum_med(felt: str) -> dict[str, float | None]:
            """Summen, og hvor mange kWh den dækker."""
            kendt = [l for l in maaned if l[felt] is not None]
            return {"sum": round(sum(l[felt] for l in kendt), 2) if kendt else None, "kwh": kwh(kendt)}

        steder = {s: [l for l in i_aar if l["sted"] == s] for s in ("hjemme", "ude", "ukendt")}
        return {
            "format": FORMAT,
            "siden": self.d["siden"],
            "maaned": {
                "maaned": her.strftime("%Y-%m"),
                "antal": len(maaned),
                "kwh": kwh(maaned),
                "kr": sum_med("kr"),
                "co2Kg": sum_med("co2Kg"),
            },
            "aar": {"aar": her.year, **{s: {"antal": len(v), "kwh": kwh(v)} for s, v in steder.items()}},
            "ladninger": alle[:-VIS_LADNINGER - 1 : -1],
        }
