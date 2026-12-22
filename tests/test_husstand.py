"""Husstandens forbrug, bilens økonomi, kommunen og Danmark: de rene beregninger."""

from datetime import UTC, date, datetime, timedelta

import pytest

from custom_components.energimoduler.beregn import iso
from custom_components.energimoduler.husstand import Husstand, byg
from custom_components.energimoduler.land import MANGLER, byg_danmark, byg_kommune
from custom_components.energimoduler.oekonomi import beregn, vaerditab

T = datetime(2026, 11, 30, 22, 30, tzinfo=UTC)  # 23.30 dansk tid den sidste november


def _hus(nu=T, start=1000.0):
    h = Husstand(nu=nu)
    h.saet_timer(
        [{"tid": iso(T.replace(minute=0) + timedelta(hours=i)), "pris": 1.0 + i, "co2": 100} for i in range(4)], T
    )
    h.maal(start, nu, uaendret_til=None, fastpris=None)
    return h


def test_forbrug_over_et_maanedsskifte_deles():
    h = _hus()
    h.maal(1002, T + timedelta(hours=1), uaendret_til=None, fastpris=None)
    nov, dec = h.d["maaneder"]["2026-11"], h.d["maaneder"]["2026-12"]
    assert (nov["kwh"], nov["kr"]) == (1, 1) and (dec["kwh"], dec["kr"]) == (1, 2)
    assert dec["co2G"] == 100


def test_maaler_der_begynder_forfra_eller_skiftes():
    h = _hus()
    h.maal(3, T + timedelta(minutes=10), uaendret_til=None, fastpris=2.0)  # nulstillet
    assert h.d["maaneder"]["2026-11"]["kr"] == 6
    h.saet_maaler("sensor.a")
    h.saet_maaler("sensor.b")
    h.maal(50, T + timedelta(minutes=20), uaendret_til=None, fastpris=2.0)
    assert h.d["maaneder"]["2026-11"]["kwh"] == 3


def test_historik_har_ingen_pris():
    h = Husstand(nu=T)
    h.saet_historik({f"{2023 + i // 12}-{i % 12 + 1:02}": 100.0 for i in range(30)})
    assert len(h.d["maaneder"]) == 25
    r = byg(T, h, None, None)["maaneder"]
    assert len(r) == 12 and r[-1]["maaned"] == "2026-11"
    assert r[0]["kr"]["sum"] is None and r[0]["aftryk"] is None and r[0]["bilKwh"] is None


def test_bilen_taeller_kun_en_gang():
    h = _hus()
    h.maal(1010, T + timedelta(minutes=20), uaendret_til=None, fastpris=None)  # 10 kWh, 1 kg
    bil = {"2026-11": {"kwh": 9, "co2Kg": 0.9, "co2Kwh": 9, "hjemmeKwh": 4, "hjemmeCo2Kg": 0.4}}
    m = byg(T, h, bil, "2026-11-01T00:00:00Z")["maaneder"][-1]
    assert (m["kwh"], m["bilKwh"]) == (10, 4)
    assert m["aftryk"] == {"husKg": 0.6, "bilKg": 0.9, "helt": True}
    # Kun en bil og ingen måler.
    kun_bil = byg(T, None, bil, "2026-11-01T00:00:00Z")
    assert not kun_bil["harMaaler"] and kun_bil["maaneder"][-1]["aftryk"]["husKg"] is None
    # Før bilens log begyndte, kendes dens del ikke.
    assert byg(T, h, {}, "2026-12-01T10:00:00Z")["maaneder"][-1]["bilKwh"] is None


DAG = date(2026, 12, 22)
KOEB = {"finansiering": "laan", "koebspris": 400000, "koebsdato": "2025-12-22", "afskrivning": 10, "finansiering_kr": 500}


def test_vaerditab_falder_aar_for_aar():
    assert vaerditab(KOEB, date(2026, 12, 21)) == pytest.approx(40000)
    assert vaerditab(KOEB, DAG) == pytest.approx(36000)
    assert vaerditab({**KOEB, "finansiering": "leasing"}, DAG) is None
    assert vaerditab({"koebspris": 1}, DAG) is None


def test_oekonomien_regnes_om_til_en_maaned():
    valg = {"km_aar": 12000, "anskaffelse": {**KOEB, "ejerafgift": 600}, "vedligehold": {"service": 1200}, "drift": {}, "forsikring": {}}
    r = beregn(valg, {"maaned": "2026-11", "kr": 200, "kwh": 100, "kwhUdenPris": 0}, DAG)
    assert r["prMaaned"] == 3000 + 500 + 100 + 200 + 100
    assert r["prKm"] == 3.9 and r["maaltStroem"]["kwh"] == 100
    # Eget tal for strømmen vinder, også når det er 0.
    r = beregn({"drift": {"stroem": 0}}, {"maaned": "2026-11", "kr": 200}, DAG)
    assert r["prMaaned"] == 0 and r["maaltStroem"] is None and r["udfyldt"]
    # Kontant: et gammelt beløb for lånet tæller ikke med. Ukendt pris bliver ikke til 0 kr.
    r = beregn({"anskaffelse": {"finansiering": "kontant", "finansiering_kr": 500}}, {"kr": None}, DAG)
    assert not r["udfyldt"] and r["prKm"] is None


def _timer(dage, felter, fra=datetime(2026, 12, 1, 23, tzinfo=UTC), felt="TimeUTC"):
    return [
        {felt: (fra + timedelta(hours=h)).strftime("%Y-%m-%dT%H:%M:%S"), **f} for h in range(24 * dage) for f in felter
    ]


def test_kommunen_vaegtes_med_forbruget():
    r = _timer(1, [{"REekWhKeep": 90, "ConsumptionkWh": 100}], felt="HourUTC")
    r += _timer(1, [{"REekWhKeep": 0, "ConsumptionkWh": 200}], datetime(2026, 12, 2, 23, tzinfo=UTC), "HourUTC")
    halv = _timer(1, [{"REekWhKeep": 0, "ConsumptionkWh": 9e9}], datetime(2026, 12, 3, 23, tzinfo=UTC), "HourUTC")[:10]
    k = byg_kommune("751", r + halv)
    assert k["andel"] == 30 and [(d["dato"], d["andel"]) for d in k["dage"]] == [("2026-12-02", 90), ("2026-12-03", 0)]
    assert byg_kommune("751", halv) is MANGLER


def test_danmark_er_en_hel_uge():
    forbrug = _timer(9, [
        {"RegionName": "Region Midtjylland", "ConsumerCategory3": "Erhverv", "ConsumptionkWh": 60},
        {"RegionName": "Region Sjælland", "ConsumerCategory3": "Privat", "ConsumptionkWh": 40},
    ])  # fmt: skip
    boliger = _timer(9, [
        {"HousingCategory": "Ukendt", "HeatingCategory": "Andet", "ConsumptionkWh": 10},
        {"HousingCategory": "Andet", "HeatingCategory": "Elvarme eller varmepumpe", "ConsumptionkWh": 30},
    ])  # fmt: skip
    d = byg_danmark(forbrug, boliger)
    assert (d["fra"], d["til"], d["dage"], d["kwhPrDag"]) == ("2026-12-04", "2026-12-10", 7, 2400)
    assert [(x["navn"], x["andel"]) for x in d["forbrugere"]] == [("Erhverv", 60), ("Privat", 40)]
    assert d["elvarme"] == 75 and [x["navn"] for x in d["boliger"]] == ["Andet"]
    assert byg_danmark(forbrug, [])["elvarme"] is None
