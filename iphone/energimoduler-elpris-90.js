// Energimoduler: Elpris de seneste 90 dage som widget på iPhone og iPad. Kræver appen Scriptable.
// https://github.com/johanschnor/energimoduler · MIT
// Tal: Energinet, Energi Data Service, CC BY 4.0. Hentes direkte, uden konto.

// --- Dine valg ---
const OMRAADE = "DK1"; // DK1 er vest for Storebælt, DK2 er øst for. Kan også skrives under Parameter på widgetten.
const MOMS = true; // false: prisen vises uden moms
const TILLAEG = 0; // fast beløb i kr. pr. kWh, fx 0.95 til transport og afgift
const DAGE = 90; // 7 til 90
// -----------------

const MODUL = "elpris-90";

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

// Elpris og CO₂ dag for dag: dagens gennemsnit som linje, og fra laveste til højeste time som bånd.
const PRIS = MODUL === "elpris-90";
const FELT = PRIS ? "pris" : "co2";
const TITEL = PRIS ? (da ? "Elpris" : "Power price") : "CO₂";
const STREG = PRIS ? "#3b82f6" : FARVE.groen;
const ANTAL = Math.max(7, Math.min(90, Math.round(DAGE) || 90));
const DATO = (dato, valg) => new Date(`${dato}T12:00:00Z`).toLocaleDateString(da ? "da-DK" : "en-GB", { timeZone: "UTC", ...valg });
const kortDato = (d) => DATO(d, { day: "numeric", month: "short" });

/** Rækkerne som { dato: [laveste time, gennemsnit, højeste time] }. */
function prDag(raekker, tidsfelt, felt) {
  const timer = new Map();
  for (const r of raekker) {
    if (!r[tidsfelt] || r[felt] == null) continue;
    const t = heltal(laesUtc(r[tidsfelt]));
    const g = timer.get(t) || [0, 0];
    g[0] += Number(r[felt]);
    g[1] += 1;
    timer.set(t, g);
  }
  const dage = {};
  for (const [t, [sum, antal]] of timer) (dage[dansk(t).dato] ||= []).push(sum / antal);
  for (const [d, v] of Object.entries(dage)) dage[d] = [Math.min(...v), v.reduce((a, b) => a + b, 0) / v.length, Math.max(...v)];
  return dage;
}

/** De gemte dage plus dem, der mangler. En dag, der er slut, hentes kun én gang. */
async function hentDage() {
  const noegle = `dage-${FELT}-${omraade}`;
  const gemt = laes(noegle) || { tid: 0, faerdig: {}, dage: {} };
  const pause = laes("pause");
  if (nu - gemt.tid < 3 * TIME && dansk(gemt.tid).dato === datoFor(0) && gemt.antal >= ANTAL) return gemt;
  if (pause && pause.til > Date.now()) return gemt;
  // CO₂ måles hvert 5. minut og fylder mere, så den hentes i mindre bidder.
  const bid = PRIS ? 90 : 30;
  const aeldst = datoFor(-89);
  for (const d of Object.keys(gemt.dage)) if (d < aeldst) { delete gemt.dage[d]; delete gemt.faerdig[d]; }
  try {
    for (let slut = 0; slut > -ANTAL; slut -= bid) {
      const mangler = [];
      for (let i = Math.max(slut - bid, -ANTAL) + 1; i <= slut; i++) if (!gemt.faerdig[datoFor(i)]) mangler.push(i);
      if (!mangler.length) continue;
      const [fra, til] = [mangler[0], mangler[mangler.length - 1] + 1];
      const raekker = PRIS
        ? await kald("DayAheadPrices", midnat(fra), midnat(til), "&columns=TimeUTC,DayAheadPriceDKK&limit=10000")
        : await kald("CO2Emis", midnat(fra), midnat(til), "&columns=Minutes5UTC,CO2Emission&limit=10000");
      Object.assign(gemt.dage, PRIS ? prDag(raekker, "TimeUTC", "DayAheadPriceDKK") : prDag(raekker, "Minutes5UTC", "CO2Emission"));
      // De sidste målinger kan komme lidt efter midnat.
      for (const i of mangler) if (nu > midnat(i + 1) + 2 * TIME) gemt.faerdig[datoFor(i)] = 1;
      gem(noegle, gemt);
    }
    gemt.tid = nu;
    gemt.antal = ANTAL;
    gem(noegle, gemt);
  } catch (e) {
    console.warn(String(e));
  }
  return gemt;
}

const vaerdi = (v) => (PRIS ? (v / 1000) * (MOMS ? 1.25 : 1) + TILLAEG : v);
/** Dagene i rækkefølge. En dag uden tal er et hul og bliver ikke gættet. */
function serie(gemt) {
  const ud = [];
  for (let i = 1 - ANTAL; i <= 0; i++) {
    const d = gemt.dage[datoFor(i)];
    if (d) ud.push({ i, dato: datoFor(i), min: vaerdi(d[0]), snit: vaerdi(d[1]), max: vaerdi(d[2]) });
  }
  return ud;
}

function kurve(dage, b, h) {
  const ctx = laerred(b, h);
  const [venstre, top, bund] = [PRIS ? 24 : 20, 5, 14];
  const [foerste, sidste] = [dage[0].i, dage[dage.length - 1].i];
  const [lav, hoej] = [Math.min(0, ...dage.map((d) => d.min)), Math.max(PRIS ? 1 : 100, ...dage.map((d) => d.max))];
  const trin = [0.25, 0.5, 1, 2, 2.5, 5, 10, 20, 25, 50, 100, 200, 250, 500, 1000].find((t) => (hoej - lav) / t <= 4) || 2000;
  const x = (i) => venstre + ((i - foerste) / Math.max(1, sidste - foerste)) * (b - venstre - 1);
  const y = (v) => top + (1 - (v - lav) / (hoej - lav)) * (h - top - bund);
  const streg = (punkter, farve, bredde) => {
    const p = new Path();
    p.addLines(punkter);
    ctx.addPath(p);
    ctx.setStrokeColor(farve);
    ctx.setLineWidth(bredde);
    ctx.strokePath();
  };
  for (let k = Math.ceil(lav / trin); k * trin <= hoej; k++) {
    const v = k * trin || 0; // ikke -0
    streg([new Point(venstre, y(v)), new Point(b, y(v))], new Color(FARVE.graa, v === 0 ? 0.5 : 0.22), 0.5);
    ctx.drawTextInRect(tal(v, trin % 1 ? 2 : 0), new Rect(0, y(v) - 6, venstre, 12));
  }
  // Huller i dagene deler kurven.
  const stykker = [];
  for (const d of dage) {
    const s = stykker[stykker.length - 1];
    if (s && s[s.length - 1].i === d.i - 1) s.push(d);
    else stykker.push([d]);
  }
  for (const s of stykker.filter((q) => q.length > 1)) {
    const flade = new Path();
    flade.addLines([...s.map((d) => new Point(x(d.i), y(d.max))), ...[...s].reverse().map((d) => new Point(x(d.i), y(d.min)))]);
    flade.closeSubpath();
    ctx.addPath(flade);
    ctx.setFillColor(new Color(STREG, 0.25));
    ctx.fillPath();
    streg(s.map((d) => new Point(x(d.i), y(d.snit))), new Color(STREG), 1.75);
  }
  for (const d of dage) if (d.dato.endsWith("-01") && x(d.i) < b - 20) ctx.drawTextInRect(DATO(d.dato, { month: "short" }).replace(".", ""), new Rect(x(d.i), h - 11, 26, 12));
  return ctx.getImage();
}

const snitAf = (dage) => dage.reduce((a, d) => a + d.snit, 0) / dage.length;
const perioden = (dage) => `${dage[dage.length - 1].i - dage[0].i + 1} ${da ? "dage" : "days"}`;
const naar = (d) => (d.i === 0 ? (da ? "i dag" : "today") : kortDato(d.dato));

function lavWidget(dage) {
  const w = nytWidget();
  const sidste = dage[dage.length - 1];
  if (!sidste || dage.length < 2) besked(w, da ? "Ingen tal fra Energinet lige nu. Widgetten prøver igen." : "No figures from Energinet right now. The widget will try again.");
  else if (familie.startsWith("accessory")) {
    laas(w, { stor: vis(snitAf(dage), FELT), enhed: enhed(FELT), kortEnhed: PRIS ? (da ? "kr. gns." : "DKK avg") : "g CO₂", under: `${da ? "Snit" : "Average"}, ${perioden(dage)}` });
  } else {
    const { b, h } = plads();
    const lille = familie === "small";
    hoved(w, lille ? perioden(dage) : `${perioden(dage)} · ${da ? "snit" : "average"} ${vis(snitAf(dage), FELT)}`);
    w.addSpacer(4);
    stort(w, vis(sidste.snit, FELT), lille ? `${PRIS ? (da ? "kr." : "DKK") : "g"} ${naar(sidste)}` : `${enhed(FELT)} ${da ? "i snit" : "on average"} ${naar(sidste)}`);
    w.addSpacer();
    const rest = h - 15 - 4 - 30 - 4;
    billede(w, kurve(dage, b, rest), b, rest);
  }
  w.refreshAfterDate = new Date(nu + (laes("pause")?.til > nu ? 5 * MINUT : 3 * TIME));
  return w;
}

const dage = serie(await hentDage());
if (config.runsInApp) {
  const l = [];
  if (dage.length) {
    const [top, bund] = [dage.reduce((a, d) => (d.snit > a.snit ? d : a)), dage.reduce((a, d) => (d.snit < a.snit ? d : a))];
    const skriftligt = (d) => `${kortDato(d.dato)}, ${vis(d.snit, FELT)} ${enhed(FELT)}`;
    l.push(`${da ? "Højeste dag" : "Highest day"}: ${skriftligt(top)}. ${da ? "Laveste dag" : "Lowest day"}: ${skriftligt(bund)}.`);
    if (dage.length < ANTAL) l.push(da ? `${dage.length} af ${ANTAL} dage er hentet. Energinet begrænser, hvor hurtigt man må hente, så kør scriptet igen om et par minutter.` : `${dage.length} of ${ANTAL} days are fetched. Energinet limits how fast you may fetch, so run the script again in a few minutes.`);
  } else l.push(da ? "Ingen tal fra Energinet lige nu. Prøv igen om et par minutter." : "No figures from Energinet right now. Try again in a few minutes.");
  l.push(da ? "Linjen er dagens gennemsnit. Båndet går fra dagens laveste til dagens højeste time." : "The line is the day's average. The band runs from the day's lowest to its highest hour.");
  if (PRIS) l.push(`${da ? "Spotpris" : "Spot price"} ${MOMS ? (da ? "inkl. moms" : "incl. VAT") : da ? "uden moms" : "excl. VAT"}${TILLAEG ? (da ? ` og ${tal(TILLAEG, 2)} kr./kWh i fast tillæg` : ` and a fixed DKK ${tal(TILLAEG, 2)}/kWh`) : da ? ", uden transport og afgift" : ", excl. transport and tax"}.`);
  else l.push(da ? "I dag er kun de timer, der er målt." : "Today covers only the hours measured so far.");
  l.push(`${da ? "Kilde" : "Source"}: Energinet, Energi Data Service (CC BY 4.0).`);
  if ((await vindue(`${TITEL} · ${omraade}`, l.join("\n\n"), [da ? "Vis widget" : "Show widget"])) === 0) await lavWidget(dage).presentMedium();
} else {
  Script.setWidget(lavWidget(dage));
}
Script.complete();
