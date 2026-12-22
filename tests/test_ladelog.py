"""Reglerne for, hvornår en ladning begynder og slutter, og hvad den koster."""

from datetime import UTC, datetime, timedelta

import pytest

from custom_components.energimoduler.beregn import iso
from custom_components.energimoduler.ladelog import Ladelog

T = datetime(2026, 12, 22, 20, tzinfo=UTC)


def timer(fra=T - timedelta(hours=30), antal=80, pris=1.0, co2=100):
    return [{"tid": iso(fra + timedelta(hours=i)), "pris": pris, "co2": co2} for i in range(antal)]


class Bil:
    """En tæller, der aflæses hvert minut, som en integration gør det."""

    def __init__(self, start=0.0):
        self.nu, self.v = T, start
        self.log = Ladelog(nu=T)
        self.log.saet_timer(timer(), T)
        self.sted, self.fastpris = "hjemme", None
        self.maal(start)

    def maal(self, v, set_=True):
        self.log.maal(v, self.nu, uaendret_til=self.nu - timedelta(minutes=1) if set_ else None, sted=self.sted, fastpris=self.fastpris)
        self.v = v

    def lad(self, minutter, kw=11.0):
        for _ in range(minutter):
            self.nu += timedelta(minutes=1)
            self.maal(round(self.v + kw / 60, 4))
        return self

    def vent(self, minutter):
        self.nu += timedelta(minutes=minutter)
        self.log.ryd_op(self.nu, self.fastpris)
        return self

    @property
    def alle(self):
        return self.log.oversigt(self.nu, self.fastpris)["ladninger"]


@pytest.mark.parametrize("start", [0.0, 5123.4])
def test_en_ladning(start):
    b = Bil(start).vent(180).lad(120)
    (l,) = b.alle
    assert l["igang"] and l["kwh"] == pytest.approx(22, abs=0.05)
    assert l["start"] == iso(T + timedelta(hours=3)) and l["slut"] == iso(b.nu)
    assert l["kr"] == pytest.approx(22, abs=0.05) and l["co2Kg"] == pytest.approx(2.2, abs=0.01)
    assert not b.vent(20).alle[0]["igang"]
    b.vent(26 * 60)
    assert "igang" not in b.alle[0] and b.log.d["aaben"] is None


def test_samlet_taeller_deles_af_en_lang_pause():
    b = Bil(5000).lad(60).vent(30).lad(60)
    assert len(b.alle) == 1
    assert len(b.vent(61).lad(60).alle) == 2


def test_smart_ladning_er_en_ladning():
    """Clevers tæller begynder ved nul og står stille, mens boksen venter på billig strøm."""
    b = Bil(18.0).vent(60)
    b.maal(0.0)
    b.lad(30).vent(6 * 60).lad(60)
    assert [round(l["kwh"], 1) for l in b.alle] == [16.5]
    # Næste gang bilen sættes til, nulstilles tælleren.
    b.vent(600)
    b.maal(0.0)
    assert [round(l["kwh"], 1) for l in b.vent(5).lad(60).alle] == [11.0, 16.5]


def test_ny_ladning_set_midt_i():
    """Nulstillingen kan komme sammen med de første kWh."""
    b = Bil(0).lad(60).vent(300)
    b.maal(1.0)
    b.lad(30)
    assert [round(l["kwh"], 1) for l in b.alle] == [6.5, 11.0]


def test_nulstilling_midt_i_en_ladning():
    b = Bil(3).lad(60)
    b.nu += timedelta(minutes=1)
    b.maal(0.0)
    assert [round(l["kwh"], 1) for l in b.lad(60).alle] == [22.0]


def test_taelleren_glipper():
    b = Bil(12345.0)
    b.nu += timedelta(minutes=5)
    b.maal(0.0)
    b.nu += timedelta(minutes=5)
    b.maal(12345.0)
    b.maal(12344.9)
    b.nu += timedelta(minutes=5)
    b.maal(12345.0)
    assert b.alle == []
    assert len(b.lad(60).alle) == 1 and b.alle[0]["kwh"] == pytest.approx(11, abs=0.05)


def test_sjaeldne_aflaesninger_faar_en_rimelig_start():
    """Tælleren har stået stille i 10 timer. Ladningen begyndte ikke dengang."""
    b = Bil(100)
    b.nu += timedelta(hours=10)
    b.maal(102.8, set_=False)
    assert b.alle[0]["start"] == iso(b.nu - timedelta(hours=2))


def test_ladestatus_giver_starten():
    b = Bil(100)
    b.nu += timedelta(hours=10)
    b.log.saet_lader(True, b.nu)
    b.nu += timedelta(minutes=30)
    b.maal(105, set_=False)
    assert b.alle[0]["start"] == iso(b.nu - timedelta(minutes=30))
    b.vent(40)
    assert b.alle[0]["igang"]  # bilen siger stadig, at den lader
    b.log.saet_lader(False, b.nu)
    assert not b.alle[0]["igang"]


def test_prisen_foelger_timen():
    b = Bil(100)
    b.log.saet_timer([{"tid": iso(T), "pris": 1.0, "co2": 100}, {"tid": iso(T + timedelta(hours=1)), "pris": 3.0, "co2": 200}], T)
    b.vent(30).lad(60, 10)
    assert b.alle[0]["kr"] == pytest.approx(20, abs=0.05) and b.alle[0]["co2Kg"] == pytest.approx(1.5, abs=0.01)


def test_ude_og_ukendt_timepris():
    b = Bil(100)
    b.sted = "ude"
    assert b.lad(60).alle[0]["kr"] is None and b.alle[0]["co2Kg"] is not None
    b = Bil(100)
    b.log.d["timer"] = {}
    assert b.lad(60).alle[0]["kr"] is None and b.alle[0]["co2Kg"] is None
    b.fastpris = 2.0
    assert b.alle[0]["kr"] == pytest.approx(22, abs=0.05)


def test_sted_findes_undervejs():
    b = Bil(100)
    b.sted = "ukendt"
    b.lad(10)
    b.sted = "ude"
    b.lad(10)
    b.sted = "hjemme"
    assert b.lad(10).alle[0]["sted"] == "ude"


def test_maaned_og_aar_foelger_dansk_tid():
    b = Bil(100)
    b.nu = datetime(2026, 12, 31, 23, 30, tzinfo=UTC)  # 00.30 den 1. januar
    b.lad(30)
    o = b.log.oversigt(b.nu, None)
    assert o["maaned"]["maaned"] == "2027-01" and o["maaned"]["antal"] == 1
    assert o["aar"]["aar"] == 2027 and o["aar"]["hjemme"]["antal"] == 1
    assert b.log.oversigt(b.nu + timedelta(days=40), None)["maaned"] == {
        "maaned": "2027-02", "antal": 0, "kwh": 0, "kr": {"sum": None, "kwh": 0}, "co2Kg": {"sum": None, "kwh": 0},
    }


def test_loggen_overlever_en_genstart_og_ryddes():
    b = Bil(100).lad(30)
    igen = Ladelog(b.log.d, nu=b.nu)
    b.log = igen
    assert b.lad(30).alle[0]["kwh"] == pytest.approx(11, abs=0.05)
    b.vent(120)
    assert len(igen.d["ladninger"]) == 1
    igen.ryd_op(b.nu + timedelta(days=801), None)
    assert igen.d["ladninger"] == []
