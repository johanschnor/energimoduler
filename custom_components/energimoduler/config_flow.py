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
from homeassistant.data_entry_flow import section
from homeassistant.helpers import selector

from .bil import forslag
from .const import (
    BIL,
    CONF_BIL,
    CONF_ENERGI,
    CONF_FASTPRIS,
    CONF_LADER,
    CONF_MOMS,
    CONF_NAVN,
    CONF_OMRAADE,
    CONF_STED,
    CONF_TILLAEG,
    DOMAIN,
    HUSSTAND,
    OEKONOMI,
    OMRAADER,
    STANDARD_MOMS,
    STANDARD_TILLAEG,
)
from .coordinator import EnergimodulerEntry
from .oekonomi import KONTANT, LAAN, LEASING, POSTER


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
        """Bil, elmåler og økonomi tilføjes under det område, hvor de hører til."""
        return {BIL: BilFlow, HUSSTAND: HusstandFlow, OEKONOMI: OekonomiFlow}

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


def _tal(enhed: str, maks: float) -> selector.NumberSelector:
    return selector.NumberSelector(
        selector.NumberSelectorConfig(
            min=0,
            max=maks,
            step="any",
            mode=selector.NumberSelectorMode.BOX,
            unit_of_measurement=enhed,
        )
    )


BIL_SKEMA = vol.Schema(
    {
        vol.Required(CONF_NAVN): selector.TextSelector(),
        vol.Required(CONF_ENERGI): _entitet(domain="sensor", device_class="energy"),
        vol.Optional(CONF_LADER): _entitet(domain=["binary_sensor", "sensor", "switch", "input_boolean"]),
        vol.Optional(CONF_STED): _entitet(
            domain=["device_tracker", "person", "binary_sensor", "input_boolean"]
        ),
        vol.Optional(CONF_FASTPRIS): _tal("kr./kWh", 20),
    }
)

HUSSTAND_SKEMA = vol.Schema(
    {
        vol.Required(CONF_ENERGI): _entitet(domain="sensor", device_class="energy"),
        vol.Optional(CONF_FASTPRIS): _tal("kr./kWh", 20),
    }
)


class _Trin(ConfigSubentryFlow):
    """Ét skema, der både kan tilføje og rette."""

    def _skema(self) -> vol.Schema:
        raise NotImplementedError

    def _forslag(self) -> dict[str, Any]:
        """Det, felterne er udfyldt med, når der tilføjes."""
        return {}

    def _titel(self, svar: dict[str, Any]) -> str:
        return svar[CONF_NAVN]

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        """Tilføj."""
        return self._trin("user", user_input, self._forslag())

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """Ret. Loggen beholdes."""
        return self._trin("reconfigure", user_input, dict(self._get_reconfigure_subentry().data))

    def _trin(
        self, trin: str, user_input: dict[str, Any] | None, udfyldt: dict[str, Any]
    ) -> SubentryFlowResult:
        ret = trin == "reconfigure"
        fejl: dict[str, str] = {}
        if user_input is not None:
            fejl = self._tjek_navn(user_input, self._reconfigure_subentry_id if ret else None)
            if not fejl and ret:
                return self.async_update_and_abort(
                    self._get_entry(),
                    self._get_reconfigure_subentry(),
                    title=self._titel(user_input),
                    data=user_input,
                )
            if not fejl:
                return self.async_create_entry(title=self._titel(user_input), data=user_input)
        return self.async_show_form(
            step_id=trin,
            data_schema=self.add_suggested_values_to_schema(self._skema(), user_input or udfyldt),
            errors=fejl,
        )

    def _tjek_navn(self, svar: dict[str, Any], egen: str | None) -> dict[str, str]:
        """Kortene finder bilen på navnet, så det må kun bruges én gang."""
        if CONF_NAVN not in svar:
            return {}
        svar[CONF_NAVN] = navn = svar[CONF_NAVN].strip()
        if not navn:
            return {CONF_NAVN: "navn_mangler"}
        brugt = any(
            sub.data[CONF_NAVN].casefold() == navn.casefold()
            for entry in self.hass.config_entries.async_entries(DOMAIN)
            for sid, sub in entry.subentries.items()
            if sid != egen and sub.subentry_type == self._subentry_type
        )
        return {CONF_NAVN: "navn_brugt"} if brugt else {}


class BilFlow(_Trin):
    """Vælg de sensorer, bilen eller ladeboksen har i forvejen."""

    def _skema(self) -> vol.Schema:
        return BIL_SKEMA

    def _forslag(self) -> dict[str, Any]:
        return forslag(self.hass)


class HusstandFlow(_Trin):
    """Vælg elmålerens sensor. Der er én elmåler i et område."""

    def _skema(self) -> vol.Schema:
        return HUSSTAND_SKEMA

    def _titel(self, svar: dict[str, Any]) -> str:
        return "Husstand"

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        """Tilføj, hvis der ikke er en i forvejen."""
        if any(s.subentry_type == HUSSTAND for s in self._get_entry().subentries.values()):
            return self.async_abort(reason="already_configured")
        return await super().async_step_user(user_input)


class OekonomiFlow(_Trin):
    """Brugerens egne tal. Alt andet end navnet er valgfrit."""

    def _biler(self) -> dict[str, str]:
        return {
            sid: s.title for sid, s in self._get_entry().subentries.items() if s.subentry_type == BIL
        }

    def _forslag(self) -> dict[str, Any]:
        biler = self._biler()
        # Er der kun én bil, er det den.
        return {CONF_NAVN: next(iter(biler.values())), CONF_BIL: next(iter(biler))} if len(biler) == 1 else {}

    def _skema(self) -> vol.Schema:
        biler = [selector.SelectOptionDict(value=sid, label=n) for sid, n in self._biler().items()]
        kr = _tal("kr.", 50_000_000)
        felter: dict[str, dict] = {
            gruppe: {vol.Optional(post): kr for post in poster} for gruppe, poster in POSTER.items()
        }
        felter["anskaffelse"] = {
            vol.Required("finansiering", default=KONTANT): selector.SelectSelector(
                selector.SelectSelectorConfig(
                    options=[KONTANT, LAAN, LEASING], translation_key="finansiering"
                )
            ),
            vol.Optional("koebspris"): kr,
            vol.Optional("koebsdato"): selector.DateSelector(),
            vol.Optional("afskrivning"): _tal("%", 99),
            **felter["anskaffelse"],
        }
        return vol.Schema(
            {
                vol.Required(CONF_NAVN): selector.TextSelector(),
                **(
                    {vol.Optional(CONF_BIL): selector.SelectSelector(selector.SelectSelectorConfig(options=biler))}
                    if biler
                    else {}
                ),
                vol.Optional("km_aar"): _tal("km", 500_000),
                **{vol.Required(g): section(vol.Schema(f), {"collapsed": False}) for g, f in felter.items()},
            }
        )

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """Ret. En bil, der er slettet, foreslås ikke igen."""
        udfyldt = dict(self._get_reconfigure_subentry().data)
        if udfyldt.get(CONF_BIL) not in self._biler():
            udfyldt.pop(CONF_BIL, None)
        return self._trin("reconfigure", user_input, udfyldt)
