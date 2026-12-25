"""Flåden: tankninger og ladninger fra CSV-filer, og hvad de giver af CO2 pr. bil, scope og måned.

Alt ligger i én SQLite-fil på computeren. Kun elnettets tal hentes udefra.
Kolonner og faktorer for brændstof er de samme som på offlist.dk.
"""

from __future__ import annotations

import csv
import hashlib
import io
import os
import re
import sqlite3
import threading
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Optional

from energimoduler.beregn import DANSK_TID, UTC, iso, laes_utc
from energimoduler.energinet import EnerginetFejl, EnerginetPause, hent_raekker
from energimoduler.hentning import PAUSE_LUFT

MAKS_RAEKKER = 20_000
BID_TIMER = 183 * 24
# Vedvarende i Energinets deklaration: biomasse og biogas, vand, sol, vind og anden vedvarende.
# Affald tæller ikke med, fordi en del af det er fossilt.
VEDVARENDE = ["R01", "R01-1", "R01-2", "R01-3", "R01-4", "R01-5", "R11x", "R15x", "R16", "R18", "R19"]
SUMMER = ("kwh", "diesel", "benzin", "km", "co2", "beloeb", "medBeloeb", "antal", "venter", "ukendt", "foreloebig")
TANKNING, LADNING, KOERSEL = "tankning", "ladning", "koersel"

# kg CO2e pr. liter. Energistyrelsens standardfaktorer for rapporteringsåret 2025
# (2,398 og 2,658 kg CO2), tillagt metan og lattergas efter IPCC 2006, tabel 3.2.2.
FAKTOR = {"diesel": 2.699, "benzin": 2.451}
# kWh pr. liter efter samme kilde, til energiforbruget i klimaregnskabet (VSME B3).
BRAENDVAERDI = {"diesel": 9.964, "benzin": 9.125}
# g CO2e/kWh: Energinets generelle eldeklaration for strøm købt uden oprindelsesgarantier.
# Et nyt år offentliggøres året efter. Indtil da bruges det seneste.
MARKEDET = {2024: 450.0, 2025: 348.07}
# Metan og lattergas regnet om til CO2 over 100 år (IPCC's 5. hovedrapport).
GWP_CH4, GWP_N2O = 28, 265
# g CO2e/kWh for metan og lattergas, til Energinet har opgjort timen.
RESERVE = 2.0
VERSION = {"Final": 3, "Preliminary": 2, "Initial": 1}

# Første navn er det, skabelonen bruger. Æ, ø, å, mellemrum og tegn er fjernet.
KOLONNER: dict[str, tuple[str, ...]] = {
    "dato": ("dato", "date", "tidspunkt", "transaktionsdato", "koebsdato", "kobsdato", "datotid", "timestamp",
             "start", "starttid", "startdato", "starttidspunkt", "starttime", "startdate", "startet", "started", "begin", "paabegyndt"),
    "tid": ("tid", "klokkeslaet", "klokkeslet", "time", "kl"),
    "slut": ("slut", "sluttid", "slutdato", "sluttidspunkt", "end", "endtime", "enddate", "stop", "stoptid", "stoptime", "afsluttet", "ended"),
    "varighed": ("varighed", "ladetid", "duration", "chargingtime", "varighedmin", "varighedminutter", "durationmin", "durationminutes"),
    "nummerplade": ("nummerplade", "regnr", "regnummer", "registreringsnummer", "registreringsnr", "reg", "plade", "licenseplate",
                    "registration", "registrationnumber", "vehicle", "koeretoej", "koretoj", "bil"),
    "braendstof": ("braendstof", "brandstof", "braendstoftype", "drivmiddel", "produkt", "produktnavn", "vare", "varenavn", "fuel", "fueltype", "product"),
    "liter": ("liter", "litre", "liters", "litres", "maengde", "mangde", "volumen", "volume", "antal", "antalliter", "quantity"),
    "kwh": ("kwh", "energi", "energy", "energikwh", "energykwh", "forbrugkwh", "ladetkwh", "maengdekwh", "antalkwh", "leveretenergi"),
    "km": ("km", "kilometer", "distance", "distancekm", "afstand", "afstandkm", "koertekm", "antalkm", "kmkoert", "kmialt"),
    "stand": ("kmstand", "kilometerstand", "kmtaeller", "kilometertaeller", "kilometertal", "odometer", "odometerkm", "mileage", "tachometer"),
    "beloeb": ("beloeb", "belob", "beloebdkk", "belobdkk", "pris", "amount", "amountdkk", "total", "totalbeloeb"),
    "sted": ("sted", "station", "tankstation", "ladestation", "lokation", "location", "adresse", "address", "site"),
    "land": ("land", "landekode", "country", "countrycode"),
    "omraade": ("omraade", "prisomraade", "pricearea"),
}  # fmt: skip
REN_DATO = ("dato", "date", "startdato", "startdate", "transaktionsdato", "koebsdato", "kobsdato")
PAAKRAEVET = {TANKNING: ("dato", "nummerplade", "braendstof", "liter"), LADNING: ("dato", "nummerplade", "kwh"), KOERSEL: ("dato", "nummerplade", "km")}
BRUGES = {
    TANKNING: ("dato", "tid", "nummerplade", "braendstof", "liter", "stand", "beloeb", "sted"),
    LADNING: ("dato", "tid", "slut", "varighed", "nummerplade", "kwh", "stand", "beloeb", "sted", "land", "omraade"),
    KOERSEL: ("dato", "tid", "nummerplade", "km", "stand"),
}


class FlaadeFejl(ValueError):
    """Noget, brugeren kan gøre noget ved. `d` sendes til siden."""

    def __init__(self, fejl: str, **mere: Any) -> None:
        super().__init__(fejl)
        self.d = {"fejl": fejl, **mere}


class RaekkeFejl(ValueError):
    """Én række kan ikke bruges."""


# --- Felterne i filen ---


def _enkel(s: str) -> str:
    s = s.lower().replace("æ", "ae").replace("ø", "oe").replace("å", "aa")
    return re.sub(r"[^a-z0-9]", "", s)


def laes_tal(raa: str) -> Optional[float]:
    """Dansk eller engelsk: 48,20 · 48.20 · 1.234,56 · 1,234.56 · 612,50 kr."""
    s = re.sub(r"(kr\.?|dkk|kwh|liter|km|l)$", "", re.sub(r"\s", "", raa), flags=re.I)
    komma, punktum = s.rfind(","), s.rfind(".")
    if komma >= 0 and punktum >= 0:
        s = s.replace(".", "").replace(",", ".") if komma > punktum else s.replace(",", "")
    else:
        s = s.replace(",", ".")
    return float(s) if re.fullmatch(r"-?\d+(\.\d+)?", s, re.A) else None


def laes_stand(raa: str) -> Optional[float]:
    """Kilometertælleren. 123.456 er her tusinder, ikke decimaler. Ulæseligt giver None, for rækken kan bruges uden."""
    s = re.sub(r"\s|km$", "", raa, flags=re.I)
    v = float(re.sub(r"[.,]", "", s)) if re.fullmatch(r"\d{1,3}([.,]\d{3})+", s, re.A) else laes_tal(s)
    return v if v is not None and 0 < v < 3_000_000 else None


def gode_stande(alle: list[tuple[str, str, float]]) -> list[tuple[str, str, float]]:
    """Den længste række af stande (tid, måned, km), der passer sammen.

    Km-stande tastes ofte forkert på tanken. Tælleren går aldrig baglæns, og 2.000 km om dagen er loftet.
    """
    laengde, forrige = [1] * len(alle), [-1] * len(alle)
    dage = [laes_utc(t).timestamp() / 86400 for t, _, _ in alle]
    for i, (_, _, km) in enumerate(alle):
        for j in range(max(0, i - 60), i):
            if 0 <= km - alle[j][2] <= 2000 * max(1, dage[i] - dage[j]) and laengde[j] + 1 > laengde[i]:
                laengde[i], forrige[i] = laengde[j] + 1, j
    ud, i = [], max(range(len(alle)), key=laengde.__getitem__) if alle else -1
    while i >= 0:
        ud.append(alle[i])
        i = forrige[i]
    return ud[::-1]


_KL = r"(?:[T\s]+(?:kl\.?\s*)?(\d{1,2})[:.](\d{2})(?:[:.](\d{2})(?:\.\d+)?)?\s*(Z|[+-]\d{2}:?\d{2})?)?"
_AAR_FOERST = re.compile(r"(\d{4})-(\d{1,2})-(\d{1,2})" + _KL + r"\s*$", re.I | re.A)
_DAG_FOERST = re.compile(r"(\d{1,2})[-/.](\d{1,2})[-/.](\d{4})" + _KL + r"\s*$", re.I | re.A)


def laes_dato(raa: str, tid: str = "") -> Optional[datetime]:
    """Dansk tid, medmindre der står en tidszone. Uden klokkeslæt bruges kl. 12, så dagen aldrig skrider."""
    tekst = f"{raa.strip()} {tid.strip()}".strip()
    if m := _AAR_FOERST.match(tekst):
        aar, maaned, dag = m[1], m[2], m[3]
    elif m := _DAG_FOERST.match(tekst):
        dag, maaned, aar = m[1], m[2], m[3]
    else:
        return None
    try:
        t = datetime(int(aar), int(maaned), int(dag), int(m[4] or 12), int(m[5] or 0), int(m[6] or 0))
        if not (zone := m[7]):
            return t.replace(tzinfo=DANSK_TID).astimezone(UTC)
        if zone in "Zz":
            return t.replace(tzinfo=UTC)
        c = zone.replace(":", "")
        fra_utc = timedelta(hours=int(c[1:3]), minutes=int(c[3:5]))
        return t.replace(tzinfo=timezone(-fra_utc if c[0] == "-" else fra_utc)).astimezone(UTC)
    except (ValueError, OverflowError):
        return None


def laes_varighed(raa: str) -> Optional[timedelta]:
    """2:13 eller 02:13:05 er timer og minutter. Et tal alene er minutter."""
    if m := re.fullmatch(r"(\d{1,3}):(\d{2})(?::(\d{2}))?", raa.strip(), re.A):
        return timedelta(hours=int(m[1]), minutes=int(m[2]), seconds=int(m[3] or 0))
    v = laes_tal(re.sub(r"min\w*\.?$", "", raa.strip(), flags=re.I))
    return timedelta(minutes=v) if v is not None and 0 <= v < 100_000 else None


def laes_braendstof(raa: str) -> Optional[str]:
    """None for det, der ikke er fossil benzin eller diesel. Så hellere afvise end gætte på en faktor."""
    s = raa.lower()
    if re.search(r"adblue|ad blue|vask|wash|sprinkler|(^|\s)(motor)?olie\b|\bel\b|strøm|electric|kwh|hvo|biodiesel|b100|gas\b|cng|lpg|brint", s):
        return None
    if re.search(r"diesel|gasolie|gasoil", s):
        return "diesel"
    return "benzin" if re.search(r"benzin|blyfri|petrol|gasoline|oktan|\be5\b|\be10\b|\b9[258]\b", s) else None


def omraade_for(sted: str) -> Optional[str]:
    """Prisområdet ud fra et dansk postnummer i adressen. Sjælland, øerne og Bornholm er DK2."""
    fundet = re.findall(r"(?:^|[\s,;])(?:DK[- ]?)?([1-9]\d{3})[\s,]+[A-ZÆØÅa-zæøå]{2}", sted)
    return ("DK2" if int(fundet[-1]) < 5000 else "DK1") if fundet else None


# --- Filen ---


def _del_op(tekst: str) -> list[tuple[int, list[str]]]:
    foerste = next((l for l in tekst.splitlines() if l.strip()), "")
    tegn = max(";,\t", key=foerste.count)
    laeser = csv.reader(io.StringIO(tekst, newline=""), delimiter=tegn)
    ud, linje = [], 1
    try:
        for r in laeser:
            felter = [f.strip() for f in r]
            if any(felter):
                ud.append((linje, felter))
            linje = laeser.line_num + 1
    except csv.Error:
        raise FlaadeFejl("ikke_csv") from None
    return ud


def find_kolonner(overskrifter: list[str]) -> dict[str, int]:
    """Kolonnerne ud fra deres navne. Rækkefølgen er ligegyldig."""
    enkle = [_enkel(o) for o in overskrifter]
    ud: dict[str, int] = {}
    for i, navn in enumerate(enkle):
        felt = next((f for f, navne in KOLONNER.items() if navn in navne), None)
        if felt == "dato" and felt in ud:
            # "Dato" og "Starttid" hver for sig, i vilkårlig rækkefølge.
            if navn in REN_DATO:
                ud["tid"], ud["dato"] = ud["dato"], i
            elif enkle[ud["dato"]] in REN_DATO:
                ud.setdefault("tid", i)
        elif felt and felt not in ud:
            ud[felt] = i
    if "kwh" not in ud:
        for i, navn in enumerate(enkle):
            if "kwh" in navn and i not in ud.values() and not re.search(r"pris|price|cost|kr|dkk|pr|per", navn):
                ud["kwh"] = i
                break
    return ud


def laes_fil(d: Any, nu: datetime) -> dict[str, Any]:
    """Filens rækker og fejl. Gemmer ikke noget.

    d: {"tekst", "slags"?, "kolonner"? {felt: nr}, "plade"? (hele filen er én bil), "omraade" (når adressen ikke siger det)}
    """
    if not isinstance(d, dict) or not isinstance(d.get("tekst"), str):
        raise FlaadeFejl("ikke_csv")
    alle = _del_op(d["tekst"].lstrip("\ufeff"))
    if len(alle) < 2:
        raise FlaadeFejl("tom")
    if len(alle) - 1 > MAKS_RAEKKER:
        raise FlaadeFejl("for_mange", antal=len(alle) - 1, maks=MAKS_RAEKKER)
    overskrifter = alle[0][1]
    kol = find_kolonner(overskrifter)
    slags = d.get("slags") or (TANKNING if "braendstof" in kol else LADNING if "kwh" in kol else KOERSEL if "km" in kol or "stand" in kol else TANKNING)
    if slags not in PAAKRAEVET:
        raise FlaadeFejl("slags")
    if isinstance(valgt := d.get("kolonner"), dict):
        kol = {f: i for f, i in valgt.items() if f in KOLONNER and type(i) is int and 0 <= i < len(overskrifter)}
    kol = {f: i for f, i in kol.items() if f in BRUGES[slags]}
    fast = None
    if d.get("plade"):
        try:
            fast = _plade(str(d["plade"]))
        except RaekkeFejl:
            raise FlaadeFejl("plade") from None
    omraade = d.get("omraade") if d.get("omraade") in ("DK1", "DK2") else "DK1"
    ud: dict[str, Any] = {
        "slags": slags, "overskrifter": overskrifter, "kolonner": kol, "felter": BRUGES[slags], "eksempel": alle[1][1],
        "mangler": [f for f in PAAKRAEVET[slags] if f not in kol and not (f == "nummerplade" and fast) and not (f == "km" and "stand" in kol)],
        "raekker": [], "fejl": [],
    }  # fmt: skip
    if ud["mangler"]:
        return ud
    set_foer: dict[str, int] = defaultdict(int)
    for linje, felter in alle[1:]:
        def felt(navn: str, felter: list[str] = felter) -> str:
            i = kol.get(navn)
            return felter[i] if i is not None and i < len(felter) else ""

        try:
            r = LAESERE[slags](felt, fast or _plade(felt("nummerplade")), nu, omraade)
        except RaekkeFejl as fejl:
            ud["fejl"].append({"linje": linje, "fejl": fejl.args[0], "vaerdi": str(fejl.args[1])[:60]})
            continue
        # Samme række i to filer tælles én gang, men to ens rækker i samme fil er to tankninger.
        indhold = "|".join((r["plade"], r["start"], r["slut"], r["type"], f"{r['maengde']:.3f}"))
        set_foer[indhold] += 1
        r["id"] = hashlib.sha256(f"{indhold}|{set_foer[indhold]}".encode()).hexdigest()[:40]
        ud["raekker"].append(r)
    return ud


def _plade(raa: str) -> str:
    p = re.sub(r"[^A-Z0-9ÆØÅ]", "", raa.upper())
    if not 2 <= len(p) <= 10:
        raise RaekkeFejl("nummerplade", raa)
    return p


def _start(felt: Callable[[str], str], nu: datetime) -> datetime:
    # Står hele tidspunktet i feltet for klokkeslæt, er det nok i sig selv.
    start = laes_dato(felt("tid")) or laes_dato(felt("dato"), felt("tid"))
    if not start or start.year < 2000:
        raise RaekkeFejl("dato", f"{felt('dato')} {felt('tid')}".strip())
    if start > nu + timedelta(days=1):
        raise RaekkeFejl("fremtid", felt("dato"))
    return start


def _maengde(felt: Callable[[str], str], navn: str, maks: float) -> float:
    v = laes_tal(felt(navn))
    if v is None or v <= 0:
        raise RaekkeFejl(navn, felt(navn))
    if v > maks:
        raise RaekkeFejl("for_meget", felt(navn))
    return round(v, 3)


def _faelles(felt: Callable[[str], str], plade: str, start: datetime) -> dict[str, Any]:
    beloeb = laes_tal(felt("beloeb"))
    return {
        "plade": plade, "start": iso(start), "slut": "", "beloeb": beloeb if beloeb is not None and beloeb >= 0 else None,
        "stand": laes_stand(felt("stand")), "sted": felt("sted")[:200], "maaned": start.astimezone(DANSK_TID).strftime("%Y-%m"), "omraade": None,
    }  # fmt: skip


def _tankning(felt: Callable[[str], str], plade: str, nu: datetime, _omraade: str) -> dict[str, Any]:
    start = _start(felt, nu)
    if not (slags := laes_braendstof(felt("braendstof"))):
        raise RaekkeFejl("braendstof", felt("braendstof"))
    liter = _maengde(felt, "liter", 2000)
    return {**_faelles(felt, plade, start), "type": slags, "maengde": liter, "co2": round(liter * FAKTOR[slags], 3)}


def _ladning(felt: Callable[[str], str], plade: str, nu: datetime, omraade: str) -> dict[str, Any]:
    start = _start(felt, nu)
    kwh = _maengde(felt, "kwh", 2000)
    slut = start
    if raa := felt("slut"):
        if re.fullmatch(r"\d{1,2}[:.]\d{2}([:.]\d{2})?", raa, re.A):
            # Kun et klokkeslæt: samme dag som starten, eller dagen efter.
            dag = start.astimezone(DANSK_TID).date()
            slut = laes_dato(dag.isoformat(), raa)
            if slut and slut < start:
                slut = laes_dato((dag + timedelta(days=1)).isoformat(), raa)
        else:
            slut = laes_dato(raa)
        if not slut:
            raise RaekkeFejl("slut", raa)
    elif raa := felt("varighed"):
        if (varighed := laes_varighed(raa)) is None:
            raise RaekkeFejl("varighed", raa)
        slut = start + varighed
    if not timedelta(0) <= slut - start <= timedelta(days=7):
        raise RaekkeFejl("slut", felt("slut") or felt("varighed"))
    land = felt("land").strip().upper()
    if land and land not in ("DK", "DNK", "DANMARK", "DENMARK"):
        eget = None  # Energinets tal gælder kun Danmark
    else:
        i_filen = felt("omraade").upper().replace(" ", "")
        eget = i_filen if i_filen in ("DK1", "DK2") else omraade_for(felt("sted")) or omraade
    return {**_faelles(felt, plade, start), "slut": iso(slut), "type": "el", "maengde": kwh, "omraade": eget, "co2": None}


def _koersel(felt: Callable[[str], str], plade: str, nu: datetime, _omraade: str) -> dict[str, Any]:
    f = _faelles(felt, plade, _start(felt, nu))
    if felt("km") or not f["stand"]:
        return {**f, "type": "km", "maengde": _maengde(felt, "km", 5000), "co2": 0}
    return {**f, "type": "stand", "maengde": f["stand"], "co2": 0}


LAESERE = {TANKNING: _tankning, LADNING: _ladning, KOERSEL: _koersel}


def fordel_timer(start: datetime, slut: datetime, kwh: float) -> dict[int, float]:
    """kWh pr. hele time (timer siden 1970), jævnt over ladningen. Uden sluttid ligger alt i starttimen."""
    a, b = start.timestamp() / 3600, slut.timestamp() / 3600
    if b <= a:
        return {int(a): kwh}
    ud = {}
    for t in range(int(a), int(b) + 1):
        if (overlap := min(b, t + 1) - max(a, t)) > 0:
            ud[t] = kwh * overlap / (b - a)
    return ud


# --- Lageret ---

SKEMA = """
CREATE TABLE IF NOT EXISTS filer(nr INTEGER PRIMARY KEY, navn TEXT NOT NULL, slags TEXT NOT NULL, tid TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS raekker(
  id TEXT PRIMARY KEY, plade TEXT NOT NULL, type TEXT NOT NULL, start TEXT NOT NULL, slut TEXT NOT NULL, maaned TEXT NOT NULL,
  maengde REAL NOT NULL, beloeb REAL, sted TEXT NOT NULL, omraade TEXT, co2 REAL,
  tilstand TEXT NOT NULL, stand REAL);
CREATE INDEX IF NOT EXISTS raekker_maaned ON raekker(maaned);
-- Hvilke filer en række findes i. Den slettes først, når den sidste af dem fjernes.
CREATE TABLE IF NOT EXISTS findes_i(raekke TEXT NOT NULL, fil INTEGER NOT NULL, PRIMARY KEY(raekke, fil)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS elnet(omraade TEXT NOT NULL, time INTEGER NOT NULL, co2 REAL, andre REAL, groen REAL, hentet INTEGER NOT NULL, PRIMARY KEY(omraade, time)) WITHOUT ROWID;
"""
SKEMA += """
CREATE TABLE IF NOT EXISTS biler(plade TEXT PRIMARY KEY, ejer TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS km_aar(plade TEXT NOT NULL, aar INTEGER NOT NULL, km REAL NOT NULL, PRIMARY KEY(plade, aar));
"""
SKEMA += """
CREATE TABLE IF NOT EXISTS ha(nr INTEGER PRIMARY KEY, adresse TEXT NOT NULL, noegle TEXT NOT NULL, hentet TEXT, fejl TEXT);
CREATE TABLE IF NOT EXISTS ha_biler(id TEXT PRIMARY KEY, navn TEXT NOT NULL, plade TEXT);
CREATE INDEX IF NOT EXISTS raekker_plade ON raekker(plade, type);
"""
UDGAVE = 3
HA_HVERT = 1800
# tilstand: "ok", "venter" (CO2 mangler endnu), "foreloebig" (metan og lattergas er reserveværdien)
# eller "ukendt" (uden for Danmark, eller Energinet har ikke tal for timen).


class Flaade:
    """Flådens rækker i én fil. Hver metode åbner selv filen, så den kan bruges fra alle tråde."""

    def __init__(self, fil: Path, http: Any, lager: Any, net: threading.Lock, ur: Callable[[], datetime], ha: Callable[[str, str], Any]) -> None:
        self._fil, self._http, self._lager, self._net, self._ur = fil, http, lager, net, ur
        self._laas = threading.Lock()
        self._ha = ha
        self._ha_naeste: Optional[datetime] = None
        self.vaek = threading.Event()
        self._henter = False
        self._halvt: tuple[Any, dict[str, list[dict]]] = (None, {})

    def _aabn(self) -> sqlite3.Connection:
        if not self._fil.exists():
            self._fil.parent.mkdir(parents=True, exist_ok=True)
            # Nummerplader og ladetider er kun for ejeren af computeren.
            os.close(os.open(self._fil, os.O_CREAT | os.O_WRONLY, 0o600))
        db = sqlite3.connect(self._fil)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA secure_delete=ON")  # en fjernet fil skal også være væk fra disken
        if (udgave := db.execute("PRAGMA user_version").fetchone()[0]) < UDGAVE:
            if udgave < 2:  # hverken km-stand eller grøn strøm. Elnettets tal hentes bare igen.
                db.execute("DROP TABLE IF EXISTS elnet")
            db.executescript(SKEMA)
            if "stand" not in [r["name"] for r in db.execute("PRAGMA table_info(raekker)")]:
                db.execute("ALTER TABLE raekker ADD COLUMN stand REAL")
            db.execute(f"PRAGMA user_version={UDGAVE}")
        return db

    def _koer(self, arbejde: Callable[[sqlite3.Connection], Any], skriver: bool = True) -> Any:
        with self._laas:
            if not skriver and not self._fil.exists():
                return None
            db = self._aabn()
            try:
                with db:
                    return arbejde(db)
            finally:
                db.close()

    # --- Filerne ---

    def proev(self, d: Any) -> dict[str, Any]:
        """Hvad filen indeholder, før noget gemmes."""
        f = laes_fil(d, self._ur())
        raekker = f.pop("raekker")
        ids = [r["id"] for r in raekker]
        kendte = self._koer(lambda db: sum(1 for i in ids if db.execute("SELECT 1 FROM raekker WHERE id=?", (i,)).fetchone()), skriver=False) or 0
        summer: dict[str, float] = defaultdict(float)
        for r in raekker:
            if r["type"] != "stand":
                summer[r["type"]] += r["maengde"]
        return {
            **f, "fejl": f["fejl"][:50], "antalFejl": len(f["fejl"]), "antal": len(raekker), "kendte": kendte,
            "biler": len({r["plade"] for r in raekker}), "summer": {k: round(v, 1) for k, v in summer.items()},
            "fra": min((r["start"] for r in raekker), default=None), "til": max((r["start"] for r in raekker), default=None),
            "udenSlut": sum(r["type"] == "el" and r["slut"] == r["start"] for r in raekker),
            "udland": sum(r["type"] == "el" and not r["omraade"] for r in raekker),
        }  # fmt: skip

    def importer(self, d: Any) -> dict[str, Any]:
        """Gem filens gyldige rækker."""
        f = laes_fil(d, self._ur())
        if not f["raekker"]:
            raise FlaadeFejl("ingen_raekker")
        navn = str(d.get("navn") or "CSV")[:120]

        def gem(db: sqlite3.Connection) -> int:
            nr = db.execute("INSERT INTO filer(navn, slags, tid) VALUES(?,?,?)", (navn, f["slags"], iso(self._ur()))).lastrowid
            nye = 0
            for r in f["raekker"]:
                tilstand = "ok" if r["co2"] is not None else "venter" if r["omraade"] else "ukendt"
                nye += db.execute(
                    "INSERT OR IGNORE INTO raekker(id, plade, type, start, slut, maaned, maengde, beloeb, sted, omraade, co2, tilstand, stand) "
                    "VALUES(:id, :plade, :type, :start, :slut, :maaned, :maengde, :beloeb, :sted, :omraade, :co2, :tilstand, :stand)",
                    {**r, "tilstand": tilstand},
                ).rowcount
                if r["stand"]:
                    db.execute("UPDATE raekker SET stand=? WHERE id=? AND stand IS NULL", (r["stand"], r["id"]))
                db.execute("INSERT OR IGNORE INTO findes_i VALUES(?,?)", (r["id"], nr))
            self._uden_dobbelte(db)
            return nye

        nye = self._koer(gem)
        self.vaek.set()
        return {"nye": nye, "kendte": len(f["raekker"]) - nye}

    def fjern(self, d: Any) -> dict[str, Any]:
        """Fjern en fil og de rækker, der kun findes i den. {"alt": true} sletter hele flåden."""
        if isinstance(d, dict) and d.get("alt") is True:
            with self._laas:
                self._fil.unlink(missing_ok=True)
            return {"ok": True}
        nr = d.get("fil") if isinstance(d, dict) else None
        if type(nr) is not int:
            raise FlaadeFejl("fil")

        def slet(db: sqlite3.Connection) -> None:
            db.execute("DELETE FROM findes_i WHERE fil=?", (nr,))
            db.execute("DELETE FROM filer WHERE nr=?", (nr,))
            if db.execute("DELETE FROM ha WHERE nr=?", (nr,)).rowcount:
                db.execute("DELETE FROM ha_biler")
            db.execute("DELETE FROM raekker WHERE id NOT IN (SELECT raekke FROM findes_i)")
            for tabel in ("biler", "km_aar"):
                db.execute(f"DELETE FROM {tabel} WHERE plade NOT IN (SELECT plade FROM raekker)")

        self._koer(slet)
        # Ladninger, der stod i filen og også er i Home Assistant, skal med igen.
        self._ha_naeste = None
        self.vaek.set()
        return {"ok": True}

    def ret_bil(self, d: Any) -> dict[str, Any]:
        """{"plade", "ejer": "firma"|"privat"} eller {"plade", "aar", "km": tal eller null}."""
        plade = d.get("plade") if isinstance(d, dict) else None
        if not isinstance(plade, str):
            raise FlaadeFejl("plade")
        if "ejer" in d:
            if d["ejer"] not in ("firma", "privat"):
                raise FlaadeFejl("ejer")
            sql, v = "INSERT OR REPLACE INTO biler(plade, ejer) VALUES(?,?)", (plade, d["ejer"])
        else:
            aar, km = d.get("aar"), d.get("km")
            if not (type(aar) is int and 2000 <= aar <= 2100) or not (km is None or (type(km) in (int, float) and 0 < km <= 1_000_000)):
                raise FlaadeFejl("km")
            sql, v = ("DELETE FROM km_aar WHERE plade=? AND aar=?", (plade, aar)) if km is None else ("INSERT OR REPLACE INTO km_aar VALUES(?,?,?)", (plade, aar, km))

        def gem(db: sqlite3.Connection) -> None:
            if not db.execute("SELECT 1 FROM raekker WHERE plade=?", (plade,)).fetchone():
                raise FlaadeFejl("plade")
            db.execute(sql, v)

        self._koer(gem)
        return {"ok": True}

    # --- Home Assistant ---

    def forbind_ha(self, d: Any) -> dict[str, Any]:
        """{"adresse", "noegle"}. Gemmes kun, når den svarer."""
        adresse, noegle = (d.get(k) if isinstance(d, dict) else None for k in ("adresse", "noegle"))
        if not isinstance(adresse, str) or not 0 < len(adresse.strip()) <= 300:
            raise FlaadeFejl("ha_adresse")
        if not isinstance(noegle, str) or not re.fullmatch(r"[\x21-\x7e]{10,2000}", noegle.strip()):
            raise FlaadeFejl("ha_noegle")
        adresse, noegle = adresse.strip(), noegle.strip()
        svar = self._ha(adresse, noegle)

        def gem(db: sqlite3.Connection) -> None:
            if gammel := db.execute("SELECT nr FROM ha").fetchone():
                db.execute("UPDATE ha SET adresse=?, noegle=?", (adresse, noegle))
                nr = gammel["nr"]
            else:
                nr = db.execute("INSERT INTO filer(navn, slags, tid) VALUES('Home Assistant', 'ha', ?)", (iso(self._ur()),)).lastrowid
                db.execute("INSERT INTO ha(nr, adresse, noegle) VALUES(?,?,?)", (nr, adresse, noegle))
            self._ha_gem(db, svar)

        self._koer(gem)
        self.vaek.set()
        return {"ok": True}

    def ha_biler(self, d: Any) -> dict[str, Any]:
        """{"id", "plade"}: hvilken nummerplade en bil i Home Assistant har. En tom plade tager bilen ud af flåden."""
        bil, raa = (d.get(k) if isinstance(d, dict) else None for k in ("id", "plade"))
        if not isinstance(bil, str) or not isinstance(raa, str):
            raise FlaadeFejl("plade")
        try:
            plade = _plade(raa) if raa.strip() else None
        except RaekkeFejl:
            raise FlaadeFejl("plade") from None

        def gem(db: sqlite3.Connection) -> None:
            if not db.execute("UPDATE ha_biler SET plade=? WHERE id=?", (plade, bil)).rowcount:
                raise FlaadeFejl("plade")
            foran = f"ha:{bil}:"
            if plade:
                db.execute("UPDATE raekker SET plade=? WHERE substr(id, 1, ?)=?", (plade, len(foran), foran))
            else:
                db.execute("DELETE FROM raekker WHERE substr(id, 1, ?)=?", (len(foran), foran))
            self._uden_dobbelte(db)

        self._koer(gem)
        self._ha_naeste = None
        self.vaek.set()
        return {"ok": True}

    def _ha_gem(self, db: sqlite3.Connection, svar: Any) -> None:
        """Læg svarets ladninger ind. Dem, der er der i forvejen, røres ikke."""
        nr = db.execute("SELECT nr FROM ha").fetchone()["nr"]
        try:
            for b in svar["biler"]:
                sid, navn = str(b["id"])[:80], str(b["navn"])[:80]
                # Hedder bilen sin nummerplade, er der ikke noget at spørge om.
                enkel = re.sub(r"[^A-Z0-9]", "", navn.upper())
                db.execute(
                    "INSERT INTO ha_biler VALUES(?,?,?) ON CONFLICT(id) DO UPDATE SET navn=excluded.navn",
                    (sid, navn, enkel if re.fullmatch(r"[A-Z]{2}\d{5}", enkel) else None),
                )
                plade = db.execute("SELECT plade FROM ha_biler WHERE id=?", (sid,)).fetchone()["plade"]
                omraade = b["omraade"] if b["omraade"] in ("DK1", "DK2") else None
                for l in b["ladninger"] if plade else []:
                    start, slut, kwh = laes_utc(l["start"]), laes_utc(l["slut"]), float(l["kwh"])
                    if not 0 < kwh <= 2000 or not timedelta(0) <= slut - start <= timedelta(days=7):
                        continue
                    rid = f"ha:{sid}:{iso(start)}"
                    db.execute(
                        "INSERT OR IGNORE INTO raekker(id, plade, type, start, slut, maaned, maengde, sted, omraade, tilstand) VALUES(?,?,'el',?,?,?,?,?,?,?)",
                        (rid, plade, iso(start), iso(slut), start.astimezone(DANSK_TID).strftime("%Y-%m"), round(kwh, 3),
                         {"hjemme": "Hjemme", "ude": "Ude"}.get(l["sted"], ""), omraade, "venter" if omraade else "ukendt"),
                    )  # fmt: skip
                    db.execute("INSERT OR IGNORE INTO findes_i VALUES(?,?)", (rid, nr))
        except (KeyError, TypeError, ValueError, AttributeError, OverflowError):
            raise FlaadeFejl("ha_svar") from None
        db.execute("UPDATE ha SET hentet=?, fejl=NULL", (iso(self._ur()),))
        self._uden_dobbelte(db)

    @staticmethod
    def _uden_dobbelte(db: sqlite3.Connection) -> None:
        """Står en ladning også i en fil, gælder filen. Tiderne må afvige et kvarter."""
        db.execute(
            "DELETE FROM raekker WHERE id LIKE 'ha:%' AND EXISTS (SELECT 1 FROM raekker f WHERE f.plade=raekker.plade AND f.type='el' AND f.id NOT LIKE 'ha:%' "
            "AND f.start <= strftime('%Y-%m-%dT%H:%M:%SZ', raekker.slut, '+15 minutes') AND f.slut >= strftime('%Y-%m-%dT%H:%M:%SZ', raekker.start, '-15 minutes'))"
        )
        db.execute("DELETE FROM findes_i WHERE raekke LIKE 'ha:%' AND raekke NOT IN (SELECT id FROM raekker)")

    def hent_ha(self) -> Optional[float]:
        """Hent nye ladninger, hvis det er tid. Giver sekunder til næste gang, eller None uden Home Assistant."""
        forbindelse = self._koer(lambda db: db.execute("SELECT adresse, noegle FROM ha").fetchone(), skriver=False)
        if not forbindelse:
            return None
        nu = self._ur()
        if not self._ha_naeste or nu >= self._ha_naeste:
            self._ha_naeste = nu + timedelta(seconds=HA_HVERT)
            try:
                svar = self._ha(*forbindelse)
                # Kan være afbrudt imens.
                self._koer(lambda db: self._ha_gem(db, svar) if db.execute("SELECT 1 FROM ha").fetchone() else None, skriver=False)
            except FlaadeFejl as fejl:
                kode = fejl.d["fejl"]
                self._koer(lambda db: db.execute("UPDATE ha SET fejl=?", (kode,)), skriver=False)
        return max((self._ha_naeste - nu).total_seconds(), 1)

    # --- Overblikket ---

    def overblik(self, periode: str = "") -> dict[str, Any]:
        """Tallene for et år (2026) eller en måned (2026-12). Uden periode bruges det nyeste år."""

        def byg(db: sqlite3.Connection) -> dict[str, Any]:
            maaneder = [r[0] for r in db.execute("SELECT DISTINCT maaned FROM raekker ORDER BY 1 DESC")]
            valgt = periode if any(m.startswith(periode) for m in maaneder) and re.fullmatch(r"\d{4}(-\d{2})?", periode, re.A) else maaneder[0][:4] if maaneder else ""
            ejere = {r["plade"]: r["ejer"] for r in db.execute("SELECT * FROM biler")}
            egne_km = {r["plade"]: r["km"] for r in db.execute("SELECT * FROM km_aar WHERE aar=?", (int(valgt),))} if len(valgt) == 4 else {}
            biler: dict[str, dict[str, Any]] = {}
            scope = {"1": 0.0, "2": 0.0, "3": 0.0}
            for r in db.execute(
                "SELECT plade, type, tilstand, COUNT(*) antal, SUM(maengde) maengde, SUM(co2) co2, SUM(beloeb) beloeb, COUNT(beloeb) medBeloeb "
                "FROM raekker WHERE substr(maaned, 1, ?)=? GROUP BY plade, type, tilstand",
                (len(valgt), valgt),
            ):
                b = biler.setdefault(r["plade"], {"plade": r["plade"], "ejer": ejere.get(r["plade"], "firma"), **dict.fromkeys(SUMMER, 0)})
                if r["type"] == "stand":
                    continue
                b["kwh" if r["type"] == "el" else r["type"]] += r["maengde"]
                if r["type"] == "km":
                    continue
                b["co2"] += r["co2"] or 0
                b["beloeb"] += r["beloeb"] or 0
                b["medBeloeb"] += r["medBeloeb"]
                b["antal"] += r["antal"]
                if r["tilstand"] != "ok":
                    b[r["tilstand"]] += r["antal"]
                # GHG-protokollen: firmabiler er scope 1 og 2, medarbejdernes egne biler scope 3, kategori 6.
                scope["3" if b["ejer"] == "privat" else "2" if r["type"] == "el" else "1"] += r["co2"] or 0
            sprunget = self._km(db, biler, valgt, egne_km)
            alle = sorted(biler.values(), key=lambda b: (-b["co2"], b["plade"]))
            ialt = {k: round(sum(b[k] or 0 for b in alle), 3) for k in SUMMER}
            for b in alle:
                b.update({k: round(b[k], 3) for k in SUMMER if b[k] is not None})
                b["egneKm"] = egne_km.get(b["plade"])
            filer = [dict(r) for r in db.execute("SELECT nr, navn, slags, tid, (SELECT COUNT(*) FROM findes_i WHERE fil=nr) antal FROM filer ORDER BY nr DESC")]
            return {
                "periode": valgt, "maaneder": maaneder, "biler": alle, "ialt": ialt, "filer": filer, "scope": {k: round(v, 3) for k, v in scope.items()},
                "ha": self._ha_vis(db), "sprunget": sprunget, "udvikling": self._udvikling(db, valgt, maaneder), "groen": self._groen(db, valgt),
            }  # fmt: skip

        tomt = {"periode": "", "maaneder": [], "biler": [], "ialt": {}, "filer": [], "ha": None}
        pause = self._lager.pause_til
        return {**(self._koer(byg, skriver=False) or tomt), "henter": self._henter, "pause": bool(pause and pause > self._ur()), "faktor": FAKTOR}

    def rapport(self, periode: str) -> dict[str, Any]:
        """Klimaregnskabet for et år eller en måned: energi, scope, måneder og biler."""
        o = self.overblik(periode)
        if not o["biler"]:
            raise FlaadeFejl("ingen_raekker")
        valgt, aar = o["periode"], int(o["periode"][:4])
        privat = {b["plade"] for b in o["biler"] if b["ejer"] == "privat"}

        def byg(db: sqlite3.Connection) -> dict[str, Any]:
            liter = {"firma": {"diesel": 0.0, "benzin": 0.0}, "privat": {"diesel": 0.0, "benzin": 0.0}}
            el = {"firma": 0.0, "privat": 0.0, "groen": 0.0, "kendt": 0.0, "dansk": 0.0}
            maaneder: dict[str, dict[str, Any]] = {}
            antal: dict[str, int] = defaultdict(int)
            ve = {(r["omraade"], r["time"]): r["groen"] for r in db.execute("SELECT omraade, time, groen FROM elnet WHERE groen IS NOT NULL")}
            for r in db.execute("SELECT * FROM raekker WHERE type IN ('el','diesel','benzin') AND substr(maaned, 1, ?)=?", (len(valgt), valgt)):
                ejer = "privat" if r["plade"] in privat else "firma"
                m = maaneder.setdefault(r["maaned"], {"maaned": r["maaned"], "kwh": 0.0, "liter": 0.0, "1": 0.0, "2": 0.0, "3": 0.0, "mangler": 0})
                m["3" if ejer == "privat" else "2" if r["type"] == "el" else "1"] += r["co2"] or 0
                m["mangler"] += r["co2"] is None
                m["kwh" if r["type"] == "el" else "liter"] += r["maengde"]
                antal["ladninger" if r["type"] == "el" else "tankninger"] += 1
                if r["type"] != "el":
                    liter[ejer][r["type"]] += r["maengde"]
                    continue
                antal["udenSlut"] += r["slut"] == r["start"]
                el[ejer] += r["maengde"]
                if ejer == "privat" or not r["omraade"]:
                    continue
                el["dansk"] += r["maengde"]
                for t, kwh in fordel_timer(laes_utc(r["start"]), laes_utc(r["slut"]), r["maengde"]).items():
                    if (andel := ve.get((r["omraade"], t))) is not None:
                        el["groen"] += kwh * andel
                        el["kendt"] += kwh
            energi = {t: liter["firma"][t] * BRAENDVAERDI[t] for t in BRAENDVAERDI}
            faktor_aar = max((a for a in MARKEDET if a <= aar), default=min(MARKEDET))
            return {
                "energi": {
                    "iAlt": el["firma"] + sum(energi.values()), "elGroen": el["groen"], "elAnden": el["kendt"] - el["groen"],
                    "elUkendt": max(el["firma"] - el["kendt"], 0), **energi,
                },
                "liter": liter, "el": {"firma": el["firma"], "privat": el["privat"], "dansk": el["dansk"]},
                "marked": {"co2": el["dansk"] * MARKEDET[faktor_aar] / 1000, "faktor": MARKEDET[faktor_aar], "aar": faktor_aar},
                "antal": dict(antal), "maaneder": [maaneder[m] for m in sorted(maaneder)],
            }  # fmt: skip

        i_dag = self._ur().astimezone(DANSK_TID)
        return {
            **self._koer(byg, skriver=False), **{k: o[k] for k in ("periode", "biler", "ialt", "scope", "groen", "faktor", "sprunget")},
            "braendvaerdi": BRAENDVAERDI, "lavet": iso(self._ur()), "slut": i_dag.strftime("%Y-%m")[: len(valgt)] > valgt,
        }  # fmt: skip

    def raekker(self, periode: str) -> dict[str, Any]:
        """Alle rækker bag tallene, så andre kan regne efter."""
        if not re.fullmatch(r"\d{4}(-\d{2})?", periode, re.A):
            raise FlaadeFejl("periode")
        sql = (
            "SELECT r.plade, COALESCE(b.ejer, 'firma') ejer, type, start, slut, maengde, beloeb, sted, omraade, co2, tilstand, stand "
            "FROM raekker r LEFT JOIN biler b ON b.plade=r.plade WHERE substr(maaned, 1, ?)=? ORDER BY start, r.plade"
        )
        return {"raekker": self._koer(lambda db: [dict(r) for r in db.execute(sql, (len(periode), periode))], skriver=False) or []}

    @staticmethod
    def _km(db: sqlite3.Connection, biler: dict[str, dict[str, Any]], periode: str, egne: dict[str, float]) -> int:
        """Sætter km på bilerne: det skrevne tal, ellers turene, ellers km-standene. Giver antal km-stande, der ikke passer."""
        stande: dict[str, list[tuple[str, str, float]]] = defaultdict(list)
        for r in db.execute("SELECT plade, start, maaned, stand FROM raekker WHERE stand IS NOT NULL ORDER BY plade, start, stand"):
            if r["plade"] in biler:
                stande[r["plade"]].append((r["start"], r["maaned"], r["stand"]))
        sprunget = 0
        for plade, b in biler.items():
            gode = gode_stande(stande[plade])
            sprunget += len(stande[plade]) - len(gode)
            if plade in egne:
                b["km"] = egne[plade]
            elif not b["km"]:
                foer = [s for _, m, s in gode if m[: len(periode)] < periode]
                i = [s for _, m, s in gode if m.startswith(periode)]
                fra = foer[-1:] or i[:1]
                b["km"] = (i[-1] - fra[0]) or None if i else None
        return sprunget

    @staticmethod
    def _ha_vis(db: sqlite3.Connection) -> Optional[dict[str, Any]]:
        """Forbindelsen, som siden må se den: uden adgangsnøglen."""
        f = db.execute("SELECT nr, adresse, hentet, fejl FROM ha").fetchone()
        return {**dict(f), "biler": [dict(r) for r in db.execute("SELECT id, navn, plade FROM ha_biler ORDER BY navn")]} if f else None

    @staticmethod
    def _udvikling(db: sqlite3.Connection, periode: str, maaneder: list[str]) -> list[dict[str, Any]]:
        """Året måned for måned, eller de 12 måneder til og med den valgte."""
        if not maaneder:
            return []
        aar, m = int(periode[:4]), int(periode[5:] or 12)
        ud = {}
        for i in range(aar * 12 + m - 12, aar * 12 + m):
            n = f"{i // 12:04}-{i % 12 + 1:02}"
            ud[n] = {"maaned": n, "kwh": 0.0, "diesel": 0.0, "benzin": 0.0, "co2": {"el": 0.0, "diesel": 0.0, "benzin": 0.0}, "mangler": 0}
        for r in db.execute(
            "SELECT maaned, type, SUM(maengde) maengde, SUM(co2) co2, SUM(co2 IS NULL) mangler FROM raekker "
            "WHERE maaned BETWEEN ? AND ? AND type IN ('el','diesel','benzin') GROUP BY maaned, type",
            (min(ud), max(ud)),
        ):
            x = ud[r["maaned"]]
            x["kwh" if r["type"] == "el" else r["type"]] = round(r["maengde"], 1)
            x["co2"][r["type"]] = round(r["co2"] or 0, 2)
            x["mangler"] += r["mangler"]
        return list(ud.values())

    @staticmethod
    def _groen(db: sqlite3.Connection, periode: str) -> Optional[dict[str, Any]]:
        """Hvor meget af ladningen vedvarende energi dækkede i samme time og landsdel."""
        ve: dict[tuple[str, int], float] = {}
        doegnet: dict[tuple[str, str], list[float]] = defaultdict(list)
        dansk: dict[int, datetime] = {}

        def tid(t: int) -> datetime:
            if t not in dansk:
                dansk[t] = datetime.fromtimestamp(t * 3600, DANSK_TID)
            return dansk[t]

        graenser = db.execute("SELECT MIN(start), MAX(slut) FROM raekker WHERE type='el' AND substr(maaned, 1, ?)=?", (len(periode), periode)).fetchone()
        if not graenser[0]:
            return None
        fra, til = (int(laes_utc(g).timestamp()) // 3600 for g in graenser)
        for r in db.execute("SELECT omraade, time, groen FROM elnet WHERE groen IS NOT NULL AND time BETWEEN ? AND ?", (fra - 25, til + 25)):
            ve[r["omraade"], r["time"]] = r["groen"]
            doegnet[r["omraade"], tid(r["time"]).date().isoformat()].append(r["groen"])
        klokken = [[0.0, 0.0] for _ in range(24)]
        doegn: dict[tuple[str, str], float] = defaultdict(float)
        uden = 0.0
        for r in db.execute("SELECT start, slut, maengde, omraade FROM raekker WHERE type='el' AND substr(maaned, 1, ?)=?", (len(periode), periode)):
            for t, kwh in fordel_timer(laes_utc(r["start"]), laes_utc(r["slut"]), r["maengde"]).items():
                if (andel := ve.get((r["omraade"], t))) is None:
                    uden += kwh
                    continue
                k = klokken[tid(t).hour]
                k[0] += kwh
                k[1] += kwh * andel
                doegn[r["omraade"], tid(t).date().isoformat()] += kwh
        kwh = sum(k[0] for k in klokken)
        if not kwh:
            return {"kwh": 0, "uden": round(uden, 1)}
        nettet = [a for d in doegn for a in doegnet[d]]
        bedste = sum(v * sum(top) / len(top) for d, v in doegn.items() for top in [sorted(doegnet[d])[-4:]])
        return {
            "kwh": round(kwh, 1), "uden": round(uden, 1), "andel": round(sum(k[1] for k in klokken) / kwh, 4),
            "nettet": round(sum(nettet) / len(nettet), 4), "bedste": round(bedste / kwh, 4),
            "timer": [{"kwh": round(a, 1), "groen": round(b, 1)} for a, b in klokken],
        }  # fmt: skip

    # --- Elnettets tal time for time ---

    def _mangler(self, db: sqlite3.Connection) -> list[tuple[int, int, set[str]]]:
        """Stykker af højst et halvt år, der skal hentes: (første time, sidste time, områder)."""
        nu = int(self._ur().timestamp())
        denne = nu // 3600
        har = {(r["omraade"], r["time"]): r for r in db.execute("SELECT * FROM elnet")}

        def skal(omraade: str, t: int) -> bool:
            if t >= denne:
                return False
            if not (h := har.get((omraade, t))):
                return True
            if not h["hentet"]:
                return True
            if h["hentet"] < 0:  # et af kaldene mislykkedes
                return nu + h["hentet"] > 3000
            if h["co2"] is None:  # kan stadig nå at komme for de seneste dage
                return denne - t < 72 and nu - h["hentet"] > 3000
            # Efter to måneder kommer der ikke flere tal for timen.
            return (h["andre"] is None or h["groen"] is None) and denne - t < 60 * 24 and nu - h["hentet"] > 86400

        timer = set()
        for r in db.execute("SELECT omraade, start, slut FROM raekker WHERE omraade IS NOT NULL"):
            timer |= {(t, r["omraade"]) for t in fordel_timer(laes_utc(r["start"]), laes_utc(r["slut"]), 1) if skal(r["omraade"], t)}
        ud: list[tuple[int, int, set[str]]] = []
        for t, omraade in sorted(timer):
            if ud and t - ud[-1][0] < BID_TIMER:
                ud[-1] = (ud[-1][0], t, ud[-1][2] | {omraade})
            else:
                ud.append((t, t, {omraade}))
        return ud

    async def _hent(self, foerste: int, sidste: int, omraader: set[str]) -> None:
        # Få, store kald: Energinet beder hurtigt om en pause ved mange. Et døgn til hver side,
        # så grøn strøm kan sammenlignes med hele døgnet.
        foerste, sidste = foerste - 24, min(sidste + 24, int(self._ur().timestamp()) // 3600 - 1)
        fra, til = (datetime.fromtimestamp(t * 3600, UTC) for t in (foerste, sidste + 1))
        filt = {"PriceArea": sorted(omraader)}
        co2: dict[tuple[str, int], list[float]] = defaultdict(list)
        # Beder Energinet om en pause mellem kaldene, skal de første ikke hentes igen.
        stykke = (foerste, sidste, sorted(omraader))
        if self._halvt[0] != stykke:
            self._halvt = (stykke, {})

        async def raekker(datasaet: str, columns: str, **mere: list[str]) -> list[dict]:
            gemt = self._halvt[1]
            if datasaet not in gemt:
                gemt[datasaet] = await hent_raekker(self._http, datasaet, fra, til, filter_={**filt, **mere}, columns=columns, limit="0")
            return gemt[datasaet]

        for r in await raekker("CO2Emis", "Minutes5UTC,PriceArea,CO2Emission"):
            if r.get("CO2Emission") is not None:
                co2[r["PriceArea"], int(laes_utc(r["Minutes5UTC"]).timestamp()) // 3600].append(float(r["CO2Emission"]))
        # Først CO2, så metan og lattergas, så grøn strøm. Det, der er hentet, gemmes, også når resten må vente.
        fejlede, pause = False, None
        andre: dict[tuple[str, int], tuple[int, float]] = {}
        groen: dict[tuple[str, int], dict[int, float]] = defaultdict(lambda: defaultdict(float))
        try:
            for r in await raekker("DeclarationGridEmission", "HourUTC,PriceArea,Version,CH4PerkWh,N2OPerkWh", FuelAllocationMethod=["125%"]):
                if r.get("CH4PerkWh") is None or r.get("N2OPerkWh") is None:
                    continue
                n, rang = (r["PriceArea"], int(laes_utc(r["HourUTC"]).timestamp()) // 3600), VERSION.get(r.get("Version"), 0)
                if n not in andre or rang > andre[n][0]:
                    andre[n] = (rang, round((r["CH4PerkWh"] * GWP_CH4 + r["N2OPerkWh"] * GWP_N2O) / 1000, 3))
        except EnerginetPause as fejl:
            pause = fejl
        except EnerginetFejl:
            fejlede = True
        try:
            for r in [] if pause else await raekker("DeclarationGridmix", "HourUTC,PriceArea,Version,SharePPM", ReportGrpCode=VEDVARENDE):
                groen[r["PriceArea"], int(laes_utc(r["HourUTC"]).timestamp()) // 3600][VERSION.get(r.get("Version"), 0)] += (r.get("SharePPM") or 0) / 1e6
        except EnerginetPause as fejl:
            pause = fejl
        except EnerginetFejl:
            fejlede = True
        if not pause:
            self._halvt = (None, {})
        # hentet: 0 er halvt hentet, og et negativt tal er et kald, der mislykkedes.
        nu = 0 if pause else int(self._ur().timestamp()) * (-1 if fejlede else 1)
        nye = [
            (o, t, sum(c) / len(c) if (c := co2.get((o, t))) else None, andre[o, t][1] if (o, t) in andre else None, min(groen[o, t][max(groen[o, t])], 1) if (o, t) in groen else None, nu)
            for o in sorted(omraader) for t in range(foerste, sidste + 1)
        ]  # fmt: skip
        self._koer(lambda db: db.executemany(
            "INSERT INTO elnet(omraade, time, co2, andre, groen, hentet) VALUES(?,?,?,?,?,?) ON CONFLICT DO UPDATE SET hentet=excluded.hentet, "
            "co2=COALESCE(excluded.co2, co2), andre=COALESCE(excluded.andre, andre), groen=COALESCE(excluded.groen, groen)",
            nye,
        ))  # fmt: skip
        if pause:
            raise pause

    def _regn(self, db: sqlite3.Connection) -> int:
        """CO2 for de ladninger, der har fået deres timer. Giver, hvor mange der stadig mangler noget."""
        denne = int(self._ur().timestamp()) // 3600
        elnet = {(r["omraade"], r["time"]): (r["co2"], r["andre"]) for r in db.execute("SELECT * FROM elnet")}

        def nettet(omraade: str, t: int) -> tuple[Optional[float], Optional[float]]:
            co2, andre = elnet.get((omraade, t), (None, None))
            if co2 is None and (omraade, t) in elnet and denne - t >= 72:
                # Et hul hos Energinet, fx ved skift til vintertid: gennemsnittet af de nærmeste timer.
                naer = [next((v for i in range(1, 7) if (v := elnet.get((omraade, t + r * i), (None,))[0]) is not None), None) for r in (-1, 1)]
                kendt = [v for v in naer if v is not None]
                co2 = sum(kendt) / len(kendt) if kendt else None
            return co2, andre

        rest, rettet = 0, []
        for r in db.execute("SELECT id, start, slut, maengde, omraade, tilstand FROM raekker WHERE tilstand IN ('venter','foreloebig')").fetchall():
            gram, tilstand = 0.0, "ok"
            for t, kwh in fordel_timer(laes_utc(r["start"]), laes_utc(r["slut"]), r["maengde"]).items():
                co2, andre = nettet(r["omraade"], t)
                if co2 is None:
                    tilstand = "ukendt" if (r["omraade"], t) in elnet and denne - t >= 72 else "venter"
                    break
                if andre is None:
                    tilstand = "foreloebig"
                gram += kwh * (co2 + (RESERVE if andre is None else andre))
            rest += tilstand in ("venter", "foreloebig")
            if tilstand != "venter":
                rettet.append((None if tilstand == "ukendt" else round(gram / 1000, 6), tilstand, r["id"]))
        db.executemany("UPDATE raekker SET co2=?, tilstand=? WHERE id=?", rettet)
        return rest or db.execute("SELECT COUNT(*) FROM elnet WHERE hentet <= 0 OR (groen IS NULL AND time > ?)", (denne - 60 * 24,)).fetchone()[0]

    async def hent_et(self) -> Optional[float]:
        """Hent ét stykke, og regn. Giver sekunder til næste forsøg, eller None, når intet mangler."""
        mangler = self._koer(self._mangler, skriver=False) or []
        nu = self._ur()
        if mangler and self._lager.pause_til and nu < self._lager.pause_til:
            return (self._lager.pause_til - nu).total_seconds()
        for stykke in mangler:
            try:
                await self._hent(*stykke)
            except EnerginetPause as fejl:
                self._koer(self._regn, skriver=False)
                self._lager.pause_til = nu + timedelta(seconds=fejl.sekunder) + PAUSE_LUFT
                return fejl.sekunder + PAUSE_LUFT.total_seconds()
            except (EnerginetFejl, KeyError, TypeError, ValueError) as fejl:
                print(f"Flådens CO2: {fejl}", flush=True)
                return 300.0
            break
        rest = self._koer(self._regn, skriver=False)
        return 0.0 if len(mangler) > 1 else 3600.0 if rest else None

    def koer(self, koer_async: Callable[[Any], Any]) -> None:
        """Baggrundstråden."""
        while True:
            self.vaek.clear()
            try:
                ha_vent = self.hent_ha()
            except Exception as fejl:  # noqa: BLE001 - tråden skal overleve
                print(f"Home Assistant: {fejl!r}", flush=True)
                ha_vent = float(HA_HVERT)
            self._henter = True
            try:
                with self._net:
                    vent = koer_async(self.hent_et())
            except Exception as fejl:  # noqa: BLE001 - tråden skal overleve
                print(f"Flådens CO2 fejlede: {fejl!r}", flush=True)
                vent = 300.0
            self._henter = vent is not None and vent < 3600
            if vent != 0:
                self.vaek.wait(min((v for v in (vent, ha_vent) if v is not None), default=None))
