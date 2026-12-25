"""Test af lokal/flaade.py med kun Pythons eget bibliotek: python3 tests/lokal_flaade.py"""

from __future__ import annotations

import asyncio
import json
import os
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

for navn in ("homeassistant", "aiohttp", "voluptuous"):
    sys.modules[navn] = None  # type: ignore[assignment]
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "lokal"))

import start  # noqa: E402  # gør modulerne synlige for flaade

import flaade  # noqa: E402

NU = datetime(2026, 12, 22, 20, 10, tzinfo=timezone.utc)
TANK = "dato;nummerplade;braendstof;liter;beloeb_dkk;sted\n03-01-2026;AB 12 345;Diesel;48,20;612,50;OK\n05-01-2026 07:42;cd67890;Blyfri 95;1.036,75;;X\n"
LAD = "Starttid;Sluttid;Bil;Energi (kWh);Adresse\n2026-12-01 10:30;2026-12-01 12:30;EL11111;20,0;Vej 1, 2100 København\n"


class Net:
    """CO2 er 100 g i lige timer (UTC) og 300 i ulige, og de andre gasser giver 2,65 g."""

    def __init__(self) -> None:
        self.kald: list[tuple[str, str]] = []
        self.svar: dict[str, tuple] = {}

    async def __call__(self, url: str):
        u = urlsplit(url)
        navn, q = u.path.rsplit("/", 1)[1], parse_qs(u.query)
        omr = json.loads(q["filter"][0])["PriceArea"]
        self.kald.append((navn, omr))
        if navn in self.svar:
            return self.svar[navn]
        fra, til = (datetime.fromisoformat(q[k][0]) for k in ("start", "end"))
        timer = [fra + timedelta(hours=i) for i in range(int((til - fra).total_seconds() // 3600))]
        if navn == "CO2Emis":
            r = [{"Minutes5UTC": (t + timedelta(minutes=m)).isoformat(), "PriceArea": o, "CO2Emission": 300 if t.hour % 2 else 100} for o in omr for t in timer for m in (0, 5)]
        else:
            r = [{"HourUTC": t.isoformat(), "PriceArea": o, "Version": v, "CH4PerkWh": 0, "N2OPerkWh": n} for o in omr for t in timer for v, n in (("Final", 10), ("Initial", 99))]
        return 200, None, json.dumps({"records": r})


class Felter(unittest.TestCase):
    def test_tal(self) -> None:
        for s, v in {"48,20": 48.2, "48.20": 48.2, "1.234,56": 1234.56, "1,234.56": 1234.56, "612,50 kr.": 612.5, "12 kWh": 12, "": None, "abc": None, "1e5": None, "٣": None}.items():
            self.assertEqual(flaade.laes_tal(s), v, s)

    def test_dato(self) -> None:
        for s, v in {
            "03-01-2026": "2026-01-03T11:00", "3/7/2026 kl. 07.42": "2026-07-03T05:42", "2026-01-03T09:15:20": "2026-01-03T08:15",
            "2026-07-03T09:15:20.123Z": "2026-07-03T09:15", "2026-07-03 09:15 +02:00": "2026-07-03T07:15", "2026-07-03 09:15-0530": "2026-07-03T14:45",
            "31-02-2026": None, "2026-01-03 25:00": None, "hej": None, "03-01-2026 sent": None,
        }.items():  # fmt: skip
            d = flaade.laes_dato(s)
            self.assertEqual(d and d.isoformat()[:16], v, s)

    def test_braendstof_og_omraade(self) -> None:
        self.assertEqual([flaade.laes_braendstof(s) for s in ("Diesel B7", "Blyfri 95", "E10", "HVO diesel", "AdBlue", "")], ["diesel", "benzin", "benzin", None, None, None])
        self.assertEqual([flaade.omraade_for(s) for s in ("Vej 1, 2100 København", "Vej 1200, 8000 Aarhus C", "DK-5000 Odense", "Hovedvej 12", "")], ["DK2", "DK1", "DK1", None, None])

    def test_timer(self) -> None:
        a = datetime(2026, 1, 1, 10, 45, tzinfo=timezone.utc)
        t = int(a.timestamp()) // 3600
        self.assertEqual(flaade.fordel_timer(a, a, 5), {t: 5})
        d = flaade.fordel_timer(a, a + timedelta(hours=1), 8)
        self.assertEqual([round(v, 6) for v in d.values()], [2, 6])
        self.assertEqual(list(flaade.fordel_timer(a.replace(minute=0), a.replace(hour=11, minute=0), 5)), [t])


class Fil(unittest.TestCase):
    def laes(self, tekst: str, **mere):
        return flaade.laes_fil({"tekst": tekst, **mere}, NU)

    def test_tankninger_som_paa_offlist(self) -> None:
        f = self.laes("\ufeff" + TANK)
        self.assertEqual((f["slags"], f["mangler"], f["fejl"]), ("tankning", [], []))
        a, b = f["raekker"]
        self.assertEqual((a["plade"], a["type"], a["maengde"], a["co2"], a["beloeb"], a["maaned"]), ("AB12345", "diesel", 48.2, 130.092, 612.5, "2026-01"))
        self.assertEqual((b["plade"], b["type"], b["maengde"], b["co2"], b["beloeb"]), ("CD67890", "benzin", 1036.75, 2541.074, None))

    def test_fejl_har_linjenummer(self) -> None:
        f = self.laes('dato,nummerplade,produkt,liter,sted\n03-01-2026,AB12345,diesel,10,"to\nlinjer"\n\n04-01-2026,AB12345,AdBlue,10,\n04-01-2027,AB12345,diesel,10,\nx,AB12345,diesel,10,\n04-01-2026,,diesel,10,\n04-01-2026,AB12345,diesel,0,\n04-01-2026,AB12345,diesel,9000,\n')
        self.assertEqual(len(f["raekker"]), 1)
        self.assertEqual([(x["linje"], x["fejl"]) for x in f["fejl"]], [(5, "braendstof"), (6, "fremtid"), (7, "dato"), (8, "nummerplade"), (9, "liter"), (10, "for_meget")])

    def test_ladninger(self) -> None:
        r = self.laes(LAD)["raekker"][0]
        self.assertEqual((r["start"][:16], r["slut"][:16], r["omraade"], r["maengde"]), ("2026-12-01T09:30", "2026-12-01T11:30", "DK2", 20))
        # Dato og klokkeslæt hver for sig, i begge rækkefølger, og en ladning hen over midnat.
        for h, x in (("Dato;Starttid;Sluttid", "01-12-2026;23:00;01:30"), ("Starttid;Dato;Sluttid", "23:00;01-12-2026;01:30"), ("Dato;Starttid;Varighed", "01-12-2026;01-12-2026 23:00;2:30"), ("Dato;Kl;Varighed (min)", "01-12-2026;23.00;150")):
            r = self.laes(f"{h};Regnr;kWh;Land\n{x};EL11111;5;DK\n")["raekker"][0]
            self.assertEqual((r["start"][:16], r["slut"][:16], r["omraade"]), ("2026-12-01T22:00", "2026-12-02T00:30", "DK1"), h)
        self.assertIsNone(self.laes("Dato;Regnr;kWh;Land\n01-12-2026;EL11111;5;SE\n")["raekker"][0]["omraade"])
        self.assertEqual(self.laes("Start;Slut;Regnr;kWh\n01-12-2026 10:00;01-12-2026 09:00;EL11111;5\n")["fejl"][0]["fejl"], "slut")

    def test_kolonner_vaelges_selv(self) -> None:
        tekst = "Hvornår;Mængde\n01-12-2026 10:00;5\n"
        self.assertEqual(self.laes(tekst, slags="ladning")["mangler"], ["dato", "nummerplade", "kwh"])
        f = self.laes(tekst, slags="ladning", kolonner={"dato": 0, "kwh": 1, "slut": 99, "x": 1}, plade="el 22 222", omraade="DK2")
        self.assertEqual((f["mangler"], f["raekker"][0]["plade"], f["raekker"][0]["omraade"]), ([], "EL22222", "DK2"))

    def test_det_der_ikke_er_en_fil(self) -> None:
        for d in (None, {}, {"tekst": 5}, {"tekst": ""}, {"tekst": "dato;kwh"}, {"tekst": TANK, "slags": "x"}, {"tekst": TANK, "plade": "!"}, {"tekst": 'a;b\n"' + "x" * 200_000}):
            with self.assertRaises(flaade.FlaadeFejl):
                flaade.laes_fil(d, NU)


class Lager(unittest.TestCase):
    def setUp(self) -> None:
        mappe = tempfile.TemporaryDirectory()
        self.addCleanup(mappe.cleanup)
        self.mappe, self.net, self.nu = Path(mappe.name), Net(), NU
        self.p = start.Program(self.mappe, self.net, lambda: self.nu)
        self.f = self.p.flaade

    def hent(self) -> float | None:
        while (vent := asyncio.run(self.f.hent_et())) == 0:
            pass
        return vent

    def test_fra_fil_til_co2(self) -> None:
        self.assertEqual(self.f.overblik()["filer"], [])
        self.assertFalse((self.mappe / "flaade.db").exists())
        p = self.f.proev({"tekst": LAD})
        self.assertEqual((p["antal"], p["kendte"], p["biler"], p["summer"], p["udenSlut"]), (1, 0, 1, {"el": 20.0}, 0))
        self.assertFalse((self.mappe / "flaade.db").exists())
        self.assertEqual(self.f.importer({"tekst": LAD, "navn": "a.csv"}), {"nye": 1, "kendte": 0})
        if os.name != "nt":
            self.assertEqual((self.mappe / "flaade.db").stat().st_mode & 0o777, 0o600)
        self.assertEqual(self.f.overblik()["ialt"]["venter"], 1)
        self.assertIsNone(self.hent())
        o = self.f.overblik()
        # 9:30-11:30 UTC: en fjerdedel i 9 (300), halvdelen i 10 (100) og en fjerdedel i 11 (300), tillagt 2,65.
        self.assertEqual((o["ialt"]["co2"], o["ialt"]["venter"]), (round(20 * (200 + 2.65) / 1000, 3), 0))
        self.assertEqual([k[1] for k in self.net.kald], [["DK2"], ["DK2"]])

    def test_et_aar_i_begge_landsdele_er_faa_kald(self) -> None:
        dage = [datetime(2026, 1, 1, 9) + timedelta(days=i) for i in range(0, 350, 7)]
        self.f.importer({"tekst": "Start;Slut;Regnr;kWh;Sted\n" + "".join(f"{d};{d + timedelta(hours=2)};EL1111{i % 3};10;{'2100 København' if i % 2 else '8000 Aarhus'}\n" for i, d in enumerate(dage))})
        self.assertIsNone(self.hent())
        self.assertEqual(self.f.overblik()["ialt"]["co2"], round(len(dage) * 10 * 202.65 / 1000, 3))
        self.assertEqual(len(self.net.kald), 4)

    def test_samme_raekke_i_to_filer_taeller_en_gang(self) -> None:
        to = TANK + TANK.splitlines()[1] + "\n"
        self.assertEqual(self.f.importer({"tekst": TANK}), {"nye": 2, "kendte": 0})
        self.assertEqual(self.f.proev({"tekst": to})["kendte"], 2)
        self.assertEqual(self.f.importer({"tekst": to}), {"nye": 1, "kendte": 2})
        self.assertEqual([f["antal"] for f in self.f.overblik()["filer"]], [3, 2])
        self.f.fjern({"fil": 2})
        self.assertEqual(self.f.overblik()["ialt"]["antal"], 2)
        self.f.fjern({"fil": 1})
        self.assertEqual(self.f.overblik()["biler"], [])
        self.f.fjern({"alt": True})
        self.assertFalse((self.mappe / "flaade.db").exists())

    def test_perioder(self) -> None:
        self.f.importer({"tekst": TANK + "31-12-2025 23:30;AB12345;diesel;10;;\n01-02-2026;AB12345;diesel;10;;\n"})
        o = self.f.overblik()
        self.assertEqual((o["periode"], o["maaneder"], o["ialt"]["antal"]), ("2026", ["2026-02", "2026-01", "2025-12"], 3))
        self.assertEqual(self.f.overblik("2025-12")["ialt"]["diesel"], 10)
        self.assertEqual(self.f.overblik("20")["periode"], "2026")
        self.assertEqual(self.f.overblik("2026-01' OR 1")["periode"], "2026")

    def test_tal_der_kommer_senere(self) -> None:
        self.net.svar["DeclarationGridEmission"] = (200, None, '{"records": []}')
        self.f.importer({"tekst": LAD.replace("2026-12-01 10:30", "2026-12-22 20:30").replace("2026-12-01 12:30", "2026-12-22 21:30")})
        self.assertEqual(self.hent(), 3600)  # timen 20-21 UTC er ikke slut
        self.nu += timedelta(hours=2)
        self.assertEqual(self.hent(), 3600)
        o = self.f.overblik()["ialt"]
        self.assertEqual((o["venter"], o["foreloebig"], o["co2"]), (0, 1, round(20 * 202 / 1000, 3)))
        del self.net.svar["DeclarationGridEmission"]
        self.nu += timedelta(days=2)
        self.assertIsNone(self.hent())
        self.assertEqual(self.f.overblik()["ialt"]["co2"], round(20 * 202.65 / 1000, 3))

    def test_pause_og_huller(self) -> None:
        self.f.importer({"tekst": LAD})
        self.net.svar["CO2Emis"] = (429, "60", "")
        self.assertGreaterEqual(self.hent(), 60)
        antal = len(self.net.kald)
        self.assertGreater(self.hent(), 0)
        self.assertEqual(len(self.net.kald), antal)  # der spørges ikke i pausen
        self.assertTrue(self.f.overblik()["pause"])
        self.nu += timedelta(minutes=10)
        self.net.svar["CO2Emis"] = (200, None, '{"records": []}')
        self.assertIsNone(self.hent())
        self.assertEqual(self.f.overblik()["ialt"]["ukendt"], 1)

    def test_pause_mellem_de_to_kald(self) -> None:
        self.f.importer({"tekst": LAD})
        self.net.svar["DeclarationGridEmission"] = (429, None, "Try again in 6 seconds.")
        self.assertEqual(self.hent(), 11)
        del self.net.svar["DeclarationGridEmission"]
        self.nu += timedelta(seconds=11)
        self.assertIsNone(self.hent())
        self.assertEqual([k[0] for k in self.net.kald], ["CO2Emis", "DeclarationGridEmission", "DeclarationGridEmission"])

    def test_hul_paa_en_time(self) -> None:
        self.f.importer({"tekst": LAD})
        t = [{"Minutes5UTC": f"2026-12-01T{h}:00:00", "PriceArea": "DK2", "CO2Emission": v} for h, v in (("09", 100), ("11", 200))]
        self.net.svar["CO2Emis"] = (200, None, json.dumps({"records": t}))
        self.assertIsNone(self.hent())
        o = self.f.overblik()["ialt"]
        self.assertEqual((o["ukendt"], o["co2"]), (0, round(20 * (150 + 2.65) / 1000, 3)))

    def test_kun_paa_computeren_selv(self) -> None:
        server = start.lav_server(self.p, "127.0.0.1", 0)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        url = f"http://127.0.0.1:{server.server_address[1]}"

        def kald(sti: str, d=None):
            r = urllib.request.Request(url + sti, None if d is None else json.dumps(d).encode(), {"Content-Type": "application/json"})
            try:
                with urllib.request.urlopen(r, timeout=5) as s:
                    return s.status, s.read()
            except urllib.error.HTTPError as f:
                return f.code, f.read()

        for sti in ("/flaade", "/flaade.js", "/api/flaade?periode=2026"):
            self.assertEqual(kald(sti)[0], 200, sti)
        stor = TANK + "".join(f"03-01-2026;AB12345;diesel;{i},5;1;{'x' * 40}\n" for i in range(1, 1900))
        self.assertEqual(json.loads(kald("/api/flaade/importer", {"tekst": stor})[1])["nye"], 1901)
        self.assertEqual(json.loads(kald("/api/flaade/proev", {"tekst": "a"})[1])["fejl"], "tom")
        self.assertEqual(kald("/api/flaade/fjern", {"fil": "1"})[0], 400)
        self.assertEqual(kald("/api/indstillinger", {"x": "x" * 70_000})[0], 413)
        # Den samme server set fra en anden computer på netværket.
        svar = server.RequestHandlerClass
        oprindelig = svar.setup

        def udefra(selv) -> None:
            oprindelig(selv)
            selv.client_address = ("192.168.1.20", 5)

        svar.setup = udefra
        for sti, d in (("/flaade", None), ("/api/flaade", None), ("/api/flaade/proev", {"tekst": TANK}), ("/api/flaade/fjern", {"alt": True})):
            self.assertEqual(kald(sti, d)[0], 403, sti)
        self.assertEqual(kald("/api/status")[0], 200)


if __name__ == "__main__":
    unittest.main()
