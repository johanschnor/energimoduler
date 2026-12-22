"""Opsætning: vælg prisområde, og hvordan prisen vises."""

from __future__ import annotations

from typing import Any

import voluptuous as vol
from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    ConfigSubentryFlow,
    OptionsFlow,
    SubentryFlowResult,
)
from homeassistant.core import callback
from homeassistant.helpers import selector

from .bil import forslag
from .const import (
    BIL,
    CONF_ENERGI,
    CONF_FASTPRIS,
    CONF_LADER,
    CONF_MOMS,
    CONF_NAVN,
    CONF_OMRAADE,
    CONF_STED,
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

    @classmethod
    @callback
    def async_get_supported_subentry_types(
        cls, config_entry: ConfigEntry
    ) -> dict[str, type[ConfigSubentryFlow]]:
        """Biler tilføjes under det område, hvor de lader."""
        return {BIL: BilFlow}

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


def _entitet(**filter_: Any) -> selector.EntitySelector:
    return selector.EntitySelector(selector.EntitySelectorConfig(filter=filter_))


BIL_SKEMA = vol.Schema(
    {
        vol.Required(CONF_NAVN): selector.TextSelector(),
        vol.Required(CONF_ENERGI): _entitet(domain="sensor", device_class="energy"),
        vol.Optional(CONF_LADER): _entitet(domain=["binary_sensor", "sensor", "switch", "input_boolean"]),
        vol.Optional(CONF_STED): _entitet(
            domain=["device_tracker", "person", "binary_sensor", "input_boolean"]
        ),
        vol.Optional(CONF_FASTPRIS): selector.NumberSelector(
            selector.NumberSelectorConfig(
                min=0,
                max=20,
                step="any",
                mode=selector.NumberSelectorMode.BOX,
                unit_of_measurement="kr./kWh",
            )
        ),
    }
)


class BilFlow(ConfigSubentryFlow):
    """Vælg de sensorer, bilen eller ladeboksen har i forvejen."""

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        """Ny bil."""
        return self._trin("user", user_input, forslag(self.hass))

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """Ret en bil. Loggen beholdes."""
        return self._trin("reconfigure", user_input, dict(self._get_reconfigure_subentry().data))

    def _trin(
        self, trin: str, user_input: dict[str, Any] | None, udfyldt: dict[str, Any]
    ) -> SubentryFlowResult:
        ret = trin == "reconfigure"
        fejl: dict[str, str] = {}
        if user_input is not None:
            user_input[CONF_NAVN] = user_input[CONF_NAVN].strip()
            if not user_input[CONF_NAVN]:
                fejl[CONF_NAVN] = "navn_mangler"
            elif self._navn_brugt(user_input[CONF_NAVN], self._reconfigure_subentry_id if ret else None):
                fejl[CONF_NAVN] = "navn_brugt"
            elif ret:
                return self.async_update_and_abort(
                    self._get_entry(),
                    self._get_reconfigure_subentry(),
                    title=user_input[CONF_NAVN],
                    data=user_input,
                )
            else:
                return self.async_create_entry(title=user_input[CONF_NAVN], data=user_input)
        return self.async_show_form(
            step_id=trin,
            data_schema=self.add_suggested_values_to_schema(BIL_SKEMA, user_input or udfyldt),
            errors=fejl,
        )

    def _navn_brugt(self, navn: str, egen: str | None) -> bool:
        """Kortene finder bilen på navnet, så det må kun bruges én gang."""
        return any(
            sub.data[CONF_NAVN].casefold() == navn.casefold()
            for entry in self.hass.config_entries.async_entries(DOMAIN)
            for sid, sub in entry.subentries.items()
            if sid != egen
        )
