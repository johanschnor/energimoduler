#!/usr/bin/env python3
"""Energimoduler uden Home Assistant: en lille side på din egen computer.

    python3 lokal/start.py              kun på denne computer
    python3 lokal/start.py --netvaerk   også for telefoner og skærme på dit eget netværk

Kræver Python 3.9 eller nyere og intet andet. Beregninger og kort er de samme
filer, som Home Assistant bruger.
"""

from __future__ import annotations

import argparse
import asyncio
import http.client as http_client
import ipaddress
import json
import os
import re
import socket
import ssl
import sys
import tempfile
import threading
import types
import urllib.error
import urllib.request
import webbrowser
from datetime import date, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

HER = Path(__file__).resolve().parent
KODE = HER.parent / "custom_components" / "energimoduler"

if sys.version_info < (3, 9):
    sys.exit("Energimoduler kræver Python 3.9 eller nyere. / Energimoduler needs Python 3.9 or later.")

# Pakkens egen __init__ hører til Home Assistant. Her bruges kun filerne uden.
if "energimoduler" not in sys.modules:
    _pakke = types.ModuleType("energimoduler")
    _pakke.__path__ = [str(KODE)]  # type: ignore[attr-defined]
    sys.modules["energimoduler"] = _pakke

try:
    from energimoduler.beregn import DANSK_TID, UTC
except Exception as fejl:  # Windows har ikke selv en liste over tidszoner
    if type(fejl).__name__ != "ZoneInfoNotFoundError":
        raise
    sys.exit("Kør først / First run: python -m pip install tzdata")

from energimoduler.const import KILDE, OMRAADER, VERSION
from energimoduler.energinet import Energinet, EnerginetFejl
from energimoduler.hentning import Lager
from energimoduler.husstand import Husstand, byg
from energimoduler.ladelog import Ladelog
from energimoduler.land import Land
from energimoduler.oekonomi import KONTANT, LAAN, LEASING, POSTER, beregn
from flaade import Flaade, FlaadeFejl

HVERT = 300  # sekunder mellem opdateringer
PORT = 8787
STANDARD: dict[str, Any] = {
    "sprog": None,  # None: browserens
    "omraade": "DK1",
    "moms": True,
    "tillaeg": 0.0,
    "kommune": None,
    "skjult": [],
    "fastprisBil": None,
    "fastprisHus": None,
    "oekonomi": {},
}


def _nu() -> datetime:
    return datetime.now(UTC)


# --- Nettet ---


def _tls() -> ssl.SSLContext:
    # Python fra python.org på Mac kender ikke systemets certifikater, men de ligger her.
    stier = ssl.get_default_verify_paths()
    mac = "/etc/ssl/cert.pem"
    mangler = not (stier.cafile or stier.capath) and os.path.exists(mac)
    return ssl.create_default_context(cafile=mac if mangler else None)


async def http(url: str) -> tuple[int, str | None, str]:
    """Hent en adresse. Der hentes i en baggrundstråd, så det må gerne vente her."""
    kald = urllib.request.Request(url, headers={"User-Agent": f"energimoduler/{VERSION}"})
    try:
        with urllib.request.urlopen(kald, timeout=30, context=_tls()) as svar:
            return svar.status, None, svar.read().decode()
    except urllib.error.HTTPError as fejl:
        return fejl.code, fejl.headers.get("Retry-After"), fejl.read().decode(errors="replace")
    except (OSError, ValueError) as fejl:
        raise EnerginetFejl(repr(fejl)) from fejl


class _IngenOmvej(urllib.request.HTTPRedirectHandler):
    """Følg ikke en viderestilling: adgangsnøglen måtte så ikke ende et andet sted."""

    def redirect_request(self, *_: Any) -> None:
        return None


def ha_ladninger(adresse: str, noegle: str) -> Any:
    """Ladningerne fra Energimoduler i Home Assistant."""
    if "://" not in adresse:
        adresse = f"http://{adresse}"
    try:
        u = urlsplit(adresse)
        vaert, port = u.hostname, u.port
    except ValueError:
        vaert, port, u = None, None, urlsplit("")
    # Uden https kan nøglen læses undervejs, så det går kun an på eget netværk.
    if not vaert or u.username or not (u.scheme == "https" or (u.scheme == "http" and egen_vaert(u.netloc))):
        raise FlaadeFejl("ha_adresse")
    navn = f"[{vaert}]" if ":" in vaert else vaert
    kald = urllib.request.Request(
        f"{u.scheme}://{navn}{f':{port}' if port else ''}/api/energimoduler/ladninger", headers={"Authorization": f"Bearer {noegle}"}
    )
    aabner = urllib.request.build_opener(_IngenOmvej, urllib.request.HTTPSHandler(context=_tls()))
    try:
        with aabner.open(kald, timeout=20) as svar:
            return json.loads(svar.read(20_000_000))
    except urllib.error.HTTPError as fejl:
        raise FlaadeFejl({401: "ha_noegle", 403: "ha_noegle", 404: "ha_gammel"}.get(fejl.code, "ha_svar")) from None
    except (OSError, ValueError, http_client.HTTPException):
        raise FlaadeFejl("ha_svar") from None


# --- Det, brugeren skriver ---


class Ugyldig(ValueError):
    """Noget i det sendte kan ikke bruges. Teksten vises til brugeren."""


def _tal(v: Any, navn: str, maks: float) -> float | None:
    if v is None or v == "":
        return None
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not 0 <= v <= maks:
        raise Ugyldig(navn)
    return float(v)


def tjek_oekonomi(o: Any) -> dict[str, Any]:
    """Kun de felter, vi kender, og kun tal, der giver mening."""
    if not isinstance(o, dict):
        raise Ugyldig("oekonomi")
    ud: dict[str, Any] = {}
    if (km := _tal(o.get("km_aar"), "km_aar", 500_000)) is not None:
        ud["km_aar"] = km
    for gruppe, poster in POSTER.items():
        ind = o.get(gruppe) or {}
        if not isinstance(ind, dict):
            raise Ugyldig(gruppe)
        felter = {p: _tal(ind.get(p), p, 50_000_000) for p in poster}
        if gruppe == "anskaffelse":
            felter["koebspris"] = _tal(ind.get("koebspris"), "koebspris", 50_000_000)
            felter["afskrivning"] = _tal(ind.get("afskrivning"), "afskrivning", 99)
            maade = ind.get("finansiering") or KONTANT
            if maade not in (KONTANT, LAAN, LEASING):
                raise Ugyldig("finansiering")
            felter["finansiering"] = maade
            if koebt := ind.get("koebsdato"):
                try:
                    felter["koebsdato"] = date.fromisoformat(koebt).isoformat()
                except (TypeError, ValueError):
                    raise Ugyldig("koebsdato") from None
        ud[gruppe] = {k: v for k, v in felter.items() if v is not None}
    return ud


def tjek_indstillinger(ny: Any) -> dict[str, Any]:
    """De indstillinger, siden må ændre."""
    if not isinstance(ny, dict):
        raise Ugyldig("indstillinger")
    ud = {}
    for navn, v in ny.items():
        if navn == "sprog" and v in (None, "da", "en"):
            ud[navn] = v
        elif navn == "omraade" and v in OMRAADER:
            ud[navn] = v
        elif navn == "moms" and isinstance(v, bool):
            ud[navn] = v
        elif navn == "tillaeg":
            ud[navn] = _tal(v, navn, 10) or 0.0
        elif navn in ("fastprisBil", "fastprisHus"):
            ud[navn] = _tal(v, navn, 20)
        elif navn == "kommune" and (v is None or (isinstance(v, str) and re.fullmatch(r"\d{3}", v))):
            ud[navn] = v
        elif navn == "skjult" and isinstance(v, list) and all(isinstance(x, str) and len(x) < 40 for x in v):
            ud[navn] = v[:50]
        elif navn == "oekonomi":
            ud[navn] = tjek_oekonomi(v)
        else:
            raise Ugyldig(navn)
    return ud


def _gem(fil: Path, indhold: Any) -> None:
    """Skriv ved siden af, og byt om til sidst, så filen aldrig er halv."""
    fil.parent.mkdir(parents=True, exist_ok=True)
    fd, midlertidig = tempfile.mkstemp(dir=fil.parent, suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(indhold, f, ensure_ascii=False)
    os.replace(midlertidig, fil)


def _laes(fil: Path) -> dict[str, Any]:
    if not fil.exists():
        return {}
    try:
        d = json.loads(fil.read_text(encoding="utf-8"))
        if isinstance(d, dict):
            return d
        raise ValueError("ikke et objekt")
    except ValueError as fejl:
        # Hellere stoppe end at begynde forfra oven i en log, der måske kan reddes.
        sys.exit(f"{fil} kan ikke læses ({fejl}). Ret eller flyt filen, og start igen.")


# --- Programmet ---


class Program:
    """Tal, indstillinger og logge. `laas` holder hver ændring samlet."""

    def __init__(self, mappe: Path, hent: Any = http, ur: Any = _nu, ha: Any = ha_ladninger) -> None:
        self._ur = ur
        self._http = hent
        self._valgfil, self._logfil = mappe / "indstillinger.json", mappe / "log.json"
        self.valg = {**STANDARD, **_laes(self._valgfil)}
        gemt = _laes(self._logfil)
        nu = ur()
        self.bil = Ladelog(gemt["bil"], nu=nu) if gemt.get("bil") else None
        self.hus = Husstand(gemt["hus"], nu=nu) if gemt.get("hus") else None
        self.sted_kendt = bool(gemt.get("stedKendt"))
        self.lager = Lager()
        self.land = asyncio.run(self._lav_land())
        self.laas = threading.Lock()
        # Hentning kan tage mange sekunder og må ikke holde siden tilbage.
        self._net = threading.Lock()
        self.vaek = threading.Event()
        self.flaade = Flaade(mappe / "flaade.db", hent, self.lager, self._net, ur, ha)

    async def _lav_land(self) -> Land:
        # Python 3.9 kan kun lave asyncio.Lock, mens en løkke kører.
        return Land(self._http, self.lager, self._ur)

    def _omraadet(self, nu: datetime) -> dict[str, Any]:
        v = self.valg
        return self.lager.byg(v["omraade"], nu, v["moms"], v["tillaeg"])

    def opdater(self) -> float:
        """Hent det, der er blevet for gammelt. Giver sekunder, til der skal prøves igen."""
        with self._net:
            nu = self._ur()
            fejl = asyncio.run(self.lager.opdater(Energinet(self._http, self.valg["omraade"]), nu))
        if fejl:
            print(f"{nu.astimezone(DANSK_TID):%H.%M} {fejl}", flush=True)
        with self.laas:
            self._ryd_op()
        rest = (self.lager.pause_til - nu).total_seconds() if self.lager.pause_til else 0
        return min(rest, HVERT) if rest > 0 else HVERT

    def _ryd_op(self) -> None:
        nu = self._ur()
        timer = self._omraadet(nu)["timer"]
        if self.bil:
            self.bil.saet_timer(timer, nu)
            self.bil.ryd_op(nu, self.valg["fastprisBil"])
        if self.hus:
            self.hus.saet_timer(timer, nu)
            self.hus.ryd_op()
        self._gem_log()

    def _gem_log(self) -> None:
        if self.bil or self.hus:
            _gem(self._logfil, {
                "bil": self.bil.d if self.bil else None,
                "hus": self.hus.d if self.hus else None,
                "stedKendt": self.sted_kendt,
            })  # fmt: skip

    def koer(self) -> None:
        """Baggrundstråden. Den må ikke stoppe, fordi én opdatering går galt."""
        while True:
            try:
                vent = self.opdater()
            except Exception as fejl:  # noqa: BLE001
                print(f"Opdateringen fejlede: {fejl!r}", flush=True)
                vent = 60.0
            self.vaek.wait(vent)
            self.vaek.clear()

    def gem_valg(self, ny: Any) -> dict[str, Any]:
        """Ret indstillingerne."""
        rettet = tjek_indstillinger(ny)
        with self.laas:
            nyt_omraade = rettet.get("omraade", self.valg["omraade"]) != self.valg["omraade"]
            self.valg = {**self.valg, **rettet}
            _gem(self._valgfil, self.valg)
        if nyt_omraade:
            self.vaek.set()  # hent det nye område nu
        return self.valg

    def maaling(self, m: Any) -> dict[str, Any]:
        """En aflæsning: {"maaler": "bil" | "hus", "kwh": 4120.6, "lader": true, "hjemme": true}."""
        if not isinstance(m, dict) or m.get("maaler") not in ("bil", "hus"):
            raise Ugyldig("maaler")
        kwh = _tal(m.get("kwh"), "kwh", 1e9)
        if kwh is None:
            raise Ugyldig("kwh")
        for felt in ("lader", "hjemme"):
            if m.get(felt) is not None and (not isinstance(m[felt], bool) or m["maaler"] == "hus"):
                raise Ugyldig(felt)
        nu = self._ur()
        with self.laas:
            timer = self._omraadet(nu)["timer"]
            if m["maaler"] == "hus":
                self.hus = self.hus or Husstand(nu=nu)
                self.hus.saet_timer(timer, nu)
                self.hus.maal(kwh, nu, uaendret_til=None, fastpris=self.valg["fastprisHus"])
            else:
                self.bil = self.bil or Ladelog(nu=nu)
                self.bil.saet_timer(timer, nu)
                hjemme = m.get("hjemme")
                self.sted_kendt = self.sted_kendt or hjemme is not None
                # Uden et sted er det en ladeboks derhjemme, som i Home Assistant.
                sted = "hjemme" if hjemme or not self.sted_kendt else "ukendt" if hjemme is None else "ude"
                if m.get("lader") is not None:
                    self.bil.saet_lader(m["lader"], nu)
                self.bil.maal(kwh, nu, uaendret_til=None, sted=sted, fastpris=self.valg["fastprisBil"])
            self._gem_log()
        return {"ok": True}

    # --- Kortenes tal, i samme format som Home Assistant sender dem ---

    def kort(self, slags: str) -> dict[str, Any]:
        """Svaret til et kort."""
        if slags in ("abonner_kommune", "abonner_danmark"):
            nr = self.valg["kommune"]
            if slags == "abonner_kommune" and not nr:
                return {"fejl": "ingen_kommune"}
            with self._net:
                return asyncio.run(self.land.danmark() if slags == "abonner_danmark" else self.land.kommune(nr))[0]
        nu = self._ur()
        with self.laas:
            d = self._omraadet(nu)
            if slags == "abonner":
                return d if d["timer"] or d["mix"] else {"fejl": "ingen_data"}
            faelles = {"pris": d["pris"], "kilde": KILDE}
            if slags == "abonner_bil" and self.bil:
                fast = self.valg["fastprisBil"]
                return {"navn": "", "stedKendt": self.sted_kendt, "fastpris": fast, **faelles, **self.bil.oversigt(nu, fast)}
            if slags == "abonner_husstand" and (self.bil or self.hus):
                b = self.bil
                return {
                    "fastpris": self.valg["fastprisHus"], **faelles,
                    **byg(nu, self.hus, b.pr_maaned() if b else None, b.d["siden"] if b else None),
                }  # fmt: skip
            if slags == "abonner_oekonomi":
                maalt = self.bil.sidste_maaned(nu, self.valg["fastprisBil"]) if self.bil else None
                return {"navn": "", "harBil": self.bil is not None, **beregn(self.valg["oekonomi"], maalt, nu.astimezone(DANSK_TID).date())}
        return {"fejl": {"abonner_bil": "ingen_bil", "abonner_husstand": "ingen_maaler"}[slags]}

    def vises(self) -> list[str]:
        """De kort, der har noget at vise."""
        with self.laas:
            hus, bil, v = self.hus, self.bil, self.valg
            klar = {
                "elpris": True, "co2": True, "mix": True, "ladninger": bil, "hjemme-ude": bil and self.sted_kendt,
                "oekonomi": beregn(v["oekonomi"], None, self._ur().date())["udfyldt"],
                "husstand": hus, "aftryk": hus or bil, "kommune": v["kommune"], "danmark": True,
            }  # fmt: skip
        return [k for k, v in klar.items() if v]

    def status(self) -> dict[str, Any]:
        """Alt, siden skal bruge for at tegne sig selv."""
        return {"version": VERSION, "valg": self.valg, "klar": self.vises(), "poster": {g: list(p) for g, p in POSTER.items()}}


# --- Webserveren ---

KORT = {"abonner", "abonner_bil", "abonner_husstand", "abonner_oekonomi", "abonner_kommune", "abonner_danmark"}
FILER = {
    "/": (HER / "index.html", "text/html"),
    "/lokal.js": (HER / "lokal.js", "text/javascript"),
    "/visning.js": (KODE / "frontend" / "visning.js", "text/javascript"),
    "/energimoduler.js": (KODE / "frontend" / "energimoduler.js", "text/javascript"),
    "/flaade": (HER / "flaade.html", "text/html"),
    "/flaade.js": (HER / "flaade.js", "text/javascript"),
    "/flaade-rapport": (HER / "flaade-rapport.html", "text/html"),
    "/flaade-rapport.js": (HER / "flaade-rapport.js", "text/javascript"),
    "/tekster/da.json": (KODE / "translations" / "da.json", "application/json"),
    "/tekster/en.json": (KODE / "translations" / "en.json", "application/json"),
}
# Den lille ZIP kun til flåden (scripts/flaade_zip.py) har ikke kortenes filer med.
KUN_FLAADE = not (HER / "index.html").exists()
if KUN_FLAADE:
    FILER = {sti: v for sti, v in FILER.items() if v[0].exists()}
    FILER["/"] = FILER["/flaade"]
STOERST = 64_000
STOERSTE_FIL = 12_000_000


def egen_vaert(vaert: str | None) -> bool:
    """Kun adresser i hjemmet. Ellers kunne en fremmed side pege sit eget navn på programmet."""
    navn = (urlsplit(f"//{vaert or ''}").hostname or "").lower()
    if navn == "localhost" or navn.endswith((".local", ".lan", ".home", ".home.arpa")) or (navn and "." not in navn and ":" not in navn):
        return True
    try:
        ip = ipaddress.ip_address(navn)
    except ValueError:
        return False
    return ip.is_private or ip.is_loopback


def lav_server(program: Program, adresse: str, port: int) -> ThreadingHTTPServer:
    """Webserveren til ét program."""

    class Svar(BaseHTTPRequestHandler):
        server_version = "energimoduler"
        sys_version = ""
        timeout = 60

        def _send(self, status: int, indhold: bytes, slags: str) -> None:
            self.send_response(status)
            self.send_header("Content-Type", f"{slags}; charset=utf-8")
            self.send_header("Content-Length", str(len(indhold)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Frame-Options", "SAMEORIGIN")
            self.end_headers()
            try:
                self.wfile.write(indhold)
            except ConnectionError:
                pass  # siden blev lukket imens

        def _json(self, d: Any, status: int = 200) -> None:
            self._send(status, json.dumps(d, ensure_ascii=False).encode(), "application/json")

        def _maa(self, sti: str) -> bool:
            """Flåden er personoplysninger og kan kun åbnes på computeren selv, også med --netvaerk."""
            return not sti.startswith(("/flaade", "/api/flaade")) or ipaddress.ip_address(self.client_address[0]).is_loopback

        def do_GET(self) -> None:  # noqa: N802
            if not egen_vaert(self.headers.get("Host")):
                return self._json({"fejl": "vaert"}, 403)
            sti = urlsplit(self.path)
            if not self._maa(sti.path):
                return self._json({"fejl": "Flåden kan kun åbnes på den computer, programmet kører på. / The fleet can only be opened on the computer running the program."}, 403)
            if sti.path in FILER:
                fil, slags = FILER[sti.path]
                return self._send(200, fil.read_bytes(), slags)
            visning = {"/api/flaade": program.flaade.overblik, "/api/flaade/rapport": program.flaade.rapport, "/api/flaade/raekker": program.flaade.raekker}.get(sti.path)
            if visning:
                try:
                    return self._json(visning(parse_qs(sti.query).get("periode", [""])[0]))
                except FlaadeFejl as fejl:
                    return self._json(fejl.d, 400)
            if sti.path == "/api/status":
                return self._json({**program.status(), "kunFlaade": KUN_FLAADE})
            # Widgets på telefonen bruger samme adresse som i Home Assistant.
            if sti.path.removeprefix("/api/energimoduler/") in ("bil", "husstand", "oekonomi"):
                return self._json(program.kort("abonner_" + sti.path.rsplit("/", 1)[1]))
            slags = parse_qs(sti.query).get("slags", [""])[0]
            if sti.path == "/api/kort" and slags in KORT:
                return self._json(program.kort(slags))
            return self._json({"fejl": "findes_ikke"}, 404)

        def do_POST(self) -> None:  # noqa: N802
            if not egen_vaert(self.headers.get("Host")):
                return self._json({"fejl": "vaert"}, 403)
            # En fremmed side kan ikke sende JSON hertil uden browserens tilladelse.
            if self.headers.get_content_type() != "application/json":
                return self._json({"fejl": "Content-Type: application/json"}, 415)
            if not self._maa(self.path):
                return self._json({"fejl": "kun_egen_computer"}, 403)
            handling = {
                "/api/indstillinger": program.gem_valg, "/api/maaling": program.maaling,
                "/api/flaade/proev": program.flaade.proev, "/api/flaade/importer": program.flaade.importer, "/api/flaade/fjern": program.flaade.fjern, "/api/flaade/bil": program.flaade.ret_bil,
                "/api/flaade/ha": program.flaade.forbind_ha, "/api/flaade/ha/biler": program.flaade.ha_biler,
            }.get(self.path)  # fmt: skip
            if not handling:
                return self._json({"fejl": "findes_ikke"}, 404)
            try:
                laengde = int(self.headers.get("Content-Length") or 0)
                if not 0 < laengde <= (STOERSTE_FIL if self.path.startswith("/api/flaade/") else STOERST):
                    return self._json({"fejl": "laengde"}, 413)
                return self._json(handling(json.loads(self.rfile.read(laengde))))
            except FlaadeFejl as fejl:
                return self._json(fejl.d, 400)
            except Ugyldig as fejl:
                return self._json({"fejl": "ugyldig", "felt": str(fejl)}, 400)
            except ValueError:
                return self._json({"fejl": "json"}, 400)

        def log_message(self, *_: Any) -> None:
            """Stille. Fejl fra Energinet skrives andre steder."""

    class Server(ThreadingHTTPServer):
        daemon_threads = True
        # På Windows ville to programmer ellers kunne dele porten uden en fejl.
        allow_reuse_address = os.name != "nt"

    return Server((adresse, port), Svar)


def _netadresse() -> str:
    """Computerens adresse på hjemmenetværket. Der sendes ikke noget."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.connect(("192.0.2.1", 9))
            return s.getsockname()[0]
        except OSError:
            return socket.gethostname()


def _koerer(adresse: str) -> bool:
    """Om programmet allerede kører der."""
    try:
        # Uden om en eventuel proxy: det er denne computer.
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(f"{adresse}/api/status", timeout=3) as svar:
            return svar.headers.get("Server", "").strip() == "energimoduler"
    except (OSError, http_client.HTTPException):
        return False


def main() -> None:
    """Start, og bliv ved, til der trykkes Ctrl+C."""
    p = argparse.ArgumentParser(description="Energimoduler uden Home Assistant / without Home Assistant")
    p.add_argument("--netvaerk", action="store_true", help="vis også siden for andre på dit eget netværk")
    p.add_argument("--port", type=int, default=PORT)
    p.add_argument("--mappe", type=Path, default=Path.home() / ".energimoduler", help="hvor indstillinger og log gemmes")
    p.add_argument("--uden-browser", action="store_true", help="åbn ikke siden af sig selv")
    a = p.parse_args()
    if KUN_FLAADE and a.netvaerk:
        sys.exit("Flåden kan kun åbnes på denne computer. / The fleet can only be opened on this computer.")
    egen = f"http://localhost:{a.port}"
    side = f"{egen}/flaade" if KUN_FLAADE else egen
    if KUN_FLAADE and _koerer(egen):  # dobbeltklikket igen
        print(f"Programmet kører allerede / Already running: {side}")
        if not a.uden_browser:
            webbrowser.open(side)
        return
    program = Program(a.mappe)
    try:
        server = lav_server(program, "0.0.0.0" if a.netvaerk else "127.0.0.1", a.port)
    except OSError as fejl:
        sys.exit(f"Port {a.port} kan ikke bruges ({fejl.strerror}). Kører programmet allerede? Prøv ellers --port {a.port + 1}")
    if not KUN_FLAADE:
        threading.Thread(target=program.koer, daemon=True).start()
    threading.Thread(target=program.flaade.koer, args=(asyncio.run,), daemon=True).start()
    print(f"Energimoduler {VERSION}: {side}")
    if a.netvaerk:
        print(f"På dit netværk: http://{_netadresse()}:{a.port}. Alle på netværket kan se og rette tallene.")
    print("Stop med Ctrl+C.", flush=True)
    if not a.uden_browser:
        webbrowser.open(side)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print()


if __name__ == "__main__":
    main()
