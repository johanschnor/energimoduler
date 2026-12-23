"""Husstandens elforbrug måned for måned. Ingen Home Assistant her."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from .beregn import DANSK_TID, iso, laes_utc
from .maaler import BIL_FELTER, Maaler, fordel

FORMAT = 1
VIS_MAANEDER = 12
GEM_MAANEDER = 25


def maaned_af(tid: datetime) -> str:
    """Dansk måned, fx "2026-12"."""
    return tid.astimezone(DANSK_TID).strftime("%Y-%m")


def _tom() -> dict[str, float]:
    # Pris og CO2 har hver deres kWh: så meget af forbruget dækker de.
    return {"kwh": 0.0, "kr": 0.0, "krKwh": 0.0, "co2G": 0.0, "co2Kwh": 0.0}


class Husstand(Maaler):
    """Elmålerens forbrug. Hele tilstanden ligger i `d` og kan gemmes som JSON."""

    def __init__(self, gemt: dict[str, Any] | None = None, *, nu: datetime) -> None:
        self.ny = gemt is None
        self.d = {"siden": iso(nu), "maaneder": {}, "sidst": None, "timer": {}, **(gemt or {})}

    def saet_historik(self, kwh_pr_maaned: dict[str, float]) -> None:
        """Forbrug fra før, vi begyndte at følge måleren. Pris og CO2 kendes ikke for det."""
        for m, kwh in kwh_pr_maaned.items():
            if kwh > 0:
                self._maaned(m)["kwh"] += kwh
        self.ryd_op()

    def _maaned(self, m: str) -> dict[str, float]:
        return self.d["maaneder"].setdefault(m, _tom())

    def maal(self, kwh: float, nu: datetime, *, uaendret_til: datetime | None, fastpris: float | None) -> None:
        """Måleren viser `kwh`."""
        nyt = self.laes(kwh, nu)
        if nyt is None:
            return
        ny, foer_tid, _ = nyt
        fra = min(max(foer_tid, uaendret_til or foer_tid), nu)
        for time, del_kwh in fordel(fra, nu, ny).items():
            m = self._maaned(maaned_af(laes_utc(time)))
            pris, co2 = self.d["timer"].get(time) or (None, None)
            pris = fastpris if fastpris is not None else pris
            m["kwh"] += del_kwh
            if pris is not None:
                m["kr"] += del_kwh * pris
                m["krKwh"] += del_kwh
            if co2 is not None:
                m["co2G"] += del_kwh * co2
                m["co2Kwh"] += del_kwh

    def ryd_op(self) -> None:
        """Glem de ældste måneder."""
        for m in sorted(self.d["maaneder"])[:-GEM_MAANEDER]:
            del self.d["maaneder"][m]


def byg(
    nu: datetime,
    hus: Husstand | None,
    bil: dict[str, dict[str, float]] | None,
    bil_siden: str | None,
) -> dict[str, Any]:
    """Det, kortene tegnes ud fra. Huset er elmålerens forbrug uden det, bilen lader hjemme."""
    denne = maaned_af(nu)
    fra_bil = maaned_af(laes_utc(bil_siden)) if bil_siden else None
    af_hus = hus.d["maaneder"] if hus else {}
    tom_bil = dict.fromkeys(BIL_FELTER, 0.0)

    def raekke(m: str) -> dict[str, Any]:
        v = af_hus.get(m) or _tom()
        # Før bilens log begyndte, ved vi ikke, hvor meget af forbruget der var bilen.
        b = (bil.get(m) or tom_bil) if bil is not None and fra_bil and m >= fra_bil else None
        hjemme = min(b["hjemmeKwh"], v["kwh"]) if b else 0
        hus_kendt, bil_kendt = v["co2Kwh"] > 0, b is not None and b["co2Kwh"] > 0
        hus_co2 = max(0.0, v["co2G"] / 1000 - (b["hjemmeCo2Kg"] if b else 0))
        return {
            "maaned": m,
            "kwh": round(v["kwh"], 1),
            "bilKwh": round(hjemme, 1) if b else None,
            # Uden overlap: husets eget forbrug, og al bilens ladning, også ude.
            "samletKwh": {
                "hus": round(v["kwh"] - hjemme, 1) if hus else None,
                "bil": round(b["kwh"], 1) if b else None,
            },
            "kr": {"sum": round(v["kr"], 2) if v["krKwh"] > 0 else None, "kwh": round(v["krKwh"], 1)},
            "co2Kg": {
                "sum": round(v["co2G"] / 1000, 2) if v["co2Kwh"] > 0 else None,
                "kwh": round(v["co2Kwh"], 1),
            },
            "aftryk": {
                "husKg": round(hus_co2, 2) if hus_kendt else None,
                "bilKg": round(b["co2Kg"], 2) if b else None,
                # Kun måneder, hvor næsten alt er talt, kan sammenlignes.
                "helt": (hus is None or (hus_kendt and v["co2Kwh"] >= 0.95 * v["kwh"]))
                and (b is None or b["co2Kwh"] >= 0.95 * b["kwh"]),
            }
            if hus_kendt or bil_kendt
            else None,
        }

    maaneder = sorted({denne, *af_hus, *(bil or {})})[-VIS_MAANEDER:]
    return {
        "format": FORMAT,
        "harMaaler": hus is not None,
        "siden": hus.d["siden"] if hus else None,
        "bilSiden": bil_siden,
        "maaneder": [raekke(m) for m in maaneder],
    }
