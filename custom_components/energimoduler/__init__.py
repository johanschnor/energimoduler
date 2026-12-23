"""Energimoduler: små moduler om elpris, CO2 og produktion til dashboardet."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

from homeassistant.components.frontend import add_extra_js_url
from homeassistant.components.http import StaticPathConfig
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.event import async_track_time_change
from homeassistant.helpers.typing import ConfigType

from .api import HjemView
from .bil import lager
from .const import DOMAIN, SIGNAL_BIL, SIGNAL_DATA, VERSION
from .coordinator import EnergiCoordinator, EnergimodulerEntry
from .websocket import registrer

PLATFORMS = [Platform.SENSOR]
CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Kortene og deres forbindelse. Sker én gang, uanset antal områder."""
    # Versionen står i stien, så browseren aldrig blander gamle og nye filer.
    sti = f"/{DOMAIN}/{VERSION}"
    await hass.http.async_register_static_paths(
        [StaticPathConfig(sti, str(Path(__file__).parent / "frontend"), True)]
    )
    add_extra_js_url(hass, f"{sti}/energimoduler.js")
    registrer(hass)
    hass.http.register_view(HjemView)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: EnergimodulerEntry) -> bool:
    """Ét prisområde."""
    coordinator = EnergiCoordinator(hass, entry)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    await coordinator.biler.start()

    @callback
    def send() -> None:
        async_dispatcher_send(hass, SIGNAL_DATA)

    @callback
    def ny_time(_: datetime) -> None:
        # "Lige nu" skifter på klokkeslættet, også når der ikke er hentet nyt.
        coordinator.async_update_listeners()

    entry.async_on_unload(coordinator.async_add_listener(send))
    entry.async_on_unload(async_track_time_change(hass, ny_time, minute=0, second=0))
    entry.async_on_unload(entry.add_update_listener(_genindlaes))

    @callback
    def klar() -> None:
        # Kortene spørger kun områder, der er klar, og det er området først efter opsætningen.
        if entry.state is ConfigEntryState.LOADED:
            send()
            async_dispatcher_send(hass, SIGNAL_BIL)

    entry.async_on_unload(entry.async_on_state_change(klar))
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def _genindlaes(hass: HomeAssistant, entry: EnergimodulerEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: EnergimodulerEntry) -> bool:
    """Fjern området igen."""
    if not await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        return False
    await entry.runtime_data.biler.gem_nu()
    return True


async def async_remove_entry(hass: HomeAssistant, entry: EnergimodulerEntry) -> None:
    """Slet ladeloggene sammen med området."""
    await lager(hass, entry.entry_id).async_remove()
