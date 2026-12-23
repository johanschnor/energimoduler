"""Home Assistants forbindelse til Energinet."""

from __future__ import annotations

from aiohttp import ClientError, ClientTimeout
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .energinet import EnerginetFejl, Http


def http(hass: HomeAssistant) -> Http:
    """Hent en adresse gennem Home Assistants egen forbindelse."""
    session = async_get_clientsession(hass)

    async def hent(url: str) -> tuple[int, str | None, str]:
        try:
            async with session.get(url, timeout=ClientTimeout(total=30)) as svar:
                return svar.status, svar.headers.get("Retry-After"), await svar.text()
        except (ClientError, TimeoutError) as fejl:
            raise EnerginetFejl(repr(fejl)) from fejl

    return hent
