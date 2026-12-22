"""Opsætning: vælg prisområde, og hvordan prisen vises."""

from __future__ import annotations

from typing import Any

import voluptuous as vol
from homeassistant.config_entries import ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.core import callback
from homeassistant.helpers import selector

from .const import (
    CONF_MOMS,
    CONF_OMRAADE,
    CONF_TILLAEG,
    DOMAIN,
    OMRAADER,
    STANDARD_MOMS,
    STANDARD_TILLAEG,
)
from .coordinator import EnergimodulerEntry


def _prisfelter(valg: dict[str, Any]) -> dict:
    return {
        vol.Required(CONF_MOMS, default=valg.get(CONF_MOMS, STANDARD_MOMS)): bool,
        vol.Required(CONF_TILLAEG, default=valg.get(CONF_TILLAEG, STANDARD_TILLAEG)): (
            selector.NumberSelector(
                selector.NumberSelectorConfig(
                    min=0,
                    max=10,
                    step="any",
                    mode=selector.NumberSelectorMode.BOX,
                    unit_of_measurement="kr./kWh",
                )
            )
        ),
    }


class EnergimodulerConfigFlow(ConfigFlow, domain=DOMAIN):
    """Ét område ad gangen."""

    VERSION = 1

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Det eneste trin."""
        if user_input is not None:
            omraade = user_input.pop(CONF_OMRAADE).upper()
            await self.async_set_unique_id(omraade)
            self._abort_if_unique_id_configured()
            return self.async_create_entry(
                title=f"Elnettet {omraade}", data={CONF_OMRAADE: omraade}, options=user_input
            )
        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema(
                {
                    # Home Assistant kræver små bogstaver i nøglerne til oversættelserne.
                    vol.Required(CONF_OMRAADE, default=OMRAADER[0].lower()): selector.SelectSelector(
                        selector.SelectSelectorConfig(
                            options=[o.lower() for o in OMRAADER],
                            translation_key=CONF_OMRAADE,
                        )
                    ),
                    **_prisfelter({}),
                }
            ),
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: EnergimodulerEntry) -> OptionsFlow:
        """Moms og tillæg kan ændres bagefter."""
        return EnergimodulerOptionsFlow()


class EnergimodulerOptionsFlow(OptionsFlow):
    """Ret prisens visning."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Det eneste trin."""
        if user_input is not None:
            return self.async_create_entry(data=user_input)
        return self.async_show_form(
            step_id="init",
            data_schema=vol.Schema(_prisfelter(dict(self.config_entry.options))),
        )
