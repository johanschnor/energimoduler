"""Ladeloggen: en tæller i kWh ind, ladninger ud.

Ingen Home Assistant her, så reglerne kan testes alene. Tælleren må gerne være
bilens eller ladeboksens samlede forbrug, eller en tæller, der begynder forfra
ved hver ladning.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from .beregn import DANSK_TID, TIME, hel_time, iso, laes_utc

FORMAT = 1
# En pause i ladningen, der er kortere end dette, deler den ikke i to.
PAUSE = timedelta(minutes=60)
# En tæller, der begyndte ved nul, hører til én ladning, også når boksen venter på billig strøm.
SMART_PAUSE = timedelta(hours=24)
# Nulstilles tælleren midt i en ladning, er det stadig den samme.
NULSTIL_PAUSE = timedelta(minutes=10)
IGANG = timedelta(minutes=15)
# Ingen elbil lader langsommere (6 A) eller hurtigere end dette, i kW.
MINDSTE_KW, STOERSTE_KW = 1.4, 400
MINDSTE_KWH = 0.1
GEM_TIMER = timedelta(days=4)
GEM_LADNINGER = timedelta(days=800)
VIS_LADNINGER = 20


def _dansk(tid: str) -> datetime:
    return laes_utc(tid).astimezone(DANSK_TID)


class Ladelog:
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

    def saet_timer(self, timer: list[dict[str, Any]], nu: datetime) -> None:
        """Husk timens pris og CO2, så en ladning over midnat også kan regnes ud."""
        for t in timer:
            self.d["timer"][t["tid"]] = [t["pris"], t["co2"]]
        graense = iso(nu - GEM_TIMER)
        self.d["timer"] = {k: v for k, v in self.d["timer"].items() if k >= graense}

    def maal(
        self, kwh: float, nu: datetime, *, uaendret_til: datetime | None, sted: str, fastpris: float | None
    ) -> None:
        """Tælleren viser `kwh`. `uaendret_til` er sidste gang, den viste det gamle tal."""
        sidst = self.d["sidst"]
        if sidst is None:
            self.d["sidst"] = {"kwh": kwh, "tid": iso(nu)}
            return
        foer, foer_tid = sidst["kwh"], laes_utc(sidst["tid"])
        ny = kwh - foer
        nulstillet = sidst.get("nulstillet", False)
        if ny < 0:
            if kwh >= 0.9 * foer:
                return  # tælleren hopper lidt frem og tilbage; det er ikke en ny ladning
            nulstillet, ny = True, kwh
        self.d["sidst"] = {"kwh": kwh, "tid": iso(nu)}
        if ny == 0 and nulstillet:
            self.d["sidst"]["nulstillet"] = True  # afgøres, når tælleren går i gang igen
        if ny > STOERSTE_KW * (nu - foer_tid) / TIME + 1:
            return  # tælleren er skiftet eller var væk et øjeblik
        if ny == 0:
            return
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
        self._fordel(aaben["timer"], fra, nu, ny)

    @staticmethod
    def _samme(aaben: dict[str, Any], fra: datetime, nulstillet: bool) -> bool:
        pause = fra - laes_utc(aaben["slut"])
        if nulstillet:
            return pause <= NULSTIL_PAUSE
        return pause <= (SMART_PAUSE if aaben["fraNul"] else PAUSE)

    @staticmethod
    def _fordel(timer: dict[str, float], fra: datetime, til: datetime, kwh: float) -> None:
        """Fordel energien på de timer, den er ladet i."""
        hele = til - fra
        t = fra
        while t < til:
            slut = min(hel_time(t) + TIME, til)
            noegle = iso(hel_time(t))
            timer[noegle] = timer.get(noegle, 0) + kwh * ((slut - t) / hele)
            t = slut
        if not hele:
            noegle = iso(hel_time(til))
            timer[noegle] = timer.get(noegle, 0) + kwh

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

    def oversigt(self, nu: datetime, fastpris: float | None) -> dict[str, Any]:
        """Det, bilens kort tegnes ud fra (docs/dataformat.md)."""
        alle = list(self.d["ladninger"])
        aaben = self.d["aaben"]
        if aaben and aaben["kwh"] >= MINDSTE_KWH:
            alle.append({**self._regn(aaben, fastpris), "igang": self._igang(nu)})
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
