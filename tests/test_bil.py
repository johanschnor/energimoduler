"""Bilen i en rigtig Home Assistant-kerne: opsætning, log og kort."""

from datetime import timedelta

import pytest
from homeassistant.config_entries import SOURCE_USER, ConfigSubentryData
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_fire_time_changed

from custom_components.energimoduler.bil import laes_kwh, laes_lader
from custom_components.energimoduler.const import BIL, DOMAIN

from .conftest import NU
from .test_integration import energinet  # noqa: F401

KWH = {"unit_of_measurement": "kWh", "device_class": "energy"}
VALG = {"navn": "Tesla", "energi": "sensor.ladet", "lader": "binary_sensor.lader", "sted": "device_tracker.bil"}


@pytest.fixture
async def entry(hass, freezer, energinet):  # noqa: F811
    freezer.move_to(NU)
    hass.states.async_set("sensor.ladet", "100", KWH)
    hass.states.async_set("binary_sensor.lader", "off")
    hass.states.async_set("device_tracker.bil", "home")
    e = MockConfigEntry(
        domain=DOMAIN, unique_id="DK1", data={"omraade": "DK1"}, options={"moms": True, "tillaeg": 0.0},
        subentries_data=[ConfigSubentryData(data=VALG, subentry_type=BIL, title="Tesla", unique_id=None)],
    )
    e.add_to_hass(hass)
    assert await hass.config_entries.async_setup(e.entry_id)
    await hass.async_block_till_done()
    return e


def _bil(entry):
    return next(iter(entry.runtime_data.biler.biler.values()))


async def _lad(hass, freezer, minutter, kw=12):
    """Tælleren vises i Wh for at prøve omregningen."""
    for _ in range(minutter):
        freezer.tick(timedelta(minutes=1))
        foer = laes_kwh(hass.states.get("sensor.ladet"))
        hass.states.async_set("sensor.ladet", str((foer + kw / 60) * 1000), {**KWH, "unit_of_measurement": "Wh"})
        await hass.async_block_till_done()


async def test_en_ladning_til_kortet(hass, entry, freezer, hass_ws_client):
    ws = await hass_ws_client(hass)
    await ws.send_json_auto_id({"type": f"{DOMAIN}/abonner_bil", "bil": "tesla"})
    assert (await ws.receive_json())["success"]
    tom = (await ws.receive_json())["event"]
    assert tom["navn"] == "Tesla" and tom["ladninger"] == [] and tom["stedKendt"]
    hass.states.async_set("binary_sensor.lader", "on")
    await hass.async_block_till_done()
    await _lad(hass, freezer, 1)
    assert (await ws.receive_json())["event"]["ladninger"][0]["igang"]
    await ws.send_json_auto_id({"type": f"{DOMAIN}/abonner_bil", "bil": "Findes ikke"})
    assert (await ws.receive_json())["success"]
    assert (await ws.receive_json())["event"] == {"fejl": "ingen_bil"}


async def test_ladningens_tal(hass, entry, freezer):
    freezer.tick(timedelta(minutes=20))
    hass.states.async_set("binary_sensor.lader", "on")
    await hass.async_block_till_done()
    await _lad(hass, freezer, 30)
    # 20.30-21.00 UTC koster 1 kr./kWh i testens tal.
    assert _bil(entry).data()["ladninger"] == [
        {
            "start": "2026-12-22T20:30:00Z", "slut": "2026-12-22T21:00:00Z", "kwh": 6.0, "sted": "hjemme",
            "kr": 6.0, "co2Kg": pytest.approx(0.9, abs=0.1), "igang": True,
        }
    ]


async def test_loggen_overlever_genindlaesning(hass, entry, freezer, hass_storage):
    await _lad(hass, freezer, 30)
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    await _lad(hass, freezer, 30)
    assert [l["kwh"] for l in _bil(entry).data()["ladninger"]] == [12.0]
    noegle = f"{DOMAIN}.ladelog.{entry.entry_id}"
    assert noegle in hass_storage
    await hass.config_entries.async_remove(entry.entry_id)
    await hass.async_block_till_done()
    assert noegle not in hass_storage


async def test_gemmes_ogsaa_naar_taelleren_skifter_hele_tiden(hass, entry, freezer, hass_storage):
    for _ in range(5):
        await _lad(hass, freezer, 1)
        async_fire_time_changed(hass)
        await hass.async_block_till_done()
    gemt = hass_storage[f"{DOMAIN}.ladelog.{entry.entry_id}"]["data"]
    assert next(iter(gemt.values()))["aaben"]["kwh"] > 0


async def test_ny_bil_gemmes_med_det_samme(hass, entry, freezer, hass_storage):
    freezer.tick(timedelta(seconds=61))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    gemt = hass_storage[f"{DOMAIN}.ladelog.{entry.entry_id}"]["data"]
    assert next(iter(gemt.values()))["sidst"]["kwh"] == 100


async def test_utilgaengelig_sensor_og_genstart(hass, entry, freezer):
    await _lad(hass, freezer, 10)
    hass.states.async_set("sensor.ladet", "unavailable")
    await hass.async_block_till_done()
    freezer.tick(timedelta(minutes=10))
    hass.states.async_set("sensor.ladet", "104", KWH)
    await hass.async_block_till_done()
    assert [l["kwh"] for l in _bil(entry).data()["ladninger"]] == [4.0]


async def test_clever_foreslaas_og_bilen_tilfoejes(hass, entry, freezer):
    r = er.async_get(hass)
    a = r.async_get_or_create("sensor", "clever", "clever_live_status_live_energy_delivered", original_device_class="energy", unit_of_measurement="kWh")
    b = r.async_get_or_create("binary_sensor", "clever", "clever_live_status_is_charging")
    start = {"context": {"source": SOURCE_USER}}
    svar = await hass.config_entries.subentries.async_init((entry.entry_id, BIL), **start)
    assert svar["type"] is FlowResultType.FORM
    forslag = {str(k): k.description["suggested_value"] for k in svar["data_schema"].schema if k.description}
    assert forslag == {"energi": a.entity_id, "lader": b.entity_id}
    svar = await hass.config_entries.subentries.async_configure(svar["flow_id"], {**forslag, "navn": " tesla "})
    assert svar["errors"] == {"navn": "navn_brugt"}
    svar = await hass.config_entries.subentries.async_configure(svar["flow_id"], {**forslag, "navn": "Kia", "fastpris": 2.5})
    assert svar["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    kia = next(x for x in entry.runtime_data.biler.biler.values() if x.navn == "Kia")
    assert kia.data()["fastpris"] == 2.5 and not kia.data()["stedKendt"]


async def test_uden_clever_er_intet_foreslaaet(hass, entry):
    svar = await hass.config_entries.subentries.async_init((entry.entry_id, BIL), context={"source": SOURCE_USER})
    assert not any(k.description for k in svar["data_schema"].schema)


async def test_ret_og_fjern_bilen(hass, entry, freezer):
    await _lad(hass, freezer, 30)
    sid = next(iter(entry.subentries))
    svar = await entry.start_subentry_reconfigure_flow(hass, sid)
    svar = await hass.config_entries.subentries.async_configure(svar["flow_id"], {"navn": "Model 3", "energi": "sensor.ladet"})
    assert svar["reason"] == "reconfigure_successful"
    await hass.async_block_till_done()
    data = _bil(entry).data()
    assert data["navn"] == "Model 3" and data["ladninger"][0]["kwh"] == 6.0 and not data["stedKendt"]
    hass.config_entries.async_remove_subentry(entry, sid)
    await hass.async_block_till_done()
    assert entry.runtime_data.biler.biler == {}


@pytest.mark.parametrize(("ord_", "svar"), [
    ("on", True), ("Charging", True), ("connected_charging", True), ("off", False), ("not_charging", False),
    ("discharging", False), ("connected_finished", False), ("unavailable", None),
])
async def test_ladestatus(hass, ord_, svar):
    hass.states.async_set("sensor.x", ord_)
    assert laes_lader(hass.states.get("sensor.x")) is svar


async def test_maerkelige_tal(hass):
    for v, enhed in (("abc", "kWh"), ("nan", "kWh"), ("5", "km"), ("-1", "kWh"), ("5", None)):
        hass.states.async_set("sensor.x", v, {"unit_of_measurement": enhed})
        assert laes_kwh(hass.states.get("sensor.x")) is None
