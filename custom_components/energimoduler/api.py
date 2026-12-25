"""De samme tal over almindelig HTTP, til widgets på telefonen. Kræver en adgangsnøgle."""

from __future__ import annotations

from aiohttp import web
from homeassistant.components.http import KEY_HASS, HomeAssistantView

from .const import DOMAIN
from .websocket import data_for_bil, data_for_husstand, data_for_ladninger, data_for_oekonomi


class HjemView(HomeAssistantView):
    """Bilen og husstanden. Home Assistant afviser selv kald uden en gyldig nøgle."""

    url = f"/api/{DOMAIN}/{{slags}}"
    name = f"api:{DOMAIN}"

    async def get(self, request: web.Request, slags: str) -> web.Response:
        """Tallene, som kortene får dem."""
        hass, bil = request.app[KEY_HASS], request.query.get("bil")
        if slags == "bil":
            return self.json(data_for_bil(hass, bil))
        if slags == "husstand":
            return self.json(data_for_husstand(hass))
        if slags == "oekonomi":
            return self.json(data_for_oekonomi(hass, bil))
        if slags == "ladninger":
            return self.json(data_for_ladninger(hass))
        return self.json_message("findes ikke", 404)
