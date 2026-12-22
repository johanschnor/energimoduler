"""Sender dataformatet til kortene, hver gang der er nyt."""

from __future__ import annotations

from typing import Any

import voluptuous as vol
from homeassistant.components import websocket_api
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect

from .const import CONF_OMRAADE, DOMAIN, OMRAADER, SIGNAL_DATA


@callback
def registrer(hass: HomeAssistant) -> None:
    """Tilføj kommandoen."""
    websocket_api.async_register_command(hass, abonner)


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
