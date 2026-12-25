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
from http.server import BaseHTTPRequestHandler, HTTPServer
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
        elif navn == "DeclarationGridmix":
            # Vedvarende i alt: 60 % i lige timer og 20 % i ulige, delt på to kilder.
            r = [{"HourUTC": t.isoformat(), "PriceArea": o, "Version": "Final", "SharePPM": 100_000 if t.hour % 2 else 300_000} for o in omr for t in timer for _ in (0, 1)]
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

    def test_koersel_og_km_stand(self) -> None:
        f = self.laes("Dato;Regnr;Km\n01-12-2026;EL11111;42,5\n01-12-2026;EL11111;6000\n")
        self.assertEqual((f["slags"], f["raekker"][0]["type"], f["raekker"][0]["maengde"], f["fejl"][0]["fejl"]), ("koersel", "km", 42.5, "for_meget"))
        f = self.laes("Dato;Regnr;Km-stand\n01-12-2026;EL11111;123.456\n01-12-2026;EL11111;x\n")
        self.assertEqual((f["mangler"], f["raekker"][0]["type"], f["raekker"][0]["stand"], len(f["fejl"])), ([], "stand", 123456, 1))
        # En ulæselig km-stand koster ikke tankningen.
        f = self.laes("Dato;Regnr;Vare;Liter;Kilometerstand\n01-12-2026;AB12345;Diesel;40;ukendt\n02-12-2026;AB12345;Diesel;40;12 345 km\n")
        self.assertEqual([r["stand"] for r in f["raekker"]], [None, 12345])
        self.assertEqual(self.laes("Dato;Regnr\n01-12-2026;EL11111\n", slags="koersel")["mangler"], ["km"])

    def test_forkerte_km_stande(self) -> None:
        def g(*km):
            return [s[2] for s in flaade.gode_stande([(f"2026-01-{i + 1:02}T12:00:00Z", "2026-01", k) for i, k in enumerate(km)])]

        self.assertEqual(g(), [])
        self.assertEqual(g(10_000, 10_400, 99_999, 10_900, 1, 11_200), [10_000, 10_400, 10_900, 11_200])
        self.assertEqual(g(10_000, 10_400, 990_000), [10_000, 10_400])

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
        self.ha, self.ha_kald = {}, []
        self.p = start.Program(self.mappe, self.net, lambda: self.nu, self.ha_svar)
        self.f = self.p.flaade

    def ha_svar(self, adresse: str, noegle: str):
        self.ha_kald.append((adresse, noegle))
        if isinstance(self.ha, Exception):
            raise self.ha
        return self.ha

    def test_home_assistant(self) -> None:
        self.assertIsNone(self.f.hent_ha())
        def lad(dag: int, kwh: float = 10, sted: str = "hjemme") -> dict:
            return {"start": f"2026-12-{dag:02}T09:30:00Z", "slut": f"2026-12-{dag:02}T11:30:00Z", "kwh": kwh, "sted": sted}

        self.ha = {"biler": [{"id": "a", "navn": "EL 11 111", "omraade": "DK2", "ladninger": [lad(1), lad(2, 5, "ude")]}, {"id": "b", "navn": "Tesla", "omraade": "DK1", "ladninger": [lad(1, 7)]}]}
        n = "x" * 40
        for d in (None, {}, {"adresse": "", "noegle": n}, {"adresse": "ha", "noegle": "kort"}, {"adresse": "ha", "noegle": n + "\n" + n}):
            with self.assertRaises(flaade.FlaadeFejl):
                self.f.forbind_ha(d)
        self.assertEqual(self.ha_kald, [])
        self.f.forbind_ha({"adresse": " ha:8123 ", "noegle": n})
        o = self.f.overblik()
        self.assertEqual((o["ialt"]["kwh"], [(b["id"], b["plade"]) for b in o["ha"]["biler"]]), (15, [("a", "EL11111"), ("b", None)]))
        self.assertNotIn(n, json.dumps(o))
        self.f.ha_biler({"id": "b", "plade": "te 22 222"})
        self.assertEqual(self.f.hent_ha(), 1800)
        self.assertEqual(self.f.overblik()["ialt"]["kwh"], 22)
        self.hent()
        self.assertEqual(self.f.overblik()["ialt"]["co2"], round(22 * 202.65 / 1000, 3))
        # Samme ladning i operatørens fil: filen gælder, og Home Assistants kommer igen, når filen fjernes.
        self.f.importer({"tekst": LAD})
        self.nu += timedelta(hours=1)
        self.f.hent_ha()
        o = self.f.overblik()
        self.assertEqual((o["ialt"]["kwh"], [f["antal"] for f in o["filer"]]), (32, [1, 2]))
        self.f.fjern({"fil": o["filer"][0]["nr"]})
        self.f.hent_ha()
        self.assertEqual(self.f.overblik()["ialt"]["kwh"], 22)
        self.f.ha_biler({"id": "b", "plade": ""})
        self.assertEqual(self.f.overblik()["ialt"]["kwh"], 15)
        with self.assertRaises(flaade.FlaadeFejl):
            self.f.ha_biler({"id": "c", "plade": "AB12345"})
        # Fejl ses, og de gamle tal bliver. Noget uforståeligt ændrer ikke noget.
        for svar in (flaade.FlaadeFejl("ha_noegle"), {"biler": [{"id": "a"}]}, []):
            self.ha = svar
            self.nu += timedelta(hours=1)
            self.f.hent_ha()
            o = self.f.overblik()
            self.assertEqual((o["ialt"]["kwh"], o["ha"]["fejl"]), (15, "ha_noegle" if isinstance(svar, Exception) else "ha_svar"))
        self.f.fjern({"fil": o["ha"]["nr"]})
        o = self.f.overblik()
        self.assertEqual((o["ha"], o["biler"]), (None, []))
        self.assertNotIn(n.encode(), (self.mappe / "flaade.db").read_bytes())

    def test_noeglen_kommer_kun_det_rigtige_sted_hen(self) -> None:
        kald = []

        class Ha(BaseHTTPRequestHandler):
            def do_GET(selv) -> None:  # noqa: N802, N805
                kald.append((selv.path, selv.headers.get("Authorization")))
                viderestil = selv.headers["Authorization"] == "Bearer omvej"
                selv.send_response(302 if viderestil else 401 if selv.headers["Authorization"] == "Bearer nej" else 200)
                if viderestil:
                    selv.send_header("Location", "/et/andet/sted")
                selv.end_headers()
                selv.wfile.write(b'{"biler": []}')

            def log_message(self, *_) -> None:
                pass

        server = HTTPServer(("127.0.0.1", 0), Ha)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        her = f"127.0.0.1:{server.server_address[1]}"
        self.assertEqual(start.ha_ladninger(f"http://{her}/lovelace", "n"), {"biler": []})
        for noegle, fejl in (("nej", "ha_noegle"), ("omvej", "ha_svar")):
            with self.assertRaises(flaade.FlaadeFejl) as f:
                start.ha_ladninger(her, noegle)
            self.assertEqual(f.exception.d["fejl"], fejl)
        self.assertEqual(kald, [("/api/energimoduler/ladninger", f"Bearer {n}") for n in ("n", "nej", "omvej")])
        for adresse in ("http://example.com", "example.com:8123", "http://8.8.8.8", "ftp://ha.local", "http://a:b@ha.local", "http://[", "http://ha.local:x", ""):
            with self.assertRaises(flaade.FlaadeFejl) as f:
                start.ha_ladninger(adresse, "n")
            self.assertEqual(f.exception.d["fejl"], "ha_adresse", adresse)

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
        self.assertEqual([k[1] for k in self.net.kald], [["DK2"]] * 3)

    def test_et_aar_i_begge_landsdele_er_faa_kald(self) -> None:
        dage = [datetime(2026, 1, 1, 9) + timedelta(days=i) for i in range(0, 350, 7)]
        self.f.importer({"tekst": "Start;Slut;Regnr;kWh;Sted\n" + "".join(f"{d};{d + timedelta(hours=2)};EL1111{i % 3};10;{'2100 København' if i % 2 else '8000 Aarhus'}\n" for i, d in enumerate(dage))})
        self.assertIsNone(self.hent())
        self.assertEqual(self.f.overblik()["ialt"]["co2"], round(len(dage) * 10 * 202.65 / 1000, 3))
        self.assertEqual(len(self.net.kald), 6)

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
        # CO2 vises allerede, med reserven for de andre gasser.
        o = self.f.overblik()["ialt"]
        self.assertEqual((o["foreloebig"], o["co2"]), (1, round(20 * 202 / 1000, 3)))
        del self.net.svar["DeclarationGridEmission"]
        self.nu += timedelta(seconds=11)
        self.assertIsNone(self.hent())
        self.assertEqual([k[0] for k in self.net.kald], ["CO2Emis", "DeclarationGridEmission", "DeclarationGridEmission", "DeclarationGridmix"])
        self.assertEqual(self.f.overblik()["ialt"]["co2"], round(20 * 202.65 / 1000, 3))

    def test_scope_og_km(self) -> None:
        self.f.importer({"tekst": "Dato;Regnr;Vare;Liter;Km-stand\n20-12-2025;AB12345;Diesel;10;1000\n10-01-2026;AB12345;Diesel;10;1500\n10-02-2026;AB12345;Diesel;10;2500\n10-02-2026;CD67890;Benzin;10;\n"})
        self.f.importer({"tekst": LAD})
        self.hent()
        o = self.f.overblik("2026")
        el = o["scope"]["2"]
        self.assertEqual((o["scope"]["1"], o["scope"]["3"], o["ialt"]["km"]), (round(20 * 2.699 + 24.51, 3), 0, 1500))
        self.assertEqual({b["plade"]: b["km"] for b in o["biler"]}, {"AB12345": 1500, "CD67890": None, "EL11111": None})
        self.assertEqual({b["plade"]: b["km"] for b in self.f.overblik("2026-02")["biler"]}["AB12345"], 1000)
        for p in ("EL11111", "CD67890"):
            self.f.ret_bil({"plade": p, "ejer": "privat"})
        o = self.f.overblik("2026")
        self.assertEqual((o["scope"]["1"], o["scope"]["2"], o["scope"]["3"]), (53.98, 0, round(24.51 + el, 3)))
        # Ture går før km-stand, og det skrevne tal går før begge.
        self.f.importer({"tekst": "Dato;Regnr;Km\n10-02-2026;AB12345;70\n11-02-2026;AB12345;80\n"})
        self.assertEqual(self.f.overblik("2026")["ialt"]["km"], 150)
        self.f.ret_bil({"plade": "AB12345", "aar": 2026, "km": 1600})
        self.assertEqual((self.f.overblik("2026")["ialt"]["km"], self.f.overblik("2026-02")["ialt"]["km"]), (1600, 150))
        self.f.ret_bil({"plade": "AB12345", "aar": 2026, "km": None})
        self.assertEqual(self.f.overblik("2026")["ialt"]["km"], 150)
        for d in (None, {}, {"plade": "XX99999", "ejer": "firma"}, {"plade": "AB12345", "ejer": "x"}, {"plade": "AB12345", "aar": 2026, "km": -1}, {"plade": "AB12345", "aar": 2026, "km": True}):
            with self.assertRaises(flaade.FlaadeFejl):
                self.f.ret_bil(d)
        for f in self.f.overblik()["filer"]:
            self.f.fjern({"fil": f["nr"]})
        self.assertEqual(self.f._koer(lambda db: db.execute("SELECT COUNT(*) FROM biler").fetchone()[0]), 0)

    def test_udvikling(self) -> None:
        self.f.importer({"tekst": TANK + "31-12-2025 23:30;AB12345;diesel;10;;\n"})
        u = self.f.overblik("2026")["udvikling"]
        self.assertEqual((u[0]["maaned"], u[-1]["maaned"], u[0]["diesel"], u[0]["co2"]["benzin"]), ("2026-01", "2026-12", 48.2, 2541.07))
        u = self.f.overblik("2026-01")["udvikling"]
        self.assertEqual((len(u), u[0]["maaned"], u[-2]["diesel"], u[-1]["maaned"]), (12, "2025-02", 10, "2026-01"))

    def test_groen_stroem(self) -> None:
        self.f.importer({"tekst": LAD + "2026-12-01 10:30;2026-12-01 12:30;EL11111;7;Vej 1, 2100 København\n".replace("7;", "0,0;")})
        self.assertIsNone(self.hent())
        g = self.f.overblik()["groen"]
        # Halvdelen i en lige time (60 %) og halvdelen i ulige (20 %). Døgnets fire bedste er alle 60 %.
        self.assertEqual((g["kwh"], g["andel"], g["nettet"], g["bedste"], g["uden"]), (20, 0.4, 0.4, 0.6, 0))
        self.assertEqual([(i, t["kwh"], t["groen"]) for i, t in enumerate(g["timer"]) if t["kwh"]], [(10, 5, 1), (11, 10, 6), (12, 5, 1)])

    def test_mislykket_kald_proeves_igen(self) -> None:
        self.f.importer({"tekst": LAD.replace("2026-12-01", "2026-03-01")})
        self.net.svar["DeclarationGridmix"] = (500, None, "")
        self.assertEqual(self.hent(), 3600)
        o = self.f.overblik()
        self.assertEqual((o["ialt"]["venter"], o["groen"]), (0, {"kwh": 0, "uden": 20}))
        del self.net.svar["DeclarationGridmix"]
        self.nu += timedelta(hours=1)
        self.assertIsNone(self.hent())
        self.assertEqual(self.f.overblik()["groen"]["kwh"], 20)

    def test_fil_fra_foerste_udgave(self) -> None:
        self.f.importer({"tekst": TANK})
        self.f.importer({"tekst": LAD})
        self.hent()

        def tilbage(db) -> None:
            db.executescript("DROP TABLE biler; DROP TABLE km_aar; DROP TABLE elnet; CREATE TABLE elnet(omraade TEXT, time INTEGER, co2 REAL, andre REAL, hentet INTEGER);"
                             "CREATE TABLE r2 AS SELECT id, plade, type, start, slut, maaned, maengde, beloeb, sted, omraade, co2, tilstand FROM raekker; DROP TABLE raekker; ALTER TABLE r2 RENAME TO raekker; PRAGMA user_version=0")

        self.f._koer(tilbage)
        self.assertEqual(self.f.overblik()["ialt"]["antal"], 3)
        self.assertIsNone(self.hent())
        self.assertEqual(self.f.overblik()["groen"]["andel"], 0.4)

    def test_rapport(self) -> None:
        with self.assertRaises(flaade.FlaadeFejl):
            self.f.rapport("2026")
        self.f.importer({"tekst": TANK})
        self.f.importer({"tekst": LAD + "2026-11-01 10:00;2026-11-01 11:00;EL22222;10;Vej 1, 2100 København\n"})
        self.f.importer({"tekst": "Start;Slut;Bil;kWh;Land\n2026-12-02 10:00;2026-12-02 11:00;EL11111;5;SE\n"})
        self.hent()
        self.f.ret_bil({"plade": "EL22222", "ejer": "privat"})
        self.f.ret_bil({"plade": "CD67890", "ejer": "privat"})
        r = self.f.rapport("2026")
        e = r["energi"]
        self.assertEqual([round(e[k], 3) for k in ("iAlt", "elGroen", "elAnden", "elUkendt", "diesel", "benzin")], [round(25 + 48.2 * 9.964, 3), 8, 12, 5, round(48.2 * 9.964, 3), 0])
        self.assertEqual((r["marked"]["aar"], round(r["marked"]["co2"], 4), r["el"]["privat"], r["slut"]), (2025, round(20 * 0.34807, 4), 10, False))
        # Månederne og bilerne giver tilsammen det samme som scope.
        for n in "123":
            self.assertAlmostEqual(sum(m[n] for m in r["maaneder"]), r["scope"][n], 2)
        self.assertAlmostEqual(sum(b["co2"] for b in r["biler"]), sum(r["scope"].values()), 2)
        self.assertEqual((r["ialt"]["ukendt"], r["maaneder"][-1]["mangler"]), (1, 1))
        self.assertTrue(self.f.rapport("2026-11")["slut"])
        alle = self.f.raekker("2026")["raekker"]
        self.assertEqual((len(alle), alle[1]["ejer"], len(self.f.raekker("2026-12")["raekker"])), (5, "privat", 2))
        with self.assertRaises(flaade.FlaadeFejl):
            self.f.raekker("%")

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

        for sti in ("/flaade", "/flaade.js", "/flaade-rapport", "/flaade-rapport.js", "/api/flaade?periode=2026", "/api/flaade/raekker?periode=2026"):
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
        for sti, d in (("/flaade", None), ("/flaade-rapport", None), ("/api/flaade", None), ("/api/flaade/rapport", None), ("/api/flaade/raekker?periode=2026", None), ("/api/flaade/proev", {"tekst": TANK}), ("/api/flaade/fjern", {"alt": True})):
            self.assertEqual(kald(sti, d)[0], 403, sti)
        self.assertEqual(kald("/api/status")[0], 200)


if __name__ == "__main__":
    unittest.main()
