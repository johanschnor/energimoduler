"""De rene beregninger."""

from datetime import UTC, datetime, timedelta

from custom_components.energimoduler import beregn as b

from .conftest import NU


def _data(raa, **valg):
    return b.byg_data(
        omraade="DK1", raa=raa, nu=NU, hentet=NU, kilde={},
        **{"moms": False, "tillaeg": 0.0, **valg},
    )


def test_dansk_midnat_vinter_sommer_og_skiftedage():
    assert b.dansk_midnat(NU) == datetime(2026, 12, 21, 23, tzinfo=UTC)
    assert b.dansk_midnat(datetime(2026, 7, 1, 12, tzinfo=UTC)) == datetime(2026, 6, 30, 22, tzinfo=UTC)
    # Efter kl. 23 UTC er det allerede næste dag i Danmark.
    assert b.dansk_midnat(datetime(2026, 12, 22, 23, 30, tzinfo=UTC)) == datetime(2026, 12, 22, 23, tzinfo=UTC)
    for dag, timer in ((datetime(2026, 3, 29, 12, tzinfo=UTC), 23), (datetime(2026, 10, 25, 12, tzinfo=UTC), 25)):
        assert b.dansk_midnat(dag, 1) - b.dansk_midnat(dag) == timedelta(hours=timer)


def test_timer_kun_i_dag_og_i_morgen(raa):
    raa["priser"].insert(0, {"TimeUTC": "2026-12-21T22:45:00", "DayAheadPriceDKK": 1.0})
    timer = _data(raa)["timer"]
    assert len(timer) == 48
    assert timer[0] == {"tid": "2026-12-21T23:00:00Z", "pris": 0.1, "co2": 150, "co2Kilde": "maalt"}
    assert timer[-1]["co2Kilde"] == "prognose"


def test_moms_og_tillaeg():
    assert b.vist_pris(800, moms=False, tillaeg=0) == 0.8
    assert b.vist_pris(800, moms=True, tillaeg=0) == 1.0
    assert b.vist_pris(800, moms=True, tillaeg=0.5) == 1.5
    assert b.vist_pris(-80, moms=True, tillaeg=0) == -0.1


def test_snittet_faar_samme_moms_og_tillaeg_som_prisen(raa):
    assert _data(raa, moms=True, tillaeg=0.5)["snit30"] == {"pris": 1.75, "co2": 100}


def test_bedste_time_springer_timer_over_der_er_gaaet(raa):
    timer = _data(raa)["timer"]
    # Time 0 koster 0,10 kr., men er gået. Den næstbilligste er i morgen.
    assert b.bedste_time(timer, "pris", NU)["tid"] == "2026-12-23T05:00:00Z"
    assert b.bedste_time(timer, "co2", NU)["tid"] == "2026-12-23T15:00:00Z"
    assert b.bedste_time([], "pris", NU) is None


def test_affald_er_ikke_vedvarende(raa):
    mix = b.byg_mix(raa["mix"])
    assert mix["vedvarende"] == 70.0
    assert {k["kilde"]: k["andel"] for k in mix["kilder"]} == {
        "vind": 30.0, "biomasse": 40.0, "affald": 10.0, "fossil": 20.0,
    }
    assert b.byg_mix(None) is None
    assert b.byg_mix({"TimeUTC": "2026-12-22T18:00:00", "Biomass": None}) is None


def test_co2_nu_kun_hvis_maalingen_er_frisk(raa):
    assert b.co2_nu(raa["co2"], NU) == 150
    assert b.co2_nu(raa["co2"], NU + timedelta(hours=2)) is None
    assert b.co2_nu([], NU) is None


def test_mangler_alt():
    d = _data({})
    assert d["timer"] == [] and d["mix"] is None and d["snit30"] == {"pris": None, "co2": None}
