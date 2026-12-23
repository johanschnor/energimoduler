"""Test af lokal/start.py med kun Pythons eget bibliotek: python3 tests/lokal_uden_ha.py"""

from __future__ import annotations

import json
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

# Findes de, skal en import af dem alligevel fejle her.
for navn in ("homeassistant", "aiohttp", "voluptuous"):
    sys.modules[navn] = None  # type: ignore[assignment]
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "lokal"))

import start  # noqa: E402

NU = datetime(2026, 12, 22, 20, 10, tzinfo=timezone.utc)


class Net:
    """Energinet uden net."""

    def __init__(self) -> None:
        self.kald: list[str] = []
        self.svar: dict[str, tuple] = {}

    async def __call__(self, url: str):
        u = urlsplit(url)
        navn = u.path.rsplit("/", 1)[1]
        self.kald.append(navn)
        if navn in self.svar:
            return self.svar[navn]
        fra = datetime.fromisoformat(parse_qs(u.query)["start"][0])
        r: list[dict] = []
        if navn == "DayAheadPrices":
            r = [{"TimeUTC": (fra + timedelta(hours=i)).isoformat(), "DayAheadPriceDKK": 800.0} for i in range(48)]
        elif navn in ("CO2Emis", "CO2EmisProg"):
            r = [{"Minutes5UTC": (fra + timedelta(minutes=5 * i)).isoformat(), "CO2Emission": 100} for i in range(254)]
        elif navn == "GenerationProdTypeExchange":
            r = [{"TimeUTC": "2026-12-22T18:00:00", "OnshoreWindPower": 75, "Waste": 25}]
        return 200, None, json.dumps({"records": r})


class Lokal(unittest.TestCase):
    def setUp(self) -> None:
        mappe = tempfile.TemporaryDirectory()
        self.addCleanup(mappe.cleanup)
        self.mappe, self.net, self.nu = Path(mappe.name), Net(), NU
        self.p = self.nyt()

    def nyt(self) -> start.Program:
        return start.Program(self.mappe, self.net, lambda: self.nu)

    def test_tal_til_de_tre_elnetkort(self) -> None:
        self.assertEqual(self.p.kort("abonner"), {"fejl": "ingen_data"})
        self.assertEqual(self.p.opdater(), start.HVERT)
        d = self.p.kort("abonner")
        self.assertEqual((d["timer"][0]["pris"], d["co2Nu"], d["mix"]["vedvarende"]), (1.0, 100, 75.0))
        self.p.gem_valg({"moms": False, "tillaeg": 0.2})
        self.assertEqual(self.p.kort("abonner")["timer"][0]["pris"], 1.0)
        self.net.kald.clear()
        self.nu += timedelta(minutes=5)
        self.p.opdater()
        self.assertEqual(self.net.kald, ["CO2Emis"])

    def test_pause_holdes(self) -> None:
        self.net.svar["CO2Emis"] = (429, "42", "")
        self.assertEqual(self.p.opdater(), 47)
        antal = len(self.net.kald)
        self.p.opdater()
        self.assertEqual(self.p.kort("abonner_danmark"), {"fejl": "ingen_data"})
        self.assertEqual(len(self.net.kald), antal)

    def test_indstillinger_gemmes_og_tjekkes(self) -> None:
        self.p.gem_valg({"omraade": "DK2", "kommune": "710", "oekonomi": {"km_aar": 15000, "drift": {"stroem": 300, "ukendt": 1}}})
        self.assertTrue(self.p.vaek.is_set())
        p = self.nyt()
        self.assertEqual((p.valg["omraade"], p.valg["oekonomi"]["drift"]), ("DK2", {"stroem": 300}))
        self.assertIn("kommune", p.vises())
        self.assertIn("oekonomi", p.vises())
        self.assertEqual(p.kort("abonner_oekonomi")["harBil"], False)
        for daarlig in (
            {"omraade": "SE4"}, {"tillaeg": -1}, {"tillaeg": float("nan")}, {"kommune": "../"}, {"ukendt": 1}, [], {"moms": 1},
            {"oekonomi": {"drift": {"stroem": "300"}}}, {"oekonomi": {"anskaffelse": {"koebsdato": "i går"}}},
        ):  # fmt: skip
            with self.assertRaises(start.Ugyldig):
                p.gem_valg(daarlig)

    def test_maalinger_bliver_til_ladninger_og_overlever_genstart(self) -> None:
        self.p.opdater()
        self.assertEqual(self.p.kort("abonner_bil"), {"fejl": "ingen_bil"})
        for i in range(7):
            self.p.maaling({"maaler": "bil", "kwh": 100 + i, "lader": i < 6, "hjemme": True})
            self.p.maaling({"maaler": "hus", "kwh": 5000 + 2 * i})
            self.nu += timedelta(minutes=5)
        self.p = self.nyt()
        self.p.opdater()
        bil = self.p.kort("abonner_bil")
        self.assertEqual([(l["kwh"], l["sted"], l["kr"]) for l in bil["ladninger"]], [(6.0, "hjemme", 6.0)])
        self.assertTrue(bil["stedKendt"])
        self.assertNotIn("fejl", self.p.kort("abonner_husstand"))
        self.assertEqual(set(self.p.vises()), {"elpris", "co2", "mix", "danmark", "ladninger", "hjemme-ude", "husstand", "aftryk"})
        for daarlig in ({}, {"maaler": "bil"}, {"maaler": "bil", "kwh": "1"}, {"maaler": "bil", "kwh": 1, "lader": "on"}, {"maaler": "hus", "kwh": 1, "lader": True}):
            with self.assertRaises(start.Ugyldig):
                self.p.maaling(daarlig)

    def test_en_oedelagt_log_overskrives_ikke(self) -> None:
        (self.mappe / "log.json").write_text("{halv")
        with self.assertRaises(SystemExit):
            self.nyt()
        self.assertEqual((self.mappe / "log.json").read_text(), "{halv")

    def test_webserveren(self) -> None:
        server = start.lav_server(self.p, "127.0.0.1", 0)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.p.opdater()

        def kald(sti: str, krop: bytes | None = None, **hoveder: str) -> int:
            r = urllib.request.Request(f"http://127.0.0.1:{server.server_port}{sti}", krop, {k.replace("_", "-"): v for k, v in hoveder.items()})
            try:
                with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(r, timeout=5) as svar:
                    svar.read()
                    return svar.status
            except urllib.error.HTTPError as fejl:
                return fejl.code

        for sti in (*start.FILER, "/api/status", "/api/kort?slags=abonner", "/api/energimoduler/bil", "/api/energimoduler/husstand", "/api/energimoduler/oekonomi"):
            self.assertEqual(kald(sti), 200, sti)
        self.assertEqual(kald("/start.py"), 404)
        self.assertEqual(kald("/../lokal/start.py"), 404)
        self.assertEqual(kald("/api/kort?slags=ukendt"), 404)
        self.assertEqual(kald("/api/energimoduler/ukendt"), 404)
        self.assertEqual(kald("/api/status", Host="ond.example"), 403)
        self.assertEqual(kald("/api/maaling", b'{"maaler":"hus","kwh":1}', Content_Type="text/plain"), 415)
        self.assertEqual(kald("/api/maaling", b"{", Content_Type="application/json"), 400)
        self.assertEqual(kald("/api/maaling", b'{"maaler":"hus","kwh":1}', Content_Type="application/json"), 200)
        self.assertEqual(kald("/api/maaling", b" " * 70000, Content_Type="application/json"), 413)

    def test_kun_adresser_i_hjemmet(self) -> None:
        for v in ("localhost:8787", "127.0.0.1:8787", "192.168.1.20:8787", "[::1]:8787", "raspberrypi.local:8787", "raspberrypi"):
            self.assertTrue(start.egen_vaert(v), v)
        for v in (None, "", "ond.dk", "localhost.ond.dk", "8.8.8.8"):
            self.assertFalse(start.egen_vaert(v), v)


if __name__ == "__main__":
    unittest.main()
