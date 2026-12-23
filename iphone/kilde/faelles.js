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
