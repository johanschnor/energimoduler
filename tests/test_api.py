"""Tallene til widgets på telefonen."""

from http import HTTPStatus

from .test_bil import _lad, entry  # noqa: F401
from .test_integration import energinet  # noqa: F401


async def test_kraever_noegle(hass, entry, hass_client_no_auth):  # noqa: F811
    klient = await hass_client_no_auth()
    for slags in ("bil", "husstand", "oekonomi", "ukendt"):
        assert (await klient.get(f"/api/energimoduler/{slags}")).status == HTTPStatus.UNAUTHORIZED


async def test_samme_tal_som_kortene(hass, entry, freezer, hass_client):  # noqa: F811
    await _lad(hass, freezer, 30)
    klient = await hass_client()

    async def hent(sti):
        return await (await klient.get(f"/api/energimoduler/{sti}")).json()

    bil = await hent("bil")
    assert bil["format"] == 1 and bil["ladninger"] and bil == await hent("bil?bil=tesla")
    assert await hent("bil?bil=findes-ikke") == {"fejl": "ingen_bil"}
    assert (await hent("husstand"))["maaneder"][-1]["samletKwh"] == {"hus": None, "bil": bil["maaned"]["kwh"]}
    assert await hent("oekonomi") == {"fejl": "ingen_oekonomi"}
    assert (await klient.get("/api/energimoduler/ukendt")).status == HTTPStatus.NOT_FOUND
