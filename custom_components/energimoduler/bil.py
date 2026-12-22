"""Følger de sensorer, brugeren har valgt for sin bil og sin elmåler, og fører loggene."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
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

from .beregn import DANSK_TID
from .const import (
    BIL,
    CONF_BIL,
    CONF_ENERGI,
    CONF_FASTPRIS,
    CONF_LADER,
    CONF_NAVN,
    CONF_STED,
    DOMAIN,
    HUSSTAND,
    OEKONOMI,
    SIGNAL_BIL,
)
from .husstand import VIS_MAANEDER, Husstand, byg, maaned_af
from .ladelog import Ladelog
from .oekonomi import beregn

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


async def historik(hass: HomeAssistant, entity_id: str, nu: datetime) -> dict[str, float]:
    """kWh pr. måned fra Home Assistants egen statistik, også fra før vi begyndte."""
    if "recorder" not in hass.config.components:
        return {}
    from homeassistant.components.recorder import get_instance
    from homeassistant.components.recorder.statistics import statistics_during_period

    start = nu.astimezone(DANSK_TID).replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    for _ in range(VIS_MAANEDER - 1):
        start = (start - timedelta(days=1)).replace(day=1)
    data = await get_instance(hass).async_add_executor_job(
        statistics_during_period,
        hass,
        start.astimezone(UTC),
        None,
        {entity_id},
        "month",
        {"energy": UnitOfEnergy.KILO_WATT_HOUR},
        {"change"},
    )
    return {
        maaned_af(dt_util.utc_from_timestamp(r["start"])): r["change"]
        for r in data.get(entity_id, [])
        if r.get("change") is not None
    }


def lager(hass: HomeAssistant, entry_id: str) -> Store[dict[str, Any]]:
    """Filen med loggene."""
    return Store(hass, 1, f"{DOMAIN}.ladelog.{entry_id}")


class Biler:
    """Biler, elmåler og økonomi i ét prisområde. Loggene ligger i samme fil."""

    def __init__(self, hass: HomeAssistant, entry: Any) -> None:
        self.hass = hass
        self.entry = entry
        self.biler: dict[str, Bil] = {}
        self.hus: dict[str, Hus] = {}
        self._store = lager(hass, entry.entry_id)
        self._venter = False

    @property
    def _alle(self) -> dict[str, Bil | Hus]:
        return {**self.biler, **self.hus}

    async def start(self) -> None:
        """Hent loggene, og begynd at lytte."""
        gemt = await self._store.async_load() or {}
        for sid, sub in self.entry.subentries.items():
            if sub.subentry_type == BIL:
                self.biler[sid] = Bil(self, dict(sub.data), gemt.get(sid))
            elif sub.subentry_type == HUSSTAND:
                self.hus[sid] = Hus(self, dict(sub.data), gemt.get(sid))
        for hus in self.hus.values():
            if hus.log.ny:
                hus.log.saet_historik(
                    await historik(self.hass, hus.valg[CONF_ENERGI], dt_util.utcnow())
                )
        for ting in self._alle.values():
            ting.start()
        self.entry.async_on_unload(self.entry.runtime_data.async_add_listener(self._ny_tid))
        if gemt or self._alle:
            self.gem()  # nye er med, og fjernede er væk

    @callback
    def _ny_tid(self) -> None:
        for ting in self._alle.values():
            ting.ny_tid()
        if self._alle:
            self.gem()

    @callback
    def _data(self) -> dict[str, Any]:
        self._venter = False
        return {sid: ting.log.d for sid, ting in self._alle.items()}

    @callback
    def gem(self) -> None:
        """Gem inden for et minut. Et nyt kald må ikke skubbe det, der allerede venter."""
        if not self._venter:
            self._venter = True
            self._store.async_delay_save(self._data, GEM_EFTER)

    async def gem_nu(self) -> None:
        """Før området lukkes."""
        await self._store.async_save(self._data())

    @callback
    def husstand(self) -> dict[str, Any] | None:
        """Elmåler og biler lagt sammen måned for måned. None uden nogen af dem."""
        if not self._alle:
            return None
        hus = next(iter(self.hus.values()), None)
        bil: dict[str, dict[str, float]] = {}
        for b in self.biler.values():
            for m, felter in b.log.pr_maaned().items():
                maal = bil.setdefault(m, dict.fromkeys(felter, 0.0))
                for felt, v in felter.items():
                    maal[felt] += v
        d = self.entry.runtime_data.data
        return {
            "fastpris": hus.valg.get(CONF_FASTPRIS) if hus else None,
            "pris": d["pris"],
            "kilde": d["kilde"],
            **byg(
                dt_util.utcnow(),
                hus.log if hus else None,
                bil if self.biler else None,
                min((b.log.d["siden"] for b in self.biler.values()), default=None),
            ),
        }

    @callback
    def oekonomier(self) -> dict[str, dict[str, Any]]:
        """Bilernes økonomi efter navn. Regnes ud, når kortet spørger."""
        ud = {}
        for sub in self.entry.subentries.values():
            if sub.subentry_type == OEKONOMI:
                bil = self.biler.get(sub.data.get(CONF_BIL))
                nu = dt_util.utcnow()
                maalt = bil.log.sidste_maaned(nu, bil.valg.get(CONF_FASTPRIS)) if bil else None
                ud[sub.data[CONF_NAVN]] = {
                    "navn": sub.data[CONF_NAVN],
                    "harBil": bil is not None,
                    **beregn(dict(sub.data), maalt, nu.astimezone(DANSK_TID).date()),
                }
        return ud


class Foelger[Log: Ladelog | Husstand]:
    """Følger en tæller i kWh."""

    log: Log
    felter = (CONF_ENERGI,)

    def __init__(self, biler: Biler, valg: dict[str, Any]) -> None:
        self._biler = biler
        self.hass = biler.hass
        self.valg = valg
        self._sendt: tuple[Any, ...] = ()

    @property
    def _fastpris(self) -> float | None:
        return self.valg.get(CONF_FASTPRIS)

    def _state(self, felt: str) -> State | None:
        return self.hass.states.get(self.valg[felt]) if self.valg.get(felt) else None

    def _kan_ses(self) -> tuple[Any, ...]:
        """Det, der kan ses på kortene. Tælleren selv kan skifte hvert 10. sekund."""
        raise NotImplementedError

    def _log_maal(self, kwh: float, nu: datetime, uaendret_til: datetime | None) -> None:
        raise NotImplementedError

    @callback
    def start(self) -> None:
        """Læs, hvad der er sket, mens vi var væk, og følg med herfra."""
        nu = dt_util.utcnow()
        self._priser(nu)
        self.log.saet_maaler(self.valg[CONF_ENERGI])
        self._maal(self._state(CONF_ENERGI), None, nu)
        self._sendt = self._kan_ses()
        ids = [self.valg[f] for f in self.felter if self.valg.get(f)]
        self._biler.entry.async_on_unload(
            async_track_state_change_event(self.hass, ids, self._aendret)
        )

    def _priser(self, nu: datetime) -> None:
        self.log.saet_timer(self._biler.entry.runtime_data.data["timer"], nu)

    @callback
    def _maal(self, ny: State | None, gammel: State | None, nu: datetime) -> None:
        kwh = laes_kwh(ny)
        if kwh is not None:
            self._log_maal(kwh, nu, gammel.last_reported if laes_kwh(gammel) is not None else None)

    @callback
    def _andet_felt(self, entity_id: str, ny: State | None, nu: datetime) -> bool:
        """Om ændringen kom fra en anden sensor end tælleren."""
        return False

    @callback
    def _aendret(self, event: Event[EventStateChangedData]) -> None:
        nu = dt_util.utcnow()
        ny, gammel = event.data["new_state"], event.data["old_state"]
        if not self._andet_felt(event.data["entity_id"], ny, nu):
            self._maal(ny, gammel, nu)
        self._biler.gem()
        self._send()

    @callback
    def _ryd_op(self, nu: datetime) -> None:
        self.log.ryd_op()

    @callback
    def ny_tid(self) -> None:
        """Hvert femte minut: nye priser, og er noget slut?"""
        nu = dt_util.utcnow()
        self._priser(nu)
        self._ryd_op(nu)
        self._send()

    @callback
    def _send(self) -> None:
        nyt = self._kan_ses()
        if nyt != self._sendt:
            self._sendt = nyt
            async_dispatcher_send(self.hass, SIGNAL_BIL)


class Bil(Foelger[Ladelog]):
    """Én bil."""

    felter = (CONF_ENERGI, CONF_LADER)

    def __init__(self, biler: Biler, valg: dict[str, Any], gemt: dict[str, Any] | None) -> None:
        super().__init__(biler, valg)
        self.navn: str = valg[CONF_NAVN]
        self.log = Ladelog(gemt, nu=dt_util.utcnow())

    def _sted(self) -> str:
        # Uden en sensor for stedet er det en ladeboks derhjemme.
        return laes_sted(self._state(CONF_STED)) if self.valg.get(CONF_STED) else "hjemme"

    @callback
    def start(self) -> None:
        """Ladestatus skal være læst før tælleren."""
        if state := self._state(CONF_LADER):
            nu = dt_util.utcnow()
            self.log.saet_lader(laes_lader(state), min(state.last_changed, nu))
        super().start()

    def _log_maal(self, kwh: float, nu: datetime, uaendret_til: datetime | None) -> None:
        self.log.maal(
            kwh, nu, uaendret_til=uaendret_til, sted=self._sted(), fastpris=self._fastpris
        )

    @callback
    def _andet_felt(self, entity_id: str, ny: State | None, nu: datetime) -> bool:
        if entity_id != self.valg.get(CONF_LADER):
            return False
        self.log.saet_lader(laes_lader(ny), nu)
        return True

    @callback
    def _ryd_op(self, nu: datetime) -> None:
        self.log.ryd_op(nu, self._fastpris)

    def _kan_ses(self) -> tuple[Any, ...]:
        d = self.data()
        m = d["maaned"]
        raekker = tuple((l["start"], l["sted"], l.get("igang")) for l in d["ladninger"])
        return m["maaned"], m["antal"], round(m["kwh"], 1), raekker

    @callback
    def data(self) -> dict[str, Any]:
        """Bilens del af dataformatet."""
        d = self._biler.entry.runtime_data.data
        return {
            "navn": self.navn,
            "stedKendt": bool(self.valg.get(CONF_STED)),
            "fastpris": self._fastpris,
            "pris": d["pris"],
            "kilde": d["kilde"],
            **self.log.oversigt(dt_util.utcnow(), self._fastpris),
        }


class Hus(Foelger[Husstand]):
    """Husstandens elmåler."""

    def __init__(self, biler: Biler, valg: dict[str, Any], gemt: dict[str, Any] | None) -> None:
        super().__init__(biler, valg)
        self.log = Husstand(gemt, nu=dt_util.utcnow())

    def _log_maal(self, kwh: float, nu: datetime, uaendret_til: datetime | None) -> None:
        self.log.maal(kwh, nu, uaendret_til=uaendret_til, fastpris=self._fastpris)

    def _kan_ses(self) -> tuple[Any, ...]:
        m = maaned_af(dt_util.utcnow())
        return m, round(self.log.d["maaneder"].get(m, {}).get("kwh", 0))
