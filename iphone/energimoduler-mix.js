// Energimoduler: Elnettet lige nu som widget på iPhone og iPad. Kræver appen Scriptable.
// https://github.com/johanschnor/energimoduler · MIT
// Tal: Energinet, Energi Data Service, CC BY 4.0. Hentes direkte, uden konto.

// --- Dine valg ---
const OMRAADE = "DK1"; // DK1 er vest for Storebælt, DK2 er øst for. Kan også skrives under Parameter på widgetten.
const MOMS = true; // false: prisen vises uden moms
const TILLAEG = 0; // fast beløb i kr. pr. kWh, fx 0.95 til transport og afgift
// -----------------

const MODUL = "mix";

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

// Energinet, for det valgte område.
const BASE = "https://api.energidataservice.dk/dataset";
const valgt = String(args.widgetParameter || "").toUpperCase().match(/DK[12]/);
const omraade = valgt ? valgt[0] : OMRAADE;

async function kald(datasaet, fra, til, mere = "") {
  const t = (ms) => new Date(ms).toISOString().slice(0, 16);
  const filter = encodeURIComponent(JSON.stringify({ PriceArea: [omraade] }));
  const r = new Request(`${BASE}/${datasaet}?start=${t(fra)}${til ? `&end=${t(til)}` : ""}&timezone=UTC&filter=${filter}${mere || "&limit=10000"}`);
  r.timeoutInterval = 12;
  const tekst = await r.loadString();
  if (r.response.statusCode === 429) {
    const s = Number((/try again in\s+(\d+)/i.exec(tekst) || [])[1]) || 60;
    gem("pause", { til: Date.now() + Math.min(s, 3600) * 1000 });
  }
  if (r.response.statusCode !== 200) throw new Error(`${datasaet}: ${r.response.statusCode}`);
  return JSON.parse(tekst).records || [];
}

// Elpris, CO₂ og Elnettet: timerne i dag og i morgen.
const KILDER = {
  vind: { da: "Vind", en: "Wind", farve: "#16a34a", felter: ["OffshoreWindPower", "OnshoreWindPower"] },
  sol: { da: "Sol", en: "Solar", farve: "#facc15", felter: ["SolarPower"] },
  biomasse: { da: "Biomasse/biogas", en: "Biomass/biogas", farve: "#84cc16", felter: ["Biomass", "Biogas"] },
  vandkraft: { da: "Vandkraft", en: "Hydro", farve: "#38bdf8", felter: ["HydroPower"] },
  affald: { da: "Affald", en: "Waste", farve: "#a78bfa", felter: ["Waste"] },
  fossil: { da: "Fossilt", en: "Fossil", farve: "#9ca3af", felter: ["FossilGas", "FossilOil", "FossilHardCoal"] },
};
// Affald er ikke med: en del af det er plast og andet fossilt.
const VEDVARENDE = ["vind", "sol", "biomasse", "vandkraft"];
const HVERT = { priser: 30, co2: 5, prognose: 30, mix: 10 }; // minutter mellem hentninger
const BRUGER = { elpris: ["priser"], co2: ["co2", "prognose"], mix: ["mix", "priser", "co2", "prognose"] }[MODUL];

const TITEL = { elpris: da ? "Elpris" : "Power price", co2: "CO₂", mix: da ? "Elnettet" : "The grid" }[MODUL];


const HENT = {
  priser: () => kald("DayAheadPrices", midnat(0), midnat(2), "&columns=TimeUTC,DayAheadPriceDKK&limit=10000"),
  co2: () => kald("CO2Emis", midnat(0), midnat(2), "&columns=Minutes5UTC,CO2Emission&limit=10000"),
  prognose: () => kald("CO2EmisProg", midnat(0), midnat(2), "&columns=Minutes5UTC,CO2Emission&limit=10000"),
  // Kan være flere timer forsinket, så der ledes efter den nyeste.
  mix: () => kald("GenerationProdTypeExchange", nu - 24 * TIME, null, "&sort=TimeUTC%20DESC&limit=1"),
};


/** Nye tal, når de gemte er for gamle. Svarer Energinet ikke, bruges de gemte. */
async function hent(navn) {
  const noegle = `${navn}-${omraade}`;
  const gemt = laes(noegle);
  if (gemt && nu - gemt.tid < HVERT[navn] * MINUT) return gemt;
  const pause = laes("pause");
  if (pause && pause.til > Date.now()) return gemt;
  try {
    const nyt = { tid: Date.now(), raekker: await HENT[navn]() };
    if (!nyt.raekker.length && gemt) return gemt;
    gem(noegle, nyt);
    return nyt;
  } catch (e) {
    console.warn(String(e));
    return gemt;
  }
}

// --- Beregning, som i integrationen til Home Assistant ---

function prTime(raekker, tidsfelt, felt) {
  const g = new Map();
  for (const r of raekker) {
    if (!r[tidsfelt] || r[felt] == null) continue;
    const t = heltal(laesUtc(r[tidsfelt]));
    g.set(t, [...(g.get(t) || []), Number(r[felt])]);
  }
  return new Map([...g].map(([t, v]) => [t, v.reduce((a, b) => a + b, 0) / v.length]));
}
function bygTimer(raa) {
  const p = prTime(raa.priser, "TimeUTC", "DayAheadPriceDKK");
  const maalt = prTime(raa.co2, "Minutes5UTC", "CO2Emission");
  const frem = prTime(raa.prognose, "Minutes5UTC", "CO2Emission");
  const [fra, til] = [midnat(0), midnat(2)];
  return [...new Set([...p.keys(), ...maalt.keys(), ...frem.keys()])].filter((t) => t >= fra && t < til).sort((a, b) => a - b).map((t) => {
    const g = maalt.has(t) ? maalt.get(t) : frem.get(t);
    return { tid: t, pris: p.has(t) ? (p.get(t) / 1000) * (MOMS ? 1.25 : 1) + TILLAEG : null, co2: g == null ? null : Math.round(g) };
  });
}
function bygMix(r) {
  if (!r) return null;
  const mwh = Object.entries(KILDER).map(([k, v]) => [k, v.felter.reduce((a, f) => a + (Number(r[f]) || 0), 0)]);
  const ialt = mwh.reduce((a, [, v]) => a + v, 0);
  if (ialt <= 0) return null;
  const andel = (v) => Math.round((v / ialt) * 1000) / 10;
  return {
    tid: laesUtc(r.TimeUTC),
    kilder: mwh.map(([kilde, v]) => ({ kilde, andel: andel(v) })).filter((k) => k.andel > 0),
    vedvarende: andel(mwh.filter(([k]) => VEDVARENDE.includes(k)).reduce((a, [, v]) => a + v, 0)),
  };
}
function co2Lige(raekker) {
  const m = raekker.filter((r) => r.Minutes5UTC && r.CO2Emission != null).sort((a, b) => (a.Minutes5UTC < b.Minutes5UTC ? 1 : -1))[0];
  return m && nu - laesUtc(m.Minutes5UTC) <= TIME ? Math.round(m.CO2Emission) : null;
}
async function hentData() {
  const raa = { priser: [], co2: [], prognose: [], mix: [] };
  let hentet = null;
  for (const navn of BRUGER) {
    const svar = await hent(navn);
    if (!svar) continue;
    raa[navn] = svar.raekker;
    if (hentet == null || svar.tid < hentet) hentet = svar.tid;
  }
  return { hentet, timer: bygTimer(raa), co2Nu: co2Lige(raa.co2), mix: bygMix(raa.mix[0]) };
}

const fraNu = (d, felt) => d.timer.filter((t) => t[felt] != null && t.tid >= heltal(nu));
const bedsteTime = (d, felt) => fraNu(d, felt).reduce((b, t) => (!b || t[felt] < b[felt] ? t : b), null);
function bedsteVindue(d, felt, antal = 3) {
  const t = fraNu(d, felt);
  let bedst = null;
  for (let i = 0; i + antal <= t.length; i++) {
    const del = t.slice(i, i + antal);
    if (del[antal - 1].tid - del[0].tid !== (antal - 1) * TIME) continue;
    const snit = del.reduce((a, x) => a + x[felt], 0) / antal;
    if (!bedst || snit < bedst.snit) bedst = { fra: del[0].tid, til: del[antal - 1].tid + TIME, snit };
  }
  return bedst;
}
const dagens = (d, felt, dag) => d.timer.filter((t) => t[felt] != null && dansk(t.tid).dato === datoFor(dag));
function lige(d, felt) {
  if (felt === "co2" && d.co2Nu != null) return d.co2Nu;
  const t = d.timer.find((x) => x.tid === heltal(nu));
  return t ? t[felt] : null;
}
/** Dagens egne tredjedele: grøn er de laveste timer, rød de højeste. */
function farver(vaerdier) {
  const v = [...vaerdier].sort((a, b) => a - b);
  const k = Math.max(1, Math.floor(v.length / 3));
  const [lav, hoej] = [v[k - 1], v[v.length - k]];
  return (x) => (v.length < 3 || lav === hoej ? FARVE.gul : x <= lav ? FARVE.groen : x >= hoej ? FARVE.roed : FARVE.gul);
}

/** Er tallene over 2 timer gamle, skrives det i stedet for den sædvanlige oplysning. */
const gammel = (d) => (d.hentet && nu - d.hentet > 2 * TIME ? (da ? `Fra kl. ${klokken(d.hentet)}` : `From ${klokken(d.hentet)}`) : null);

/** Søjlerne for en eller to dage. Skriften i billedet er grå, så den kan læses på både lys og mørk bund. */
function soejler(dage, felt, b, h) {
  const ctx = new DrawContext();
  ctx.size = new Size(b, h);
  ctx.opaque = false;
  ctx.respectScreenScale = true;
  ctx.setFont(Font.systemFont(9));
  ctx.setTextColor(new Color(FARVE.graa));
  const [top, bund] = [12, 13];
  const alle = dage.flat();
  const max = Math.max(felt === "pris" ? 2 : 200, ...alle.map((t) => t[felt]));
  const luft = dage.length > 1 ? 6 : 0;
  const trin = (b - luft * (dage.length - 1)) / alle.length;
  const skrift = (tekst, x, y, plads = 16) => ctx.drawTextInRect(tekst, new Rect(Math.min(x, b - plads), y, plads, 12));
  let x = 0;
  dage.forEach((timer, dag) => {
    const farve = farver(timer.map((t) => t[felt]));
    if (dage.length > 1) skrift(dag ? (da ? "I morgen" : "Tomorrow") : da ? "I dag" : "Today", x, h - 11, 50);
    const hoejdeAf = (t) => Math.max(3, (Math.max(0, t[felt]) / max) * (h - top - bund));
    for (const t of timer) {
      const hoejde = hoejdeAf(t);
      const y = h - bund - hoejde;
      const sti = new Path();
      const bredde = Math.max(1, trin - (trin > 4 ? 1.5 : 1));
      sti.addRoundedRect(new Rect(x, y, bredde, hoejde), Math.min(2, bredde / 3), Math.min(2, bredde / 3));
      ctx.addPath(sti);
      ctx.setFillColor(new Color(farve(t[felt]), t.tid < heltal(nu) ? 0.35 : 1));
      ctx.fillPath();
      const kl = dansk(t.tid).time;
      if (dage.length === 1 && Number(kl) % 6 === 0) skrift(kl, x, h - 11);
      if (dage.length > 1 && kl === "12") skrift("12", x, h - 11);
      if (t.tid === heltal(nu)) {
        // Over den højeste af de søjler, ordet dækker.
        const naer = Math.ceil(14 / trin) + 1;
        const i = alle.indexOf(t);
        const over = h - bund - Math.max(...alle.slice(Math.max(0, i - naer * 2), i + naer * 2 + 1).map(hoejdeAf));
        ctx.setTextAlignedCenter();
        ctx.drawTextInRect(da ? "NU" : "NOW", new Rect(Math.max(0, Math.min(x + bredde / 2 - 14, b - 28)), over - 12, 28, 12));
        ctx.setTextAlignedLeft();
      }
      x += trin;
    }
    x += luft;
  });
  return ctx.getImage();
}
function tegnTimer(w, d, felt) {
  const { b, h } = plads();
  const dage = [dagens(d, felt, 0), dagens(d, felt, 1)].filter((x) => x.length);
  const v = lige(d, felt);
  if (!dage.length || v == null) return ingen(w);
  const bedst = bedsteVindue(d, felt);
  const bedstTekst = bedst && `${da ? (felt === "pris" ? "Billigst" : "Grønnest") : felt === "pris" ? "Cheapest" : "Greenest"} ${dagNavn(bedst.fra)} ${dansk(bedst.fra).time}–${dansk(bedst.til).time}`;
  hoved(w, gammel(d) || (familie === "small" ? omraade : bedstTekst));
  w.addSpacer(4);
  const r = w.addStack();
  r.bottomAlignContent();
  skriv(r, vis(v, felt), 24, { fed: true, farve: TEKST });
  r.addSpacer(4);
  skriv(r, `${enhed(felt)}${familie === "small" ? "" : da ? " nu" : " now"}`, 12);
  r.addSpacer();
  w.addSpacer();
  const rest = h - 15 - 4 - 30 - 4;
  if (familie === "large" && dage.length > 1) {
    dage.forEach((timer, i) => {
      if (i) w.addSpacer(8);
      skriv(w, i ? (da ? "I morgen" : "Tomorrow") : da ? "I dag" : "Today", 11, { fed: true });
      const hoejde = Math.floor((rest - 8 - 30) / 2);
      billede(w, soejler([timer], felt, b, hoejde), b, hoejde);
    });
  } else {
    billede(w, soejler(familie === "small" ? dage.slice(0, 1) : dage, felt, b, rest), b, rest);
  }
}

/** Ringen med andelen i midten. */
function ring(sted, mix, s) {
  const ctx = new DrawContext();
  ctx.size = new Size(s, s);
  ctx.opaque = false;
  ctx.respectScreenScale = true;
  const sum = mix.kilder.reduce((a, k) => a + k.andel, 0);
  const punkt = (r, v) => new Point(s / 2 + r * Math.sin(v), s / 2 - r * Math.cos(v));
  let fra = 0;
  for (const k of mix.kilder) {
    const til = fra + (k.andel / sum) * 2 * Math.PI;
    const n = Math.max(2, Math.ceil((til - fra) / 0.05));
    const buer = Array.from({ length: n + 1 }, (_, i) => fra + ((til - fra) * i) / n);
    const p = new Path();
    p.addLines([...buer.map((v) => punkt(s / 2, v)), ...buer.reverse().map((v) => punkt(s / 2 - s * 0.12, v))]);
    p.closeSubpath();
    ctx.addPath(p);
    ctx.setFillColor(new Color(KILDER[k.kilde].farve));
    ctx.fillPath();
    fra = til;
  }
  const st = sted.addStack();
  st.size = new Size(s, s);
  st.backgroundImage = ctx.getImage();
  st.layoutVertically();
  st.addSpacer();
  for (const [t, str, valg] of [[procent(mix.vedvarende), s * 0.17, { fed: true, farve: TEKST }], [da ? "vedvarende" : "renewable", s * 0.1, {}]]) {
    const r = st.addStack();
    r.size = new Size(s, 0);
    r.addSpacer();
    skriv(r, t, str, valg);
    r.addSpacer();
  }
  st.addSpacer();
}
const mixTimer = (mix) => `${da ? "kl. " : ""}${dansk(mix.tid).time}–${dansk(mix.tid + TIME).time}`;

function tegnMix(w, d) {
  if (!d.mix) return ingen(w);
  const { b, h } = plads();
  hoved(w, gammel(d) || mixTimer(d.mix));
  w.addSpacer();
  const s = Math.min(familie === "large" ? 130 : h - 15 - 8, b);
  const r = w.addStack();
  r.centerAlignContent();
  if (familie === "small") {
    r.addSpacer();
    ring(r, d.mix, s);
    r.addSpacer();
    return;
  }
  ring(r, d.mix, s);
  r.addSpacer(18);
  const liste = r.addStack();
  liste.layoutVertically();
  liste.spacing = 3;
  for (const k of d.mix.kilder) {
    const l = liste.addStack();
    l.centerAlignContent();
    skriv(l, "●", 9, { farve: new Color(KILDER[k.kilde].farve) });
    l.addSpacer(6);
    skriv(l, KILDER[k.kilde][da ? "da" : "en"], 12, { farve: TEKST });
    l.addSpacer();
    skriv(l, procent(k.andel), 12, { fed: true, farve: TEKST });
  }
  if (familie !== "large") return;
  w.addSpacer();
  const [p, g, c] = [bedsteTime(d, "pris"), bedsteTime(d, "co2"), lige(d, "co2")];
  const felter = [
    [da ? "Billigste time" : "Cheapest hour", p ? `${vis(p.pris, "pris")} ${da ? "kr." : "DKK"}` : "-", p ? `${dagNavn(p.tid)} ${da ? "kl." : "at"} ${klokken(p.tid)}` : " "],
    [da ? "Elpris lige nu" : "Price right now", lige(d, "pris") != null ? `${vis(lige(d, "pris"), "pris")} ${da ? "kr." : "DKK"}` : "-", da ? "pr. kWh" : "per kWh"],
    [da ? "CO₂ lige nu" : "CO₂ right now", c != null ? `${c} g` : "-", da ? "pr. kWh" : "per kWh"],
    [da ? "Grønneste time" : "Greenest hour", g ? klokken(g.tid) : "-", g ? `${dagNavn(g.tid)} · ${g.co2} g` : " "],
  ];
  for (let i = 0; i < 4; i += 2) {
    if (i) w.addSpacer(12);
    const raekke = w.addStack();
    for (const [navn, v, under] of felter.slice(i, i + 2)) {
      const f = raekke.addStack();
      f.size = new Size(b / 2, 0);
      f.layoutVertically();
      skriv(f, navn, 12);
      skriv(f, v, 19, { fed: true, farve: TEKST });
      skriv(f, under, 12);
      raekke.addSpacer(0);
    }
  }
  w.addSpacer();
}

const ingen = (w) => besked(w, da ? "Ingen tal fra Energinet lige nu. Widgetten prøver igen." : "No figures from Energinet right now. The widget will try again.");

/** Låseskærmen: kun tekst, for telefonen fjerner selv farverne. */
function tegnLaas(w, d) {
  const felt = MODUL === "co2" ? "co2" : "pris";
  const mix = MODUL === "mix";
  const v = mix ? d.mix && d.mix.vedvarende : lige(d, felt);
  if (v == null) {
    if (familie !== "accessoryRectangular") return void w.addText("-");
    return ingen(w);
  }
  if (familie === "accessoryInline") {
    w.addText(mix ? `${procent(v, 0)} ${da ? "vedvarende" : "renewable"}` : `${vis(v, felt)} ${enhed(felt)}`);
    return;
  }
  if (familie === "accessoryCircular") {
    w.addAccessoryWidgetBackground = true;
    for (const [t, s, fed] of [[mix ? procent(v, 0) : vis(v, felt), 16, true], [mix ? (da ? "vedv." : "renew.") : felt === "pris" ? (da ? "kr." : "DKK") : "g CO₂", 9, false]]) {
      const l = skriv(w, t, s, { fed, farve: Color.white() });
      l.centerAlignText();
    }
    return;
  }
  const bedst = mix ? null : bedsteVindue(d, felt);
  const hvid = { farve: Color.white() };
  skriv(w, `${TITEL} ${omraade}`, 12, hvid);
  skriv(w, mix ? `${procent(v)} ${da ? "vedvarende" : "renewable"}` : `${vis(v, felt)} ${enhed(felt)}`, 17, { fed: true, ...hvid });
  skriv(w, mix ? mixTimer(d.mix) : bedst ? `${felt === "pris" ? (da ? "Billigst" : "Cheapest") : da ? "Grønnest" : "Greenest"} ${dagNavn(bedst.fra)} ${dansk(bedst.fra).time}–${dansk(bedst.til).time}` : " ", 12, hvid);
}

function lavWidget(d) {
  const w = new ListWidget();
  if (familie.startsWith("accessory")) tegnLaas(w, d);
  else {
    w.backgroundColor = BUND;
    w.setPadding(KANT, KANT, KANT, KANT);
    if (MODUL === "mix") tegnMix(w, d);
    else tegnTimer(w, d, MODUL === "co2" ? "co2" : "pris");
  }
  // iOS bestemmer selv det præcise tidspunkt. Næste hele time skal "nu" flytte sig.
  w.refreshAfterDate = new Date(Math.min(nu + 15 * MINUT, heltal(nu) + TIME + MINUT));
  return w;
}

/** Forklaringen, som vises, når man trykker på widgetten. */
function forklaring(d) {
  const linjer = [];
  const spot = `${da ? "Spotpris" : "Spot price"} ${MOMS ? (da ? "inkl. moms" : "incl. VAT") : da ? "uden moms" : "excl. VAT"}${TILLAEG ? (da ? ` og ${tal(TILLAEG, 2)} kr./kWh i fast tillæg` : ` and a fixed DKK ${tal(TILLAEG, 2)}/kWh`) : da ? ", uden transport og afgift" : ", excl. transport and tax"}.`;
  if (MODUL === "mix") {
    if (d.mix) linjer.push(da ? `Produktionen er opgjort for ${mixTimer(d.mix)}.` : `Production is for ${mixTimer(d.mix)}.`);
    linjer.push(da ? "Affald tæller ikke som vedvarende." : "Waste does not count as renewable.", spot);
  } else {
    const felt = MODUL === "co2" ? "co2" : "pris";
    const v = bedsteVindue(d, felt);
    if (v) linjer.push(`${felt === "pris" ? (da ? "Billigste" : "Cheapest") : da ? "Grønneste" : "Greenest"} ${da ? "3 timer i træk" : "3 hours in a row"}: ${dagNavn(v.fra)} ${da ? "kl." : "at"} ${dansk(v.fra).time}–${dansk(v.til).time}, ${vis(v.snit, felt)} ${enhed(felt)}.`);
    linjer.push(felt === "pris"
      ? da ? "Grøn: dagens billigste tredjedel af timerne. Rød: den dyreste." : "Green: the cheapest third of the day's hours. Red: the most expensive."
      : da ? "Grøn: dagens grønneste tredjedel af timerne. Rød: den med mest CO₂. Kommende timer er en prognose." : "Green: the greenest third of the day's hours. Red: the one with the most CO₂. Coming hours are a forecast.");
    if (felt === "pris") linjer.push(spot);
  }
  linjer.push(`${da ? "Kilde" : "Source"}: Energinet, Energi Data Service (CC BY 4.0).`);
  return linjer.join("\n\n");
}

const data = await hentData();
if (config.runsInApp) {
  const a = new Alert();
  a.title = `${TITEL} · ${omraade}`;
  a.message = forklaring(data);
  a.addAction(da ? "Vis widget" : "Show widget");
  a.addCancelAction(da ? "Luk" : "Close");
  if ((await a.presentAlert()) === 0) await lavWidget(data).presentMedium();
} else {
  Script.setWidget(lavWidget(data));
}
Script.complete();
