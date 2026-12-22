"""Integrationen i en rigtig Home Assistant-kerne, med Energinet skiftet ud."""

import re
from datetime import timedelta
from pathlib import Path

import pytest
from homeassistant import config_entries
from homeassistant.config_entries import ConfigEntryState
from homeassistant.data_entry_flow import FlowResultType
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_fire_time_changed

from custom_components.energimoduler.const import DOMAIN, VERSION
from custom_components.energimoduler.energinet import BASE, Energinet, EnerginetFejl, EnerginetPause, pause_fra_svar

from .conftest import NU

SENSORER = ("elpris", "co2", "vedvarende", "billigste_time", "groenneste_time")


@pytest.fixture
def energinet(monkeypatch, raa):
    """Energinet uden net. Læg en fejl i "fejl" for at få et datasæt til at fejle."""
    tilstand = {"raa": raa, "fejl": {}, "kald": []}

    async def hent(self, navn, nu):
        tilstand["kald"].append(navn)
        if navn in tilstand["fejl"]:
            raise tilstand["fejl"][navn]
        return tilstand["raa"][navn]

    monkeypatch.setattr(Energinet, "hent", hent)
    return tilstand


@pytest.fixture
async def entry(hass, freezer, energinet):
    freezer.move_to(NU)
    e = MockConfigEntry(domain=DOMAIN, unique_id="DK1", data={"omraade": "DK1"}, options={"moms": True, "tillaeg": 0.0})
    e.add_to_hass(hass)
    assert await hass.config_entries.async_setup(e.entry_id)
    await hass.async_block_till_done()
    return e


def _sensor(hass, noegle):
    from homeassistant.helpers import entity_registry as er

    return hass.states.get(er.async_get(hass).async_get_entity_id("sensor", DOMAIN, f"DK1_{noegle}"))


async def _frem(hass, freezer, **tid):
    freezer.tick(timedelta(**tid))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()


async def test_opsaetning_i_brugerfladen(hass, energinet, freezer):
    freezer.move_to(NU)
    svar = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    assert svar["type"] is FlowResultType.FORM
    svar = await hass.config_entries.flow.async_configure(svar["flow_id"], {"omraade": "DK2", "moms": False, "tillaeg": 0.4})
    assert svar["type"] is FlowResultType.CREATE_ENTRY
    assert svar["data"] == {"omraade": "DK2"} and svar["options"] == {"moms": False, "tillaeg": 0.4}
    igen = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    igen = await hass.config_entries.flow.async_configure(igen["flow_id"], {"omraade": "DK2", "moms": True, "tillaeg": 0})
    assert igen["type"] is FlowResultType.ABORT


async def test_sensorer(hass, entry):
    v = {n: _sensor(hass, n).state for n in SENSORER}
    assert v == {
        "elpris": "1.0", "co2": "150", "vedvarende": "70.0",
        "billigste_time": "2026-12-23T05:00:00+00:00", "groenneste_time": "2026-12-23T15:00:00+00:00",
    }


async def test_ny_moms_slaar_igennem(hass, entry):
    svar = await hass.config_entries.options.async_init(entry.entry_id)
    await hass.config_entries.options.async_configure(svar["flow_id"], {"moms": False, "tillaeg": 0.5})
    await hass.async_block_till_done()
    assert _sensor(hass, "elpris").state == "1.3"


async def test_datasaet_hentes_kun_naar_de_aendrer_sig(hass, entry, energinet, freezer):
    energinet["kald"].clear()
    await _frem(hass, freezer, minutes=5, seconds=1)
    assert energinet["kald"] == ["co2"]


async def test_en_fejl_tager_ikke_resten_med(hass, entry, energinet, freezer):
    energinet["fejl"]["co2"] = EnerginetFejl("nede")
    await _frem(hass, freezer, minutes=5, seconds=1)
    assert _sensor(hass, "elpris").state == "1.0"
    assert _sensor(hass, "co2").state == "150"


async def test_pause_efter_429(hass, freezer, energinet):
    """Under en pause kaldes der slet ikke, og bagefter hentes det manglende med det samme."""
    freezer.move_to(NU)
    energinet["fejl"]["snit"] = EnerginetPause(60)
    for omraade in ("DK1", "DK2"):
        e = MockConfigEntry(domain=DOMAIN, unique_id=omraade, data={"omraade": omraade})
        e.add_to_hass(hass)
    await hass.config_entries.async_setup(e.entry_id)
    await hass.async_block_till_done()
    # DK2 ramte pausen eller fandt den; DK1 har tal, men mangler snittet.
    assert energinet["kald"].count("snit") == 1
    energinet["fejl"].clear()
    energinet["kald"].clear()
    await _frem(hass, freezer, seconds=30)
    assert energinet["kald"] == []
    await _frem(hass, freezer, seconds=40)
    assert "snit" in energinet["kald"]


async def test_nye_indstillinger_henter_ikke_forfra(hass, entry, energinet):
    energinet["kald"].clear()
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert energinet["kald"] == []
    assert _sensor(hass, "elpris").state == "1.0"


async def test_ny_dag_henter_forfra(hass, entry, energinet, freezer):
    energinet["kald"].clear()
    await _frem(hass, freezer, hours=3)
    assert set(energinet["kald"]) == {"priser", "co2", "prognose", "mix", "snit"}


async def test_uden_tal_proever_vi_igen(hass, freezer, energinet):
    freezer.move_to(NU)
    energinet["fejl"] = {n: EnerginetFejl("nede") for n in energinet["raa"]}
    e = MockConfigEntry(domain=DOMAIN, data={"omraade": "DK1"})
    e.add_to_hass(hass)
    await hass.config_entries.async_setup(e.entry_id)
    assert e.state is ConfigEntryState.SETUP_RETRY


async def test_kortene_faar_tal_og_opdateringer(hass, entry, energinet, hass_ws_client, freezer):
    ws = await hass_ws_client(hass)
    await ws.send_json_auto_id({"type": f"{DOMAIN}/abonner"})
    assert (await ws.receive_json())["success"]
    foerste = (await ws.receive_json())["event"]
    assert foerste["omraade"] == "DK1" and len(foerste["timer"]) == 48
    assert foerste["co2Nu"] == 150
    energinet["raa"]["co2"].append({"Minutes5UTC": "2026-12-22T20:10:00", "CO2Emission": 90})
    await _frem(hass, freezer, minutes=5, seconds=1)
    assert (await ws.receive_json())["event"]["co2Nu"] == 90
    await ws.send_json_auto_id({"type": f"{DOMAIN}/abonner", "omraade": "DK2"})
    assert (await ws.receive_json())["success"]
    assert (await ws.receive_json())["event"] == {"fejl": "ikke_sat_op"}


async def test_filerne_ligger_klar_til_browseren(hass, entry, hass_client):
    klient = await hass_client()
    for fil in ("energimoduler.js", "visning.js"):
        svar = await klient.get(f"/{DOMAIN}/{VERSION}/{fil}")
        assert svar.status == 200 and "javascript" in svar.headers["Content-Type"]


async def test_fjernes_helt(hass, entry):
    assert await hass.config_entries.async_unload(entry.entry_id)
    assert entry.state is ConfigEntryState.NOT_LOADED


async def test_kald_til_energinet(hass, aioclient_mock):
    from homeassistant.helpers.aiohttp_client import async_get_clientsession

    aioclient_mock.get(re.compile(f"{BASE}/DayAheadPrices.*"), json={"records": [{"a": 1}]})
    aioclient_mock.get(re.compile(f"{BASE}/CO2Emis.*"), status=429, text="Rate limit is exceeded. Try again in 42 seconds")
    aioclient_mock.get(re.compile(f"{BASE}/GenerationProdTypeExchange.*"), status=500)
    e = Energinet(async_get_clientsession(hass), "DK2")
    assert await e.hent("priser", NU) == [{"a": 1}]
    url = str(aioclient_mock.mock_calls[0][1])
    assert "start=2026-12-21T23:00" in url and "end=2026-12-23T23:00" in url and "timezone=UTC" in url and "DK2" in url
    with pytest.raises(EnerginetPause) as pause:
        await e.hent("co2", NU)
    assert pause.value.sekunder == 42
    with pytest.raises(EnerginetFejl):
        await e.hent("mix", NU)


def test_pause_fra_svar():
    assert pause_fra_svar("7", "") == 7
    assert pause_fra_svar(None, "noget andet") == 60


def test_versionen_er_den_samme_begge_steder():
    import json

    manifest = json.loads((Path(__file__).parents[1] / "custom_components" / DOMAIN / "manifest.json").read_text())
    assert manifest["version"] == VERSION
