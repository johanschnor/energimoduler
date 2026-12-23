"""Elmåler, økonomi, kommune og Danmark i en rigtig Home Assistant-kerne."""

from datetime import timedelta

import pytest
from homeassistant.config_entries import SOURCE_USER, ConfigSubentryData
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import async_fire_time_changed

from custom_components.energimoduler import land
from custom_components.energimoduler.const import DOMAIN, HUSSTAND, OEKONOMI
from custom_components.energimoduler.energinet import EnerginetFejl, EnerginetPause
from custom_components.energimoduler.websocket import LAND

from .test_bil import KWH, entry  # noqa: F401
from .test_husstand import _timer
from .test_integration import energinet  # noqa: F401

TOM = {"anskaffelse": {"finansiering": "kontant"}, "drift": {}, "vedligehold": {}, "forsikring": {}}


async def _abonner(ws, kommando, **mere):
    await ws.send_json_auto_id({"type": f"{DOMAIN}/{kommando}", **mere})
    assert (await ws.receive_json())["success"]
    return (await ws.receive_json())["event"]


async def _tilfoej(hass, entry, slags, svar):  # noqa: F811
    r = await hass.config_entries.subentries.async_init((entry.entry_id, slags), context={"source": SOURCE_USER})
    if r["type"] is FlowResultType.ABORT:
        return r
    r = await hass.config_entries.subentries.async_configure(r["flow_id"], svar)
    await hass.async_block_till_done()
    return r


async def test_elmaaler_fra_formular_til_kort(hass, entry, freezer, hass_ws_client):  # noqa: F811
    ws = await hass_ws_client(hass)
    d = await _abonner(ws, "abonner_husstand")
    assert not d["harMaaler"] and d["maaneder"][-1]["aftryk"] is None
    hass.states.async_set("sensor.hus", "5000", KWH)
    r = await _tilfoej(hass, entry, HUSSTAND, {"energi": "sensor.hus"})
    assert r["type"] is FlowResultType.CREATE_ENTRY
    # Kortet får besked, når området er klar igen, uden at nogen genindlæser siden.
    assert (await ws.receive_json())["event"]["harMaaler"]
    freezer.tick(timedelta(minutes=30))
    hass.states.async_set("sensor.hus", "5004", KWH)
    await hass.async_block_till_done()
    m = (await ws.receive_json())["event"]["maaneder"][-1]
    assert m["kwh"] == 4 and m["kr"]["kwh"] == 4 and m["bilKwh"] == 0
    # Overlever en genindlæsning, og der kan kun være én.
    assert await hass.config_entries.async_reload(entry.entry_id)
    assert entry.runtime_data.biler.husstand()["maaneder"][-1]["kwh"] == 4
    assert (await _tilfoej(hass, entry, HUSSTAND, {}))["reason"] == "already_configured"


async def test_oekonomi_fra_formular_til_kort(hass, entry, hass_ws_client):  # noqa: F811
    ws = await hass_ws_client(hass)
    assert await _abonner(ws, "abonner_oekonomi") == {"fejl": "ingen_oekonomi"}
    bil = next(iter(entry.subentries))
    r = await _tilfoej(hass, entry, OEKONOMI, {"navn": "Tesla", "bil": bil, **TOM, "forsikring": {"forsikring": 6000}})
    assert r["type"] is FlowResultType.CREATE_ENTRY, r
    d = (await ws.receive_json())["event"]
    assert d["prMaaned"] == 500 and d["harBil"]
    # Rettes, og bilen må gerne være slettet imens.
    sid = next(s for s, x in entry.subentries.items() if x.subentry_type == OEKONOMI)
    hass.config_entries.async_remove_subentry(entry, bil)
    await hass.async_block_till_done()
    r = await entry.start_subentry_reconfigure_flow(hass, sid)
    assert r["type"] is FlowResultType.FORM
    r = await hass.config_entries.subentries.async_configure(r["flow_id"], {"navn": "Tesla", **TOM, "drift": {"parkering": 90}})
    await hass.async_block_till_done()
    assert r["reason"] == "reconfigure_successful"
    assert entry.runtime_data.biler.oekonomier()["Tesla"]["prMaaned"] == 90


async def test_ladelogs_stroem_i_en_hel_maaned(hass, entry, freezer):  # noqa: F811
    log = next(iter(entry.runtime_data.biler.biler.values())).log
    nu = dt_util.utcnow()
    assert log.sidste_maaned(nu, None) is None  # loggen begyndte i dag
    log.d["siden"] = "2026-10-01T00:00:00Z"
    assert log.sidste_maaned(nu, None)["kr"] == 0
    l = {"start": "2026-11-05T10:00:00Z", "slut": "2026-11-05T12:00:00Z", "kwh": 20, "sted": "ude", "kr": None, "co2Kg": None}
    log.d["ladninger"].append(l)
    assert log.sidste_maaned(nu, None)["kr"] is None
    log.d["ladninger"].append({**l, "sted": "hjemme", "kr": 15})
    assert log.sidste_maaned(nu, None) == {"maaned": "2026-11", "kr": 15, "kwh": 40, "kwhUdenPris": 20}


@pytest.fixture
def raekker(monkeypatch):
    t = {"kald": 0, "fejl": None}

    async def hent(session, datasaet, fra, *a, **k):
        t["kald"] += 1
        if t["fejl"]:
            raise t["fejl"]
        return _timer(3, [{"REekWhKeep": 25, "ConsumptionkWh": 100}], felt="HourUTC")

    monkeypatch.setattr(land, "hent_raekker", hent)
    return t


async def test_kommunen_hentes_en_gang_og_deles(hass, entry, freezer, hass_ws_client, raekker):  # noqa: F811
    ws = await hass_ws_client(hass)
    assert await _abonner(ws, "abonner_kommune") == {"fejl": "ingen_kommune"}
    raekker["fejl"] = EnerginetPause(20)
    assert (await _abonner(ws, "abonner_kommune", kommune="751"))["fejl"] == "ingen_data"
    raekker["fejl"] = None
    # Så længe Energinet vil have ro, spørges der ikke igen.
    assert (await _abonner(ws, "abonner_kommune", kommune="751"))["fejl"] == "ingen_data"
    assert raekker["kald"] == 1
    freezer.tick(timedelta(seconds=40))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert [(await ws.receive_json())["event"]["andel"] for _ in range(2)] == [25, 25]
    assert raekker["kald"] == 2
    # Det gamle vises, hvis Energinet ikke svarer næste gang.
    freezer.tick(timedelta(hours=7))
    raekker["fejl"] = EnerginetFejl("nede")
    assert (await hass.data[LAND].kommune("751"))[0]["andel"] == 25
    await ws.send_json_auto_id({"type": f"{DOMAIN}/abonner_kommune", "kommune": "../x"})
    for _ in range(5):
        if (s := await ws.receive_json())["type"] == "result":
            break
    assert not s["success"]
