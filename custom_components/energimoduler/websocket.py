"""Sender dataformatet til kortene, hver gang der er nyt."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any

import voluptuous as vol
from homeassistant.components import websocket_api
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.event import async_call_later
from homeassistant.util import dt as dt_util
from homeassistant.util.hass_dict import HassKey

from .const import CONF_OMRAADE, DOMAIN, OMRAADER, SIGNAL_BIL, SIGNAL_DATA
from .coordinator import LAGER
from .hentning import Lager
from .land import Land
from .net import http

LAND: HassKey[Land] = HassKey(f"{DOMAIN}_land")


@callback
def registrer(hass: HomeAssistant) -> None:
    """Tilføj kommandoerne."""
    hass.data[LAND] = Land(http(hass), hass.data.setdefault(LAGER, Lager()), dt_util.utcnow)
    for kommando in (
        abonner,
        abonner_bil,
        abonner_husstand,
        abonner_oekonomi,
        abonner_kommune,
        abonner_danmark,
    ):
        websocket_api.async_register_command(hass, kommando)


@callback
def data_for(hass: HomeAssistant, omraade: str | None) -> dict[str, Any]:
    """Tallene for et område, eller for det første, der er sat op."""
    entries = [
        e
        for e in hass.config_entries.async_entries(DOMAIN)
        if omraade is None or e.data[CONF_OMRAADE] == omraade
    ]
    if not entries:
        return {"fejl": "ikke_sat_op"}
    klar = [e for e in entries if e.state is ConfigEntryState.LOADED]
    if not klar or not klar[0].runtime_data.data:
        return {"fejl": "ingen_data"}
    return klar[0].runtime_data.data


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/abonner",
        vol.Optional("omraade"): vol.Any(None, vol.In(OMRAADER)),
    }
)
@callback
def abonner(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Send tallene nu og ved hver opdatering."""
    omraade = msg.get("omraade")

    @callback
    def send() -> None:
        connection.send_message(websocket_api.event_message(msg["id"], data_for(hass, omraade)))

    connection.subscriptions[msg["id"]] = async_dispatcher_connect(hass, SIGNAL_DATA, send)
    connection.send_result(msg["id"])
    send()


def _find(hass: HomeAssistant, find: Callable[[Any], Any], mangler: str) -> dict[str, Any]:
    """Det første, `find` finder i et område. Ellers hvorfor der ikke er noget."""
    entries = hass.config_entries.async_entries(DOMAIN)
    if not entries:
        return {"fejl": "ikke_sat_op"}
    klar = [e for e in entries if e.state is ConfigEntryState.LOADED]
    for e in klar:
        if (fundet := find(e.runtime_data.biler)) is not None:
            return fundet
    # Et område, der ikke er klar endnu, kan være det, der ledes efter.
    if any(e.subentries for e in entries if e not in klar):
        return {"fejl": "ingen_data"}
    return {"fejl": mangler}


def _med_navn(navn: str | None, alle: dict[str, Any]) -> Any:
    """Den med det navn, eller den første, hvis der ikke er bedt om et navn."""
    if not navn:
        return next(iter(alle.values()), None)
    return next((v for k, v in alle.items() if k.casefold() == navn.strip().casefold()), None)


@callback
def data_for_bil(hass: HomeAssistant, navn: str | None) -> dict[str, Any]:
    """Loggen for bilen med det navn, eller for den første, der er sat op."""

    def find(biler: Any) -> dict[str, Any] | None:
        bil = _med_navn(navn, {b.navn: b for b in biler.biler.values()})
        return bil.data() if bil else None

    return _find(hass, find, "ingen_bil")


@callback
def data_for_ladninger(hass: HomeAssistant) -> dict[str, Any]:
    """Alle bilers afsluttede ladninger, til flåden i den lokale udgave (docs/dataformat.md)."""
    return {
        "format": 1,
        "biler": [
            {
                "id": sid,
                "navn": bil.navn,
                "omraade": e.data[CONF_OMRAADE],
                "ladninger": [{f: l[f] for f in ("start", "slut", "kwh", "sted")} for l in bil.log.d["ladninger"]],
            }
            for e in hass.config_entries.async_entries(DOMAIN)
            if e.state is ConfigEntryState.LOADED
            for sid, bil in e.runtime_data.biler.biler.items()
        ],
    }


@callback
def _foelg(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
    signal: str,
    data: Callable[[], dict[str, Any]],
) -> None:
    """Send nu, og hver gang signalet kommer."""

    @callback
    def send() -> None:
        connection.send_message(websocket_api.event_message(msg["id"], data()))

    connection.subscriptions[msg["id"]] = async_dispatcher_connect(hass, signal, send)
    connection.send_result(msg["id"])
    send()


@websocket_api.websocket_command(
    {vol.Required("type"): f"{DOMAIN}/abonner_bil", vol.Optional("bil"): vol.Any(None, str)}
)
@callback
def abonner_bil(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Send bilens ladninger nu og ved hver ændring."""
    _foelg(hass, connection, msg, SIGNAL_BIL, lambda: data_for_bil(hass, msg.get("bil")))


@callback
def data_for_husstand(hass: HomeAssistant) -> dict[str, Any]:
    """Husstandens måneder."""
    return _find(hass, lambda biler: biler.husstand(), "ingen_maaler")


@callback
def data_for_oekonomi(hass: HomeAssistant, navn: str | None) -> dict[str, Any]:
    """Økonomien for bilen med det navn, eller for den første, der er udfyldt."""
    return _find(hass, lambda biler: _med_navn(navn, biler.oekonomier()), "ingen_oekonomi")


@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/abonner_husstand"})
@callback
def abonner_husstand(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Send husstandens forbrug nu og ved hver ændring."""
    _foelg(hass, connection, msg, SIGNAL_BIL, lambda: data_for_husstand(hass))


@websocket_api.websocket_command(
    {vol.Required("type"): f"{DOMAIN}/abonner_oekonomi", vol.Optional("bil"): vol.Any(None, str)}
)
@callback
def abonner_oekonomi(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Send bilens økonomi nu og ved hver ændring."""
    _foelg(hass, connection, msg, SIGNAL_DATA, lambda: data_for_oekonomi(hass, msg.get("bil")))


@callback
def _hent_igen(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
    hent: Callable[[], Awaitable[tuple[dict[str, Any], int]]],
) -> None:
    """Hent, send og prøv igen, så længe kortet er på skærmen."""
    stoppet = False
    ur: Callable[[], None] | None = None

    async def send(_: Any = None) -> None:
        nonlocal ur
        data, vent = await hent()
        if not stoppet:
            connection.send_message(websocket_api.event_message(msg["id"], data))
            ur = async_call_later(hass, vent, send)

    @callback
    def stop() -> None:
        nonlocal stoppet
        stoppet = True
        if ur:
            ur()

    connection.subscriptions[msg["id"]] = stop
    connection.send_result(msg["id"])
    hass.async_create_task(send())


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/abonner_kommune",
        vol.Optional("kommune"): vol.Any(None, vol.Match(r"^\d{3}$")),
    }
)
@callback
def abonner_kommune(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Send kommunens tal, og hent dem igen, når der kan være nye."""

    async def hent() -> tuple[dict[str, Any], int]:
        if not (kommune := msg.get("kommune")):
            return {"fejl": "ingen_kommune"}, 24 * 3600
        return await hass.data[LAND].kommune(kommune)

    _hent_igen(hass, connection, msg, hent)


@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/abonner_danmark"})
@callback
def abonner_danmark(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Send Danmarks elforbrug, og hent det igen, når der kan være nyt."""
    _hent_igen(hass, connection, msg, hass.data[LAND].danmark)
