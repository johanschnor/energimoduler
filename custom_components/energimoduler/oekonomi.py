"""Bilens økonomi: brugerens egne tal regnet om til en måned. Ingen Home Assistant her.

Intet anslås. Et tomt felt tæller ikke med. Kun to tal regnes ud: værditabet ud
fra brugerens egen procent, og strømmen ud fra bilens egen ladelog.
"""

from __future__ import annotations

from datetime import date
from typing import Any

FORMAT = 1
KONTANT, LAAN, LEASING = "kontant", "laan", "leasing"

# Hver post: hvor mange måneder beløbet dækker. Rækkefølgen er også kortets.
POSTER: dict[str, dict[str, int]] = {
    "anskaffelse": {"finansiering_kr": 1, "ejerafgift": 6},
    "drift": {
        "stroem": 1,
        "braendstof": 1,
        "ladeabonnement": 1,
        "ladegebyrer": 1,
        "broafgift": 1,
        "parkering": 1,
    },
    "vedligehold": {"service": 12, "reparationer": 12, "daek": 12, "syn": 12, "bilpleje": 1},
    "forsikring": {"forsikring": 12, "vejhjaelp": 12},
}


def _aar_siden(koebt: str | None, i_dag: date) -> int:
    """Hele ejerår siden købet. Uden dato regnes med det første."""
    if not koebt:
        return 0
    k = date.fromisoformat(koebt)
    return max(0, i_dag.year - k.year - ((i_dag.month, i_dag.day) < (k.month, k.day)))


def vaerditab(a: dict[str, Any], i_dag: date) -> float | None:
    """Årets værditab i kr.: procenten af bilens værdi ved ejerårets start."""
    pris, sats = a.get("koebspris"), a.get("afskrivning")
    if a.get("finansiering") == LEASING or pris is None or sats is None:
        return None  # ved leasing ligger værditabet i ydelsen
    s = sats / 100
    return pris * (1 - s) ** _aar_siden(a.get("koebsdato"), i_dag) * s


def beregn(valg: dict[str, Any], maalt: dict[str, Any] | None, i_dag: date) -> dict[str, Any]:
    """Det, kortet tegnes ud fra. `maalt` er bilens ladning i den seneste hele måned."""
    grupper = []
    brugt_maalt = None
    for gruppe, poster in POSTER.items():
        felter = valg.get(gruppe) or {}
        linjer = []
        if gruppe == "anskaffelse" and (tab := vaerditab(felter, i_dag)) is not None:
            linjer.append({"post": "vaerditab", "kr": round(tab / 12, 2)})
        for post, maaneder in poster.items():
            if post == "finansiering_kr" and felter.get("finansiering", KONTANT) == KONTANT:
                continue
            kr = felter.get(post)
            if kr is not None:
                kr = kr / maaneder
            elif post == "stroem" and maalt and maalt["kr"] is not None:
                kr, brugt_maalt = maalt["kr"], maalt
            if kr is not None:
                linjer.append({"post": post, "kr": round(kr, 2)})
        grupper.append({"gruppe": gruppe, "kr": round(sum(l["kr"] for l in linjer), 2), "poster": linjer})
    maaned = sum(g["kr"] for g in grupper)
    km = valg.get("km_aar")
    return {
        "format": FORMAT,
        "udfyldt": any(g["poster"] for g in grupper),
        "leasing": (valg.get("anskaffelse") or {}).get("finansiering") == LEASING,
        "prMaaned": round(maaned, 2),
        "prAar": round(maaned * 12, 2),
        "prKm": round(maaned * 12 / km, 2) if km else None,
        "kmAar": km,
        "maaltStroem": brugt_maalt,
        "grupper": grupper,
    }
