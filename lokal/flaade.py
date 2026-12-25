"""Flåden: tankninger og ladninger fra CSV-filer, og hvad de giver af CO2 pr. bil.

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
TANKNING, LADNING = "tankning", "ladning"

# kg CO2e pr. liter. Energistyrelsens standardfaktorer for rapporteringsåret 2025
# (2,398 og 2,658 kg CO2), tillagt metan og lattergas efter IPCC 2006, tabel 3.2.2.
FAKTOR = {"diesel": 2.699, "benzin": 2.451}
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
    "beloeb": ("beloeb", "belob", "beloebdkk", "belobdkk", "pris", "amount", "amountdkk", "total", "totalbeloeb"),
    "sted": ("sted", "station", "tankstation", "ladestation", "lokation", "location", "adresse", "address", "site"),
    "land": ("land", "landekode", "country", "countrycode"),
    "omraade": ("omraade", "prisomraade", "pricearea"),
}  # fmt: skip
REN_DATO = ("dato", "date", "startdato", "startdate", "transaktionsdato", "koebsdato", "kobsdato")
PAAKRAEVET = {TANKNING: ("dato", "nummerplade", "braendstof", "liter"), LADNING: ("dato", "nummerplade", "kwh")}
BRUGES = {
    TANKNING: ("dato", "tid", "nummerplade", "braendstof", "liter", "beloeb", "sted"),
    LADNING: ("dato", "tid", "slut", "varighed", "nummerplade", "kwh", "beloeb", "sted", "land", "omraade"),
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
    s = re.sub(r"(kr\.?|dkk|kwh|liter|l)$", "", re.sub(r"\s", "", raa), flags=re.I)
    komma, punktum = s.rfind(","), s.rfind(".")
    if komma >= 0 and punktum >= 0:
        s = s.replace(".", "").replace(",", ".") if komma > punktum else s.replace(",", "")
    else:
        s = s.replace(",", ".")
    return float(s) if re.fullmatch(r"-?\d+(\.\d+)?", s, re.A) else None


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
    slags = d.get("slags") or (LADNING if "kwh" in kol and "braendstof" not in kol else TANKNING)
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
        "mangler": [f for f in PAAKRAEVET[slags] if f not in kol and not (f == "nummerplade" and fast)],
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
            r = (_tankning if slags == TANKNING else _ladning)(felt, fast or _plade(felt("nummerplade")), nu, omraade)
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
        "sted": felt("sted")[:200], "maaned": start.astimezone(DANSK_TID).strftime("%Y-%m"), "omraade": None,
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
  tilstand TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS raekker_maaned ON raekker(maaned);
-- Hvilke filer en række findes i. Den slettes først, når den sidste af dem fjernes.
CREATE TABLE IF NOT EXISTS findes_i(raekke TEXT NOT NULL, fil INTEGER NOT NULL, PRIMARY KEY(raekke, fil)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS elnet(omraade TEXT NOT NULL, time INTEGER NOT NULL, co2 REAL, andre REAL, hentet INTEGER NOT NULL, PRIMARY KEY(omraade, time)) WITHOUT ROWID;
"""
# tilstand: "ok", "venter" (CO2 mangler endnu), "foreloebig" (metan og lattergas er reserveværdien)
# eller "ukendt" (uden for Danmark, eller Energinet har ikke tal for timen).


class Flaade:
    """Flådens rækker i én fil. Hver metode åbner selv filen, så den kan bruges fra alle tråde."""

    def __init__(self, fil: Path, http: Any, lager: Any, net: threading.Lock, ur: Callable[[], datetime]) -> None:
        self._fil, self._http, self._lager, self._net, self._ur = fil, http, lager, net, ur
        self._laas = threading.Lock()
        self.vaek = threading.Event()
        self._henter = False
        self._halvt: tuple[Any, list[dict]] = (None, [])

    def _aabn(self) -> sqlite3.Connection:
        if not self._fil.exists():
            self._fil.parent.mkdir(parents=True, exist_ok=True)
            # Nummerplader og ladetider er kun for ejeren af computeren.
            os.close(os.open(self._fil, os.O_CREAT | os.O_WRONLY, 0o600))
        db = sqlite3.connect(self._fil)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA secure_delete=ON")  # en fjernet fil skal også være væk fra disken
        db.executescript(SKEMA)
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
                    "INSERT OR IGNORE INTO raekker(id, plade, type, start, slut, maaned, maengde, beloeb, sted, omraade, co2, tilstand) "
                    "VALUES(:id, :plade, :type, :start, :slut, :maaned, :maengde, :beloeb, :sted, :omraade, :co2, :tilstand)",
                    {**r, "tilstand": tilstand},
                ).rowcount
                db.execute("INSERT OR IGNORE INTO findes_i VALUES(?,?)", (r["id"], nr))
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
            db.execute("DELETE FROM raekker WHERE id NOT IN (SELECT raekke FROM findes_i)")

        self._koer(slet)
        return {"ok": True}

    # --- Overblikket ---

    def overblik(self, periode: str = "") -> dict[str, Any]:
        """Tallene for et år (2026) eller en måned (2026-12). Uden periode bruges det nyeste år."""

        def byg(db: sqlite3.Connection) -> dict[str, Any]:
            maaneder = [r[0] for r in db.execute("SELECT DISTINCT maaned FROM raekker ORDER BY 1 DESC")]
            valgt = periode if any(m.startswith(periode) for m in maaneder) and re.fullmatch(r"\d{4}(-\d{2})?", periode, re.A) else maaneder[0][:4] if maaneder else ""
            biler: dict[str, dict[str, Any]] = {}
            for r in db.execute(
                "SELECT plade, type, tilstand, COUNT(*) antal, SUM(maengde) maengde, SUM(co2) co2, SUM(beloeb) beloeb, COUNT(beloeb) medBeloeb "
                "FROM raekker WHERE substr(maaned, 1, ?)=? GROUP BY plade, type, tilstand",
                (len(valgt), valgt),
            ):
                b = biler.setdefault(r["plade"], {"plade": r["plade"], "kwh": 0, "diesel": 0, "benzin": 0, "co2": 0, "beloeb": 0, "medBeloeb": 0, "antal": 0, "venter": 0, "ukendt": 0, "foreloebig": 0})
                b["kwh" if r["type"] == "el" else r["type"]] += r["maengde"]
                b["co2"] += r["co2"] or 0
                b["beloeb"] += r["beloeb"] or 0
                b["medBeloeb"] += r["medBeloeb"]
                b["antal"] += r["antal"]
                if r["tilstand"] != "ok":
                    b[r["tilstand"]] += r["antal"]
            alle = sorted(biler.values(), key=lambda b: (-b["co2"], b["plade"]))
            felter = [k for k in alle[0] if k != "plade"] if alle else []
            ialt = {k: round(sum(b[k] for b in alle), 3) for k in felter}
            for b in alle:
                b.update({k: round(b[k], 3) for k in felter})
            filer = [dict(r) for r in db.execute("SELECT nr, navn, slags, tid, (SELECT COUNT(*) FROM findes_i WHERE fil=nr) antal FROM filer ORDER BY nr DESC")]
            return {"periode": valgt, "maaneder": maaneder, "biler": alle, "ialt": ialt, "filer": filer}

        tomt = {"periode": "", "maaneder": [], "biler": [], "ialt": {}, "filer": []}
        pause = self._lager.pause_til
        return {**(self._koer(byg, skriver=False) or tomt), "henter": self._henter, "pause": bool(pause and pause > self._ur()), "faktor": FAKTOR}

    # --- Elnettets CO2 time for time ---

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
            if h["co2"] is None:  # kan stadig nå at komme for de seneste dage
                return denne - t < 72 and nu - h["hentet"] > 3000
            # Efter to måneder kommer der ikke flere tal for timen.
            return h["andre"] is None and denne - t < 60 * 24 and nu - h["hentet"] > 86400

        timer = set()
        for r in db.execute("SELECT omraade, start, slut FROM raekker WHERE omraade IS NOT NULL AND tilstand IN ('venter','foreloebig')"):
            timer |= {(t, r["omraade"]) for t in fordel_timer(laes_utc(r["start"]), laes_utc(r["slut"]), 1) if skal(r["omraade"], t)}
        ud: list[tuple[int, int, set[str]]] = []
        for t, omraade in sorted(timer):
            if ud and t - ud[-1][0] < BID_TIMER:
                ud[-1] = (ud[-1][0], t, ud[-1][2] | {omraade})
            else:
                ud.append((t, t, {omraade}))
        return ud

    async def _hent(self, foerste: int, sidste: int, omraader: set[str]) -> None:
        # Få, store kald: Energinet beder hurtigt om en pause ved mange.
        fra, til = (datetime.fromtimestamp(t * 3600, UTC) for t in (foerste, sidste + 1))
        filt = {"PriceArea": sorted(omraader)}
        co2: dict[tuple[str, int], list[float]] = defaultdict(list)
        # Beder Energinet om en pause mellem de to kald, skal det første ikke hentes igen.
        stykke = (foerste, sidste, sorted(omraader))
        if self._halvt[0] != stykke:
            self._halvt = (stykke, await hent_raekker(self._http, "CO2Emis", fra, til, filter_=filt, columns="Minutes5UTC,PriceArea,CO2Emission", limit="0"))
        for r in self._halvt[1]:
            if r.get("CO2Emission") is not None:
                co2[r["PriceArea"], int(laes_utc(r["Minutes5UTC"]).timestamp()) // 3600].append(float(r["CO2Emission"]))
        andre: dict[tuple[str, int], tuple[int, float]] = {}
        try:
            for r in await hent_raekker(
                self._http, "DeclarationGridEmission", fra, til, filter_={**filt, "FuelAllocationMethod": ["125%"]},
                columns="HourUTC,PriceArea,Version,CH4PerkWh,N2OPerkWh", limit="0",
            ):  # fmt: skip
                if r.get("CH4PerkWh") is None or r.get("N2OPerkWh") is None:
                    continue
                n, rang = (r["PriceArea"], int(laes_utc(r["HourUTC"]).timestamp()) // 3600), VERSION.get(r.get("Version"), 0)
                if n not in andre or rang > andre[n][0]:
                    andre[n] = (rang, round((r["CH4PerkWh"] * GWP_CH4 + r["N2OPerkWh"] * GWP_N2O) / 1000, 3))
        except EnerginetPause:
            raise
        except EnerginetFejl:
            pass  # CO2 alene er det meste; reserven bruges, til tallene kan hentes
        self._halvt = (None, [])
        nu = int(self._ur().timestamp())
        nye = [
            (o, t, sum(c) / len(c) if (c := co2.get((o, t))) else None, andre[o, t][1] if (o, t) in andre else None, nu)
            for o in sorted(omraader) for t in range(foerste, sidste + 1)
        ]  # fmt: skip
        self._koer(lambda db: db.executemany("INSERT OR REPLACE INTO elnet VALUES(?,?,?,?,?)", nye))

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
        return rest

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
            self._henter = True
            try:
                with self._net:
                    vent = koer_async(self.hent_et())
            except Exception as fejl:  # noqa: BLE001 - tråden skal overleve
                print(f"Flådens CO2 fejlede: {fejl!r}", flush=True)
                vent = 300.0
            self._henter = vent is not None and vent < 3600
            if vent != 0:
                self.vaek.wait(vent)
