"""Rene beregninger: Energinets rækker ind, det fælles dataformat ud.

Ingen Home Assistant og ingen netværk her, så alt kan testes alene. Formatet
er beskrevet i docs/dataformat.md og er det samme for alle steder, modulerne
kan vises.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo

# datetime.UTC findes først i Python 3.11. Udgaven uden Home Assistant skal også køre på 3.9.
UTC = timezone.utc
FORMAT = 1
DANSK_TID = ZoneInfo("Europe/Copenhagen")
MOMS = 1.25
TIME = timedelta(hours=1)
# En CO2-måling, der er ældre end dette, er ikke længere "lige nu".
CO2_NU_MAKS_ALDER = timedelta(hours=1)

# Energinets kolonner bag hver kilde i produktionsmixet.
MIX = {
    "vind": ("OffshoreWindPower", "OnshoreWindPower"),
    "sol": ("SolarPower",),
    "biomasse": ("Biomass", "Biogas"),
    "vandkraft": ("HydroPower",),
    "affald": ("Waste",),
    "fossil": ("FossilGas", "FossilOil", "FossilHardCoal"),
}
# Affald er ikke med: en del af det er plast og andet fossilt.
VEDVARENDE = ("vind", "sol", "biomasse", "vandkraft")


def laes_utc(tekst: str) -> datetime:
    """Energinets tidspunkter er UTC uden angivelse af tidszone."""
    return datetime.fromisoformat(tekst.rstrip("Z")).replace(tzinfo=UTC)


def iso(tid: datetime) -> str:
    """Tidspunkt som "2026-12-22T21:00:00Z"."""
    return tid.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def hel_time(tid: datetime) -> datetime:
    """Timens begyndelse."""
    return tid.replace(minute=0, second=0, microsecond=0)


def dansk_midnat(nu: datetime, dage: int = 0) -> datetime:
    """Midnat dansk tid i dag (plus dage) som UTC. Tager højde for sommertid."""
    dag = nu.astimezone(DANSK_TID).date() + timedelta(days=dage)
    return datetime(dag.year, dag.month, dag.day, tzinfo=DANSK_TID).astimezone(UTC)


def _gennemsnit(tal: list[float]) -> float | None:
    return sum(tal) / len(tal) if tal else None


def pr_time(raekker: list[dict], tidsfelt: str, felt: str) -> dict[datetime, float]:
    """Gennemsnit pr. time af 5- eller 15-minutters rækker."""
    grupper: dict[datetime, list[float]] = defaultdict(list)
    for r in raekker:
        if r.get(tidsfelt) and r.get(felt) is not None:
            grupper[hel_time(laes_utc(r[tidsfelt]))].append(float(r[felt]))
    return {t: sum(v) / len(v) for t, v in grupper.items()}


def vist_pris(dkk_pr_mwh: float, moms: bool, tillaeg: float) -> float:
    """Spotpris i DKK/MWh -> kr./kWh, som den vises.

    Tillægget er det, brugeren selv har skrevet (transport, afgift m.m.) i
    kr./kWh. Det lægges oveni til sidst og skal selv være med moms, hvis
    prisen er.
    """
    return round(dkk_pr_mwh / 1000 * (MOMS if moms else 1) + tillaeg, 4)


def byg_timer(
    priser: list[dict],
    co2: list[dict],
    prognose: list[dict],
    nu: datetime,
    moms: bool,
    tillaeg: float,
) -> list[dict[str, Any]]:
    """Time for time i dag og i morgen: pris og CO2.

    CO2 er målt for timer, der er begyndt, ellers Energinets prognose.
    """
    p = pr_time(priser, "TimeUTC", "DayAheadPriceDKK")
    maalt = pr_time(co2, "Minutes5UTC", "CO2Emission")
    frem = pr_time(prognose, "Minutes5UTC", "CO2Emission")
    fra, til = dansk_midnat(nu), dansk_midnat(nu, 2)
    timer = []
    for t in sorted({*p, *maalt, *frem}):
        if not fra <= t < til:
            continue
        g = maalt.get(t, frem.get(t))
        timer.append(
            {
                "tid": iso(t),
                "pris": vist_pris(p[t], moms, tillaeg) if t in p else None,
                "co2": round(g) if g is not None else None,
                "co2Kilde": "maalt" if t in maalt else "prognose" if t in frem else None,
            }
        )
    return timer


def byg_mix(raekke: dict | None) -> dict[str, Any] | None:
    """Seneste times produktion fordelt på kilder i procent."""
    if not raekke:
        return None
    mwh = {k: sum(float(raekke.get(f) or 0) for f in felter) for k, felter in MIX.items()}
    ialt = sum(mwh.values())
    if ialt <= 0:
        return None

    def andel(v: float) -> float:
        return round(v / ialt * 100, 1)

    return {
        "tid": iso(laes_utc(raekke["TimeUTC"])),
        "kilder": [{"kilde": k, "andel": andel(v)} for k, v in mwh.items() if andel(v) > 0],
        "vedvarende": andel(sum(mwh[k] for k in VEDVARENDE)),
    }


def co2_nu(co2: list[dict], nu: datetime) -> int | None:
    """Den seneste 5-minutters måling, hvis den er frisk."""
    maalinger = [r for r in co2 if r.get("Minutes5UTC") and r.get("CO2Emission") is not None]
    if not maalinger:
        return None
    r = max(maalinger, key=lambda x: x["Minutes5UTC"])
    if nu - laes_utc(r["Minutes5UTC"]) > CO2_NU_MAKS_ALDER:
        return None
    return round(float(r["CO2Emission"]))


def byg_snit(priser: list[dict], co2: list[dict]) -> dict[str, float | None]:
    """Gennemsnit for de seneste 30 dage: spotpris i DKK/MWh og CO2 i g/kWh."""
    return {
        "dkkPrMwh": _gennemsnit(list(pr_time(priser, "TimeUTC", "DayAheadPriceDKK").values())),
        "co2": _gennemsnit(list(pr_time(co2, "Minutes5UTC", "CO2Emission").values())),
    }


def time_nu(timer: list[dict], nu: datetime) -> dict | None:
    """Timen, vi er i."""
    noegle = iso(hel_time(nu))
    return next((t for t in timer if t["tid"] == noegle), None)


def bedste_time(timer: list[dict], felt: str, nu: datetime) -> dict | None:
    """Timen med lavest pris eller CO2 fra nu og frem. En time, der er gået, kan ikke bruges."""
    fra = iso(hel_time(nu))
    frem = [t for t in timer if t["tid"] >= fra and t[felt] is not None]
    return min(frem, key=lambda t: t[felt]) if frem else None


def byg_data(
    *,
    omraade: str,
    raa: dict[str, Any],
    nu: datetime,
    moms: bool,
    tillaeg: float,
    hentet: datetime | None,
    kilde: dict[str, str],
) -> dict[str, Any]:
    """Det fælles dataformat, som alle moduler tegnes ud fra."""
    snit = raa.get("snit") or {}
    dkk, g = snit.get("dkkPrMwh"), snit.get("co2")
    return {
        "format": FORMAT,
        "omraade": omraade,
        "hentet": iso(hentet) if hentet else None,
        "pris": {"moms": moms, "tillaeg": tillaeg},
        "timer": byg_timer(
            raa.get("priser") or [],
            raa.get("co2") or [],
            raa.get("prognose") or [],
            nu,
            moms,
            tillaeg,
        ),
        "co2Nu": co2_nu(raa.get("co2") or [], nu),
        "mix": byg_mix(raa.get("mix")),
        "snit30": {
            "pris": vist_pris(dkk, moms, tillaeg) if dkk is not None else None,
            "co2": round(g) if g is not None else None,
        },
        "kilde": kilde,
    }
