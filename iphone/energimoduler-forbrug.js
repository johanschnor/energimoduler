// Energimoduler: Bil og husstand, kWh som widget på iPhone og iPad. Kræver appen Scriptable.
// https://github.com/johanschnor/energimoduler · MIT
// Tal: din egen Home Assistant eller den lokale udgave af Energimoduler.

const MODUL = "forbrug";

// Fælles for alle widgets. Sættes ind efter valgene øverst i scriptet.
const TIME = 3600000;
const MINUT = 60000;
const FARVE = { groen: "#16a34a", gul: "#f59e0b", roed: "#dc2626", graa: "#8e8e93" };

const da = (Device.preferredLanguages()[0] || "").startsWith("da");
const nu = Date.now();
const familie = config.widgetFamily || "medium";

// --- Tid og tal. Dagen er altid dansk, også når telefonen er i udlandet. ---

const DELE = new Intl.DateTimeFormat("en-CA", { timeZone: "Europe/Copenhagen", year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", hourCycle: "h23" });
function dansk(ms) {
  const d = {};
  for (const p of DELE.formatToParts(new Date(ms))) d[p.type] = p.value;
  return { dato: `${d.year}-${d.month}-${d.day}`, time: d.hour };
}
function datoFor(dage) {
  const d = new Date(`${dansk(nu).dato}T12:00:00Z`);
  d.setUTCDate(d.getUTCDate() + dage);
  return d.toISOString().slice(0, 10);
}
function midnat(dage) {
  const dato = datoFor(dage);
  const utc = Date.parse(`${dato}T00:00:00Z`);
  return dansk(utc - 2 * TIME).dato === dato ? utc - 2 * TIME : utc - TIME;
}
const heltal = (ms) => Math.floor(ms / TIME) * TIME;
const laesUtc = (t) => Date.parse(t.replace(/Z?$/, "Z"));
const tal = (v, dec, mindst = dec) => v.toLocaleString(da ? "da-DK" : "en-GB", { minimumFractionDigits: mindst, maximumFractionDigits: dec });
const procent = (v, dec = 1) => tal(v, dec, 0) + (da ? "\u00a0%" : "%");
const klokken = (ms) => `${dansk(ms).time}${da ? "." : ":"}00`;
const dagNavn = (ms) => (dansk(ms).dato === datoFor(0) ? (da ? "i dag" : "today") : da ? "i morgen" : "tomorrow");
const enhed = (felt) => (felt === "pris" ? (da ? "kr./kWh" : "DKK/kWh") : "g CO₂/kWh");
const vis = (v, felt) => tal(v, felt === "pris" ? 2 : 0);

// --- Det gemte. Alle Energimoduler deler det, så Energinet ikke kaldes for tit. ---

const fm = FileManager.local();
const sti = (navn) => fm.joinPath(fm.cacheDirectory(), `energimoduler-${navn}.json`);
function laes(navn) {
  try { return JSON.parse(fm.readString(sti(navn))); } catch { return null; }
}
function gem(navn, indhold) {
  try { fm.writeString(sti(navn), JSON.stringify(indhold)); } catch { /* så hentes det igen næste gang */ }
}

// --- Tegning ---

const TEKST = Color.dynamic(new Color("#141414"), new Color("#f2f2f2"));
const DAEMPET = Color.dynamic(new Color("#5e5e5e"), new Color("#a0a0a0"));
const BUND = Color.dynamic(new Color("#ffffff"), new Color("#1c1c1e"));
const KANT = 14;

/** Pladsen inden for kanten. Målene er de mindste for hver skærm, så intet bliver skåret af. */
function plads() {
  const s = Device.screenSize();
  const [b, h] = [Math.min(s.width, s.height), Math.max(s.width, s.height)];
  const [lille, bred] = Device.isPad() ? [141, 305] : b < 375 ? [141, 292] : b < 390 ? (h < 800 ? [148, 321] : [155, 329]) : b < 414 ? [158, 338] : h < 800 ? [157, 348] : [169, 360];
  return { b: (familie === "small" ? lille : bred) - 2 * KANT, h: (familie === "large" ? bred : lille) - 2 * KANT };
}
function skriv(sted, tekst, stoerrelse, { fed = false, farve = DAEMPET } = {}) {
  const t = sted.addText(tekst);
  t.font = fed ? Font.boldSystemFont(stoerrelse) : Font.systemFont(stoerrelse);
  t.textColor = farve;
  t.lineLimit = 1;
  t.minimumScaleFactor = 0.6;
  return t;
}
/** Titel til venstre og en kort oplysning til højre. */
function hoved(w, hoejre) {
  const r = w.addStack();
  r.centerAlignContent();
  skriv(r, TITEL.toUpperCase(), 12, { fed: true, farve: TEKST });
  r.addSpacer();
  if (hoejre) skriv(r, hoejre, 11);
}
function billede(sted, img, b, h) {
  const i = sted.addImage(img);
  i.imageSize = new Size(b, h);
  return i;
}

/** Widgetten med en besked i stedet for tal. */
function besked(w, tekst) {
  if (!familie.startsWith("accessory")) {
    skriv(w, TITEL.toUpperCase(), 12, { fed: true, farve: TEKST });
    w.addSpacer();
  }
  skriv(w, tekst, 12).lineLimit = 5;
  w.addSpacer();
}
/** Et stort tal med enhed efter. */
function stort(sted, v, efter) {
  const r = sted.addStack();
  r.bottomAlignContent();
  skriv(r, v, 24, { fed: true, farve: TEKST });
  r.addSpacer(4);
  skriv(r, efter, 12);
  r.addSpacer();
}
/** Et gennemsigtigt billede at tegne i. Skriften er grå, så den kan læses på både lys og mørk bund. */
function laerred(b, h) {
  const ctx = new DrawContext();
  ctx.size = new Size(b, h);
  ctx.opaque = false;
  ctx.respectScreenScale = true;
  ctx.setFont(Font.systemFont(9));
  ctx.setTextColor(new Color(FARVE.graa));
  return ctx;
}
/** Låseskærmen: kun tekst, for telefonen fjerner selv farverne. */
function laas(w, { stor, enhed, under, kort = stor, kortEnhed = enhed }) {
  const hvid = { farve: Color.white() };
  if (familie === "accessoryInline") return void w.addText(`${stor} ${enhed}`);
  if (familie === "accessoryCircular") {
    w.addAccessoryWidgetBackground = true;
    skriv(w, kort, 16, { fed: true, ...hvid }).centerAlignText();
    skriv(w, kortEnhed, 9, hvid).centerAlignText();
    return;
  }
  skriv(w, TITEL, 12, hvid);
  skriv(w, `${stor} ${enhed}`, 17, { fed: true, ...hvid });
  skriv(w, under || " ", 12, hvid);
}
/** Beskeden, der vises, når man trykker på widgetten. Giver knappens nummer. */
async function vindue(titel, tekst, knapper) {
  const a = new Alert();
  a.title = titel;
  a.message = tekst;
  for (const k of knapper) a.addAction(k);
  a.addCancelAction(da ? "Luk" : "Close");
  return a.presentAlert();
}
function nytWidget() {
  const w = new ListWidget();
  if (!familie.startsWith("accessory")) {
    w.backgroundColor = BUND;
    w.setPadding(KANT, KANT, KANT, KANT);
  }
  return w;
}

// Bilen og husstanden. Tallene kommer fra din egen Home Assistant eller den lokale udgave, ikke fra nettet.
const TITEL = {
  ladninger: ["Mine ladninger", "My charges"], "hjemme-ude": ["Hjemme eller ude", "Home or away"], oekonomi: ["Bilens økonomi", "Car costs"],
  aftryk: ["Bil og husstand", "Car and home"], forbrug: ["Bil og husstand", "Car and home"],
}[MODUL][da ? 0 : 1];
const SLAGS = { ladninger: "bil", "hjemme-ude": "bil", oekonomi: "oekonomi", aftryk: "husstand", forbrug: "husstand" }[MODUL];
const BIL = SLAGS === "husstand" ? "" : String(args.widgetParameter || "").trim();
const BLAA = "#3b82f6";
const KG = "kg CO₂";

// --- Forbindelsen. Adresse og nøgle ligger i telefonens nøglering og deles af alle scripts. ---

const RING = "energimoduler-hjem";
function forbindelse() {
  try { return Keychain.contains(RING) ? JSON.parse(Keychain.get(RING)) : null; } catch { return null; }
}
/** Adressen uden sti, eller null. Uden kryptering kun til hjemmet, ellers kunne andre læse nøglen undervejs. */
function rensAdresse(tekst) {
  const m = /^(?:(https?):\/\/)?([a-z0-9.-]+)(:\d{1,5})?(?:\/.*)?$/i.exec(tekst.trim());
  if (!m) return null;
  const vaert = m[2].toLowerCase();
  const hjemme = !/[.]/.test(vaert) || /\.(local|lan|home|home\.arpa)$/.test(vaert)
    || /^(10|127|192\.168|172\.(1[6-9]|2\d|3[01])|100\.(6[4-9]|[7-9]\d|1[01]\d|12[0-7]))(\.\d{1,3})+$/.test(vaert);
  const slags = (m[1] || (hjemme ? "http" : "https")).toLowerCase();
  return slags === "http" && !hjemme ? null : `${slags}://${vaert}${m[3] || ""}`;
}
async function forbind() {
  const gammel = forbindelse();
  const a = new Alert();
  a.title = da ? "Hvor er dine tal?" : "Where are your figures?";
  a.message = da
    ? "Adressen på din Home Assistant, fx homeassistant.local:8123, og en adgangsnøgle. Nøglen laver du i Home Assistant under din profil, Sikkerhed, Langtidsholdbare adgangstokens.\n\nBruger du den lokale udgave, så skriv dens adresse, og lad nøglen være tom."
    : "The address of your Home Assistant, e.g. homeassistant.local:8123, and an access token. Create the token in Home Assistant under your profile, Security, Long-lived access tokens.\n\nIf you use the local edition, enter its address and leave the token empty.";
  a.addTextField("homeassistant.local:8123", gammel ? gammel.adresse : "");
  a.addSecureTextField(da ? "Adgangsnøgle" : "Access token", "");
  a.addAction(da ? "Gem" : "Save");
  a.addCancelAction(da ? "Annuller" : "Cancel");
  if ((await a.presentAlert()) !== 0) return false;
  const adresse = rensAdresse(a.textFieldValue(0));
  if (!adresse) {
    await vindue(da ? "Adressen kan ikke bruges" : "The address cannot be used", da ? "Uden for hjemmet skal adressen begynde med https://, så nøglen ikke kan læses undervejs." : "Outside your home the address must start with https:// so the token cannot be read on the way.", []);
    return false;
  }
  // Et tomt felt beholder nøglen, men kun til den samme adresse.
  const noegle = a.textFieldValue(1).trim() || (gammel && gammel.adresse === adresse ? gammel.noegle : "");
  Keychain.set(RING, JSON.stringify({ adresse, noegle }));
  gem("hjem-afvist", { til: 0 });
  return true;
}

const FEJL = {
  forbind: da ? "Åbn scriptet i Scriptable for at vælge, hvor dine tal ligger." : "Open the script in Scriptable to choose where your figures are.",
  afvist: da ? "Adgangsnøglen virker ikke. Åbn scriptet for at skrive en ny." : "The access token does not work. Open the script to enter a new one.",
  version: da ? "Energimoduler blev ikke fundet på adressen. Det kræver version 0.5.0 eller nyere." : "Energimoduler was not found at the address. Version 0.5.0 or later is needed.",
  net: da ? "Kan ikke få fat i dine tal. Er telefonen hjemme på wi-fi?" : "Cannot reach your figures. Is the phone on your home Wi-Fi?",
  ingen_bil: da ? "Tilføj bilen i Energimoduler for at se dens tal." : "Add the car in Energimoduler to see its figures.",
  ingen_maaler: da ? "Tilføj en elmåler eller en bil i Energimoduler." : "Add an electricity meter or a car in Energimoduler.",
  ingen_oekonomi: da ? "Skriv bilens tal i Energimoduler." : "Enter the car's figures in Energimoduler.",
  ingen_data: da ? "Dine tal er ikke klar endnu. Widgetten prøver igen." : "Your figures are not ready yet. The widget will try again.",
  ikke_sat_op: da ? "Energimoduler er ikke sat op i Home Assistant." : "Energimoduler is not set up in Home Assistant.",
};

/** { d, tid } eller { fejl }. Kan tallene ikke hentes, bruges de sidst gemte. */
async function hentHjem() {
  const f = forbindelse();
  if (!f) return { fejl: "forbind" };
  const noegle = `hjem-${SLAGS}-${encodeURIComponent(BIL)}`;
  const laest = laes(noegle);
  const gemt = laest && laest.adresse === f.adresse ? laest : null;
  // Home Assistant kan spærre en adresse, der bliver ved med en forkert nøgle.
  const afvist = laes("hjem-afvist");
  if (afvist && afvist.til > nu) return { fejl: "afvist" };
  let fejl = "net";
  try {
    const r = new Request(`${f.adresse}/api/energimoduler/${SLAGS}${BIL ? `?bil=${encodeURIComponent(BIL)}` : ""}`);
    r.timeoutInterval = 10;
    r.allowInsecureRequest = f.adresse.startsWith("http://");
    if (f.noegle) r.headers = { Authorization: `Bearer ${f.noegle}` };
    const tekst = await r.loadString();
    const status = r.response.statusCode;
    if (status === 401) {
      gem("hjem-afvist", { til: nu + 6 * TIME });
      return { fejl: "afvist" };
    }
    if (status === 404) return { fejl: "version" };
    if (status === 200) {
      const d = JSON.parse(tekst);
      if (d.format) {
        gem(noegle, { adresse: f.adresse, tid: nu, d });
        return { d, tid: nu };
      }
      if (d.fejl && d.fejl !== "ingen_data") return { fejl: d.fejl };
      fejl = d.fejl || "version";
    }
  } catch (e) {
    console.warn(String(e));
  }
  return gemt ? { d: gemt.d, tid: gemt.tid } : { fejl };
}

// --- Tekst ---

const KLOKKE = { hour: "2-digit", minute: "2-digit" };
const datoTekst = (t, valg) => new Date(t).toLocaleString(da ? "da-DK" : "en-GB", { timeZone: "Europe/Copenhagen", ...valg });
const maanedTekst = (m, valg = { month: "long" }) => datoTekst(`${m}-15T12:00:00Z`, valg).replace(".", "");
const beloeb = (v, dec = 0) => (v == null ? "-" : da ? `${tal(v, dec)}\u00a0kr.` : `DKK\u00a0${tal(v, dec)}`);
const kwh = (v) => tal(v, v < 10 ? 1 : 0);
const kilo = (v) => (v == null ? "-" : tal(v, v < 100 ? 1 : 0));
const ladningerOrd = (n) => `${n} ${da ? (n === 1 ? "ladning" : "ladninger") : n === 1 ? "charge" : "charges"}`;
const STED = { hjemme: [da ? "Hjemme" : "Home", FARVE.groen], ude: [da ? "Ude" : "Away", FARVE.gul], ukendt: [da ? "Ukendt sted" : "Unknown place", FARVE.graa] };
const delvis = (x, ialt) => x.sum != null && x.kwh < ialt * 0.98;
/** Står der ikke priser på alle kWh, er summen det mindste, det kan være. */
const mindst = (x, ialt, tekst) => (delvis(x, ialt) ? `${da ? "mindst" : "at least"} ${tekst}` : tekst);
const fraNaar = (tid) => {
  if (nu - tid < 2 * TIME) return null;
  const s = dansk(tid).dato === datoFor(0) ? datoTekst(tid, KLOKKE) : datoTekst(tid, { day: "numeric", month: "short" });
  return da ? `Fra ${s}` : `From ${s}`;
};

// --- Tegning ---

/** En bjælke delt efter værdierne. */
function bjaelke(sted, dele, b, h = 8) {
  const ctx = laerred(b, h);
  const vist = dele.filter(([v]) => v > 0);
  const sum = vist.reduce((a, [v]) => a + v, 0);
  let x = 0;
  for (const [v, farve] of vist) {
    const bredde = (v / sum) * (b - 2 * (vist.length - 1));
    const p = new Path();
    const runding = Math.min(3, bredde / 3);
    p.addRoundedRect(new Rect(x, 0, bredde, h), runding, runding);
    ctx.addPath(p);
    ctx.setFillColor(new Color(farve));
    ctx.fillPath();
    x += bredde + 2;
  }
  billede(sted, ctx.getImage(), b, h);
}
/** Navn til venstre, værdi til højre. Farven er en prik foran. */
function linje(sted, navn, v, farve, str = 12, fed = true) {
  const l = sted.addStack();
  l.centerAlignContent();
  if (farve) {
    skriv(l, "●", 9, { farve: new Color(farve) });
    l.addSpacer(5);
  }
  skriv(l, navn, str, farve ? { farve: TEKST } : {});
  l.addSpacer();
  skriv(l, v, str, fed ? { fed: true, farve: TEKST } : {});
}
/** Tal over for hinanden, lige brede. */
function fliser(sted, felter, b) {
  const r = sted.addStack();
  for (const [navn, v] of felter) {
    const f = r.addStack();
    f.size = new Size(b / felter.length, 0);
    f.layoutVertically();
    skriv(f, navn, 11);
    skriv(f, v, 15, { fed: true, farve: TEKST });
  }
}

function tegnLadninger(w, d, fra) {
  const { b, h } = plads();
  const m = d.maaned;
  const igang = (d.ladninger[0] || {}).igang;
  hoved(w, fra || (igang ? (da ? "Lader nu" : "Charging now") : maanedTekst(m.maaned, { month: familie === "small" ? "short" : "long" })));
  w.addSpacer(4);
  if (familie === "small") {
    stort(w, kwh(m.kwh), "kWh");
    w.addSpacer();
    skriv(w, ladningerOrd(m.antal), 12);
    skriv(w, mindst(m.kr, m.kwh, beloeb(m.kr.sum)), 14, { fed: true, farve: TEKST });
    skriv(w, mindst(m.co2Kg, m.kwh, `${kilo(m.co2Kg.sum)} ${KG}`), 14, { fed: true, farve: TEKST });
    return;
  }
  fliser(w, [[da ? "Ladninger" : "Charges", String(m.antal)], [da ? "Ladet" : "Charged", `${kwh(m.kwh)} kWh`], [delvis(m.kr, m.kwh) ? (da ? "Pris, mindst" : "Cost, at least") : da ? "Pris" : "Cost", beloeb(m.kr.sum)], [delvis(m.co2Kg, m.kwh) ? (da ? "CO₂, mindst" : "CO₂, at least") : "CO₂", m.co2Kg.sum == null ? "-" : `${kilo(m.co2Kg.sum)} kg`]], b);
  const antal = Math.max(1, Math.floor((h - 15 - 4 - 34 - 6) / 32));
  if (!d.ladninger.length) {
    w.addSpacer();
    skriv(w, da ? "Ladningerne kommer her, når bilen har ladet." : "Charges appear here once the car has charged.", 12);
  }
  seneste(w, d, antal);
  w.addSpacer();
}
/** De seneste ladninger, to linjer til hver. */
function seneste(w, d, antal) {
  for (const l of d.ladninger.slice(0, antal)) {
    w.addSpacer(familie === "large" ? null : 4);
    linje(w, datoTekst(l.start, { weekday: "short", day: "numeric", month: "short" }), `${tal(l.kwh, 1)} kWh`);
    linje(w, l.igang ? (da ? `fra ${datoTekst(l.start, KLOKKE)}` : `from ${datoTekst(l.start, KLOKKE)}`) : `${datoTekst(l.start, KLOKKE)}–${datoTekst(l.slut, KLOKKE)}`, [d.stedKendt && STED[l.sted][0], l.kr != null && beloeb(l.kr), l.co2Kg != null && `${kilo(l.co2Kg)} kg`].filter(Boolean).join(" · ") || " ", null, 11, false);
  }
}

function tegnHjemmeUde(w, d, fra) {
  if (!d.stedKendt) return besked(w, da ? "Vælg en sensor for, om bilen er hjemme, i Energimoduler." : "Choose a sensor for whether the car is at home in Energimoduler.");
  const steder = Object.keys(STED).filter((s) => d.aar[s].antal);
  const ialt = steder.reduce((a, s) => a + d.aar[s].antal, 0);
  if (!ialt) return besked(w, da ? "Tallene kommer, når bilen har ladet." : "The figures appear once the car has charged.");
  const { b, h } = plads();
  const stor = familie === "large";
  hoved(w, fra || (familie === "small" ? null : String(d.aar.aar)));
  w.addSpacer(4);
  stort(w, procent((d.aar.hjemme.antal / ialt) * 100, 0), familie === "small" ? (da ? "hjemme" : "at home") : da ? "af ladningerne var hjemme" : "of charges were at home");
  w.addSpacer(stor ? 8 : null);
  bjaelke(w, steder.map((s) => [d.aar[s].antal, STED[s][1]]), b);
  w.addSpacer(stor ? 8 : null);
  for (const s of steder) linje(w, STED[s][0], familie === "small" ? `${kwh(d.aar[s].kwh)} kWh` : `${ladningerOrd(d.aar[s].antal)} · ${kwh(d.aar[s].kwh)} kWh`, STED[s][1]);
  if (stor) seneste(w, d, Math.floor((h - 140) / 36));
}

const GRUPPE = { anskaffelse: [da ? "Køb" : "Purchase", BLAA], drift: [da ? "Drift" : "Running", FARVE.groen], vedligehold: [da ? "Vedligehold" : "Maintenance", FARVE.gul], forsikring: [da ? "Forsikring" : "Insurance", "#a78bfa"] };
function tegnOekonomi(w, d, fra) {
  if (!d.udfyldt) return besked(w, FEJL.ingen_oekonomi);
  const { b } = plads();
  const grupper = d.grupper.filter((g) => g.poster.length);
  hoved(w, fra || (familie !== "small" && d.prKm != null ? `${beloeb(d.prKm, 2)} ${da ? "pr. km" : "per km"}` : null));
  w.addSpacer(4);
  stort(w, beloeb(d.prMaaned), familie === "small" ? "" : da ? "om måneden" : "a month");
  if (familie === "small") skriv(w, da ? "om måneden" : "a month", 12);
  w.addSpacer();
  bjaelke(w, grupper.map((g) => [g.kr, GRUPPE[g.gruppe][1]]), b, familie === "large" ? 14 : 8);
  w.addSpacer();
  if (familie === "small") {
    linje(w, da ? "Om året" : "A year", beloeb(d.prAar));
    if (d.prKm != null) linje(w, da ? "Pr. km" : "Per km", beloeb(d.prKm, 2));
    return;
  }
  if (familie === "large") {
    for (const g of grupper) {
      linje(w, GRUPPE[g.gruppe][0], beloeb(g.kr), GRUPPE[g.gruppe][1], 15);
      w.addSpacer(8);
    }
    w.addSpacer();
    linje(w, da ? "Om året" : "A year", beloeb(d.prAar), null, 15);
    if (d.prKm != null) linje(w, da ? "Pr. km" : "Per km", beloeb(d.prKm, 2), null, 15);
    return;
  }
  // To kolonner, så alle fire grupper kan være der.
  const alle = grupper.map((g) => [GRUPPE[g.gruppe][0], beloeb(g.kr), GRUPPE[g.gruppe][1]]);
  for (let i = 0; i < alle.length; i += 2) {
    if (i) w.addSpacer(3);
    const r = w.addStack();
    alle.slice(i, i + 2).forEach((g, k) => {
      if (k) r.addSpacer(16);
      const f = r.addStack();
      f.size = new Size((b - 16) / 2, 0);
      f.layoutVertically();
      linje(f, ...g);
    });
    if (alle.length - i === 1) r.addSpacer();
  }
}

/** Månederne som [husstand, bil]. En del, der ikke er målt, er null. */
function maaneder(d) {
  const kg = MODUL === "aftryk";
  return d.maaneder.map((m) => {
    const [hus, bil] = kg ? [m.aftryk?.husKg, m.aftryk?.bilKg] : [m.samletKwh?.hus, m.samletKwh?.bil];
    const kendt = hus != null || bil != null;
    // En måned, hvor elmåleren mangler CO₂, kan ikke sammenlignes med de andre.
    return { maaned: m.maaned, hus: hus ?? 0, bil: bil ?? 0, sum: kendt ? (hus ?? 0) + (bil ?? 0) : null, helt: !kg || (!!m.aftryk?.helt && !(d.harMaaler && hus == null)) };
  });
}
function stabler(alle, b, h) {
  const ctx = laerred(b, h);
  const [top, bund] = [12, 13];
  const max = Math.max(1, ...alle.map((m) => m.sum || 0));
  const trin = Math.min(b / alle.length, 84);
  const bredde = trin - (trin > 20 ? 5 : 3);
  alle.forEach((m, i) => {
    const x = i * trin;
    let y = h - bund;
    for (const [v, farve] of [[m.hus, BLAA], [m.bil, FARVE.groen]]) {
      if (v <= 0) continue;
      const hoejde = Math.max(1.5, (v / max) * (h - top - bund));
      y -= hoejde;
      const p = new Path();
      const runding = Math.min(2, hoejde / 3);
      p.addRoundedRect(new Rect(x, y, bredde, hoejde - (hoejde > 4 ? 1 : 0)), runding, runding);
      ctx.addPath(p);
      ctx.setFillColor(new Color(farve, m.helt ? 1 : 0.4));
      ctx.fillPath();
    }
    ctx.setTextAlignedCenter();
    if (m.sum === max) ctx.drawTextInRect(tal(max, 0), new Rect(Math.max(0, x + bredde / 2 - 16), y - 12, 32, 12));
    const navn = maanedTekst(m.maaned, { month: "short" });
    ctx.drawTextInRect(trin >= 22 ? navn.slice(0, 3) : navn[0].toUpperCase(), new Rect(x - 2, h - 11, bredde + 4, 12));
  });
  return ctx.getImage();
}
function tegnMaaneder(w, d, fra) {
  const alle = maaneder(d);
  const denne = alle[alle.length - 1];
  const { b, h } = plads();
  const lille = familie === "small";
  hoved(w, fra);
  w.addSpacer(4);
  stort(w, denne.sum == null ? "-" : MODUL === "aftryk" ? kilo(denne.sum) : kwh(denne.sum), `${MODUL === "aftryk" ? KG : "kWh"} ${da ? "i" : "in"} ${maanedTekst(denne.maaned, { month: lille ? "short" : "long" })}`);
  w.addSpacer();
  const noegle = lille ? 0 : 18;
  const rest = h - 15 - 4 - 30 - 4 - noegle;
  billede(w, stabler(alle.slice(lille ? -6 : -12), b, rest), b, rest);
  if (lille) return;
  w.addSpacer(4);
  const r = w.addStack();
  r.centerAlignContent();
  for (const [navn, farve, v] of [[da ? "Husstanden" : "Household", BLAA, d.harMaaler], [da ? "Bilen" : "The car", FARVE.groen, d.bilSiden]]) {
    if (!v) continue;
    skriv(r, "●", 9, { farve: new Color(farve) });
    r.addSpacer(4);
    skriv(r, navn, 11);
    r.addSpacer(12);
  }
  r.addSpacer();
}

/** Ét tal og en linje til låseskærmen. */
function kort(d) {
  if (MODUL === "ladninger") return { stor: kwh(d.maaned.kwh), enhed: "kWh", under: [ladningerOrd(d.maaned.antal), d.maaned.kr.sum != null && beloeb(d.maaned.kr.sum)].filter(Boolean).join(" · ") };
  if (MODUL === "hjemme-ude") {
    const ialt = d.aar.hjemme.antal + d.aar.ude.antal + d.aar.ukendt.antal;
    return d.stedKendt && ialt ? { stor: procent((d.aar.hjemme.antal / ialt) * 100, 0), enhed: da ? "hjemme" : "at home", under: `${ladningerOrd(ialt)} ${da ? "i" : "in"} ${d.aar.aar}` } : null;
  }
  if (MODUL === "oekonomi") return d.udfyldt ? { stor: beloeb(d.prMaaned), enhed: da ? "/md." : "/mo.", kort: tal(d.prMaaned, 0), kortEnhed: da ? "kr./md." : "DKK/mo.", under: d.prKm != null ? `${beloeb(d.prKm, 2)} ${da ? "pr. km" : "per km"}` : "" } : null;
  const m = maaneder(d).pop();
  return m.sum == null ? null : { stor: MODUL === "aftryk" ? kilo(m.sum) : kwh(m.sum), enhed: MODUL === "aftryk" ? KG : "kWh", under: maanedTekst(m.maaned) };
}

function lavWidget({ d, tid, fejl }) {
  const w = nytWidget();
  if (fejl) besked(w, FEJL[fejl] || FEJL.net);
  else if (familie.startsWith("accessory")) {
    const k = kort(d);
    if (k) laas(w, k);
    else w.addText("-");
  } else ({ ladninger: tegnLadninger, "hjemme-ude": tegnHjemmeUde, oekonomi: tegnOekonomi }[MODUL] || tegnMaaneder)(w, d, fraNaar(tid));
  w.refreshAfterDate = new Date(nu + 20 * MINUT);
  return w;
}

/** Forklaringen, som vises, når man trykker på widgetten. */
function forklaring({ d, tid, fejl }) {
  if (fejl) return FEJL[fejl] || FEJL.net;
  const l = [];
  const daekker = (x, ialt, navn) => delvis(x, ialt) && l.push(da ? `${navn} dækker ${kwh(x.kwh)} af ${kwh(ialt)} kWh denne måned.` : `${navn} covers ${kwh(x.kwh)} of ${kwh(ialt)} kWh this month.`);
  if (SLAGS === "bil") l.push(da ? `Ladeloggen begyndte ${datoTekst(d.siden, { day: "numeric", month: "long", year: "numeric" })}.` : `The charge log began on ${datoTekst(d.siden, { day: "numeric", month: "long", year: "numeric" })}.`);
  if (MODUL === "ladninger") {
    daekker(d.maaned.kr, d.maaned.kwh, da ? "Prisen" : "The cost");
    daekker(d.maaned.co2Kg, d.maaned.kwh, "CO₂");
  }
  if (MODUL === "oekonomi") l.push(da ? "Alt er dine egne tal, regnet om til en måned. Tomme felter tæller ikke med." : "These are your own figures, converted to one month. Empty fields are not counted.");
  if (SLAGS === "husstand") {
    l.push(da ? "Husstanden er uden den strøm, bilen ladede hjemme. Bilen er al dens ladning, også ude. Den sidste søjle er måneden indtil nu." : "The household excludes what the car charged at home. The car is all its charging, also away. The last bar is the month so far.");
    if (maaneder(d).some((m) => !m.helt && m.sum != null)) l.push(da ? "Lyse søjler: CO₂ er kun kendt for en del af måneden." : "Pale bars: CO₂ is known for only part of the month.");
  }
  l.push(da ? `Hentet ${datoTekst(tid, { day: "numeric", month: "short", ...KLOKKE })} fra ${forbindelse().adresse}.` : `Fetched ${datoTekst(tid, { day: "numeric", month: "short", ...KLOKKE })} from ${forbindelse().adresse}.`);
  if (MODUL === "aftryk" || MODUL === "ladninger") l.push(`${da ? "CO₂ og spotpris" : "CO₂ and spot price"}: Energinet, Energi Data Service (CC BY 4.0).`);
  return l.join("\n\n");
}

if (config.runsInApp) {
  let klar = forbindelse() || (await forbind());
  while (klar) {
    const svar = await hentHjem();
    const valg = await vindue(TITEL, forklaring(svar), [da ? "Vis widget" : "Show widget", da ? "Skift forbindelse" : "Change connection"]);
    if (valg === 0) await lavWidget(svar).presentMedium();
    klar = valg === 1 && (await forbind());
  }
} else {
  Script.setWidget(lavWidget(await hentHjem()));
}
Script.complete();
