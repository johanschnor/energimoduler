"""Det, bilens ladelog og husstandens måler er fælles om: at læse en tæller i kWh.

Ingen Home Assistant her.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from .beregn import TIME, hel_time, iso, laes_utc

# Ingen bil eller bolig bruger mere end dette, i kW.
STOERSTE_KW = 400
GEM_TIMER = timedelta(days=4)
# Bilens ladning i en måned: i alt og den del, der gik gennem husets elmåler.
BIL_FELTER = ("kwh", "co2Kg", "co2Kwh", "hjemmeKwh", "hjemmeCo2Kg")


class Maaler:
    """En tæller og timernes pris og CO2. Tilstanden ligger i `d` og kan gemmes som JSON."""

    d: dict[str, Any]

    def saet_timer(self, timer: list[dict[str, Any]], nu: datetime) -> None:
        """Husk timens pris og CO2, så et forbrug over midnat også kan regnes ud."""
        for t in timer:
            self.d["timer"][t["tid"]] = [t["pris"], t["co2"]]
        graense = iso(nu - GEM_TIMER)
        self.d["timer"] = {k: v for k, v in self.d["timer"].items() if k >= graense}

    def saet_maaler(self, entity_id: str) -> None:
        """Skifter brugeren sensor, må forskellen på de to tællere ikke ligne et forbrug."""
        if self.d.setdefault("maaler", entity_id) != entity_id:
            self.d["maaler"], self.d["sidst"] = entity_id, None

    def laes(self, kwh: float, nu: datetime) -> tuple[float, datetime, bool] | None:
        """Nyt forbrug siden sidst: (kWh, hvornår sidst var, er tælleren begyndt forfra)."""
        sidst = self.d["sidst"]
        if sidst is None:
            self.d["sidst"] = {"kwh": kwh, "tid": iso(nu)}
            return None
        foer, foer_tid = sidst["kwh"], laes_utc(sidst["tid"])
        ny = kwh - foer
        nulstillet = sidst.get("nulstillet", False)
        if ny < 0:
            if kwh >= 0.9 * foer:
                return None  # tælleren hopper lidt frem og tilbage
            nulstillet, ny = True, kwh
        self.d["sidst"] = {"kwh": kwh, "tid": iso(nu)}
        if ny == 0:
            if nulstillet:
                self.d["sidst"]["nulstillet"] = True  # afgøres, når tælleren går i gang igen
            return None
        if ny > STOERSTE_KW * (nu - foer_tid) / TIME + 1:
            return None  # tælleren er skiftet eller var væk et øjeblik
        return ny, foer_tid, nulstillet


def fordel(fra: datetime, til: datetime, kwh: float) -> dict[str, float]:
    """Fordel energien på de timer, den er brugt i."""
    hele = til - fra
    if not hele:
        return {iso(hel_time(til)): kwh}
    timer = {}
    t = fra
    while t < til:
        slut = min(hel_time(t) + TIME, til)
        timer[iso(hel_time(t))] = kwh * ((slut - t) / hele)
        t = slut
    return timer
