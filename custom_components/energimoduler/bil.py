"""Følger de sensorer, brugeren har valgt for sin bil, og fører ladeloggen."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from homeassistant.const import ATTR_UNIT_OF_MEASUREMENT, STATE_ON, UnitOfEnergy
from homeassistant.core import Event, EventStateChangedData, HomeAssistant, State, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.event import async_track_state_change_event
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util
from homeassistant.util.unit_conversion import EnergyConverter

from .const import CONF_ENERGI, CONF_FASTPRIS, CONF_LADER, CONF_NAVN, CONF_STED, DOMAIN, SIGNAL_BIL
from .ladelog import Ladelog

GEM_EFTER = 60  # sekunder
UKENDT = ("unknown", "unavailable", "")
# Clevers uofficielle integration: https://github.com/ham-der-udvikleren/clever-home-assistant
CLEVER = {
    CONF_ENERGI: ("sensor", "clever_live_status_live_energy_delivered"),
    CONF_LADER: ("binary_sensor", "clever_live_status_is_charging"),
}


@callback
def forslag(hass: HomeAssistant) -> dict[str, str]:
    """Clevers sensorer, hvis de findes i huset."""
    register = er.async_get(hass)
    fundet = {f: register.async_get_entity_id(d, "clever", uid) for f, (d, uid) in CLEVER.items()}
    return {f: e for f, e in fundet.items() if e} if fundet[CONF_ENERGI] else {}


def laes_kwh(state: State | None) -> float | None:
    """Tælleren i kWh, uanset om den måler i Wh, kWh eller MWh."""
    if state is None or state.state in UKENDT:
        return None
    try:
        enhed = state.attributes.get(ATTR_UNIT_OF_MEASUREMENT)
        v = EnergyConverter.convert(float(state.state), enhed, UnitOfEnergy.KILO_WATT_HOUR)
    except (ValueError, HomeAssistantError):
        return None  # ikke et tal, eller ikke en enhed for energi
    return v if 0 <= v < float("inf") else None


def laes_lader(state: State | None) -> bool | None:
    """Om bilen lader. Boksene bruger hver deres ord, men de ender på det samme."""
    if state is None or state.state in UKENDT:
        return None
    v = state.state.lower()
    return v in (STATE_ON, "charging", "lader", "oplader") or v.endswith("connected_charging")


def laes_sted(state: State | None) -> str:
    """hjemme, ude eller ukendt."""
    if state is None or state.state in UKENDT:
        return "ukendt"
    return "hjemme" if state.state in ("home", STATE_ON) else "ude"


class Biler:
    """Alle biler i ét prisområde. Deres logge ligger i samme fil."""

    def __init__(self, hass: HomeAssistant, entry: Any) -> None:
        self.hass = hass
        self.entry = entry
        self.biler: dict[str, Bil] = {}
        self._store = lager(hass, entry.entry_id)
        self._venter = False

    async def start(self) -> None:
        """Hent loggene, og begynd at lytte."""
        gemt = await self._store.async_load() or {}
        for sid, sub in self.entry.subentries.items():
            self.biler[sid] = Bil(self, dict(sub.data), gemt.get(sid))
        for bil in self.biler.values():
            bil.start()
        self.entry.async_on_unload(self.entry.runtime_data.async_add_listener(self._ny_tid))
        if gemt or self.biler:
            self.gem()  # en ny bil er med, og en fjernet er væk

    @callback
    def _ny_tid(self) -> None:
        for bil in self.biler.values():
            bil.ny_tid()
        if self.biler:
            self.gem()

    @callback
    def _data(self) -> dict[str, Any]:
        self._venter = False
        return {sid: bil.log.d for sid, bil in self.biler.items()}

    @callback
    def gem(self) -> None:
        """Gem inden for et minut. Et nyt kald må ikke skubbe det, der allerede venter."""
        if not self._venter:
            self._venter = True
            self._store.async_delay_save(self._data, GEM_EFTER)

    async def gem_nu(self) -> None:
        """Før området lukkes."""
        await self._store.async_save(self._data())


def lager(hass: HomeAssistant, entry_id: str) -> Store[dict[str, Any]]:
    """Filen med loggene."""
    return Store(hass, 1, f"{DOMAIN}.ladelog.{entry_id}")


class Bil:
    """Én bil."""

    def __init__(self, biler: Biler, valg: dict[str, Any], gemt: dict[str, Any] | None) -> None:
        self._biler = biler
        self.hass = biler.hass
        self.valg = valg
        self.navn: str = valg[CONF_NAVN]
        self.log = Ladelog(gemt, nu=dt_util.utcnow())
        self._sendt: tuple[Any, ...] = ()

    @property
    def _fastpris(self) -> float | None:
        return self.valg.get(CONF_FASTPRIS)

    def _state(self, felt: str) -> State | None:
        return self.hass.states.get(self.valg[felt]) if self.valg.get(felt) else None

    def _sted(self) -> str:
        # Uden en sensor for stedet er det en ladeboks derhjemme.
        return laes_sted(self._state(CONF_STED)) if self.valg.get(CONF_STED) else "hjemme"

    @callback
    def start(self) -> None:
        """Læs, hvad der er sket, mens vi var væk, og følg med herfra."""
        nu = dt_util.utcnow()
        self._priser(nu)
        if state := self._state(CONF_LADER):
            self.log.saet_lader(laes_lader(state), min(state.last_changed, nu))
        self._maal(self._state(CONF_ENERGI), None, nu)
        self._sendt = self._kan_ses()
        ids = [self.valg[f] for f in (CONF_ENERGI, CONF_LADER) if self.valg.get(f)]
        self._biler.entry.async_on_unload(
            async_track_state_change_event(self.hass, ids, self._aendret)
        )

    def _priser(self, nu: datetime) -> None:
        self.log.saet_timer(self._biler.entry.runtime_data.data["timer"], nu)

    @callback
    def _maal(self, ny: State | None, gammel: State | None, nu: datetime) -> None:
        kwh = laes_kwh(ny)
        if kwh is None:
            return
        self.log.maal(
            kwh,
            nu,
            uaendret_til=gammel.last_reported if laes_kwh(gammel) is not None else None,
            sted=self._sted(),
            fastpris=self._fastpris,
        )

    @callback
    def _aendret(self, event: Event[EventStateChangedData]) -> None:
        nu = dt_util.utcnow()
        ny, gammel = event.data["new_state"], event.data["old_state"]
        if event.data["entity_id"] == self.valg.get(CONF_LADER):
            self.log.saet_lader(laes_lader(ny), nu)
        else:
            self._maal(ny, gammel, nu)
        self._biler.gem()
        self._send()

    @callback
    def ny_tid(self) -> None:
        """Hvert femte minut: nye priser, og er ladningen slut?"""
        nu = dt_util.utcnow()
        self._priser(nu)
        self.log.ryd_op(nu, self._fastpris)
        self._send()

    def _kan_ses(self) -> tuple[Any, ...]:
        """Det, der kan ses på kortene. Tælleren selv kan skifte hvert 10. sekund."""
        d = self.data()
        m = d["maaned"]
        raekker = tuple((l["start"], l["sted"], l.get("igang")) for l in d["ladninger"])
        return m["maaned"], m["antal"], round(m["kwh"], 1), raekker

    @callback
    def _send(self) -> None:
        nyt = self._kan_ses()
        if nyt != self._sendt:
            self._sendt = nyt
            async_dispatcher_send(self.hass, SIGNAL_BIL)

    @callback
    def data(self) -> dict[str, Any]:
        """Bilens del af dataformatet."""
        return {
            "navn": self.navn,
            "stedKendt": bool(self.valg.get(CONF_STED)),
            "fastpris": self._fastpris,
            "pris": self._biler.entry.runtime_data.data["pris"],
            **self.log.oversigt(dt_util.utcnow(), self._fastpris),
            "kilde": self._biler.entry.runtime_data.data["kilde"],
        }
