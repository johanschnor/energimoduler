"""Tallene til widgets på telefonen."""

import asyncio
import json
import sys
from http import HTTPStatus
from pathlib import Path

from .test_bil import _lad, entry  # noqa: F401
from .test_integration import energinet  # noqa: F401


async def test_kraever_noegle(hass, entry, hass_client_no_auth):  # noqa: F811
    klient = await hass_client_no_auth()
    for slags in ("bil", "husstand", "oekonomi", "ladninger", "ukendt"):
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


async def test_ladninger_til_flaaden(hass, entry, freezer, hass_client):  # noqa: F811
    klient = await hass_client()

    async def hent():
        return (await (await klient.get("/api/energimoduler/ladninger")).json())["biler"]

    await _lad(hass, freezer, 30)
    (bil,) = await hent()
    assert (bil["navn"], bil["omraade"], bil["ladninger"]) == ("Tesla", "DK1", [])  # stadig i gang
    log = next(iter(entry.runtime_data.biler.biler.values())).log
    log.luk(None)
    (bil,) = await hent()
    assert set(bil["ladninger"][0]) == {"start", "slut", "kwh", "sted"} and bil["ladninger"][0]["sted"] == "hjemme"
    assert bil["id"] == next(iter(entry.subentries))


async def test_flaaden_kan_hente_dem(hass, entry, freezer, hass_client, hass_access_token):  # noqa: F811
    """Den lokale udgave henter fra Home Assistants egen webserver."""
    await _lad(hass, freezer, 30)
    next(iter(entry.runtime_data.biler.biler.values())).log.luk(None)
    klient = await hass_client()
    kode = "import sys, json; sys.path.insert(0, sys.argv[1]); import start; print(json.dumps(start.ha_ladninger(*sys.argv[2:])))"
    p = await asyncio.create_subprocess_exec(
        sys.executable, "-c", kode, str(Path(__file__).parents[1] / "lokal"), str(klient.make_url("/")), hass_access_token,
        stdout=asyncio.subprocess.PIPE,
    )
    ud, _ = await p.communicate()
    assert p.returncode == 0
    (bil,) = json.loads(ud)["biler"]
    assert bil["navn"] == "Tesla" and len(bil["ladninger"]) == 1
