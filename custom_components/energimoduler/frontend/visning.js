// Tegner modulerne ud fra det fælles dataformat (docs/dataformat.md).
//
// Alt her er rene funktioner: data ind, HTML ud. Filen kender hverken Home
// Assistant eller Energinet, så den samme visning kan bruges alle steder.

const GROEN = "#16a34a";
const GUL = "#f59e0b";
const ROED = "#dc2626";
const INGEN = "var(--em-svag)";

// Søjlerne går mindst op til denne højde, så dage kan sammenlignes.
const SKALA = { pris: 3, co2: 300 };
const FASTE = { pris: { groen: 1, gul: 1.75 }, co2: { groen: 75, gul: 150 } };
const TIME = 3600000;

export const KILDER = {
  vind: { da: "Vind", en: "Wind", farve: "#16a34a" },
  sol: { da: "Sol", en: "Solar", farve: "#facc15" },
  biomasse: { da: "Biomasse/biogas", en: "Biomass/biogas", farve: "#84cc16" },
  vandkraft: { da: "Vandkraft", en: "Hydro", farve: "#38bdf8" },
  affald: { da: "Affald", en: "Waste", farve: "#a78bfa" },
  fossil: { da: "Fossilt", en: "Fossil", farve: "#d1d5db" },
};

/** Danmarks kommuner i alfabetisk orden: [nummer, navn]. */
export const KOMMUNER = [
  ["165", "Albertslund"], ["201", "Allerød"], ["420", "Assens"], ["151", "Ballerup"], ["530", "Billund"], ["400", "Bornholm"], ["153", "Brøndby"],
  ["810", "Brønderslev"], ["155", "Dragør"], ["240", "Egedal"], ["561", "Esbjerg"], ["563", "Fanø"], ["710", "Favrskov"], ["320", "Faxe"],
  ["210", "Fredensborg"], ["607", "Fredericia"], ["147", "Frederiksberg"], ["813", "Frederikshavn"], ["250", "Frederikssund"], ["190", "Furesø"],
  ["430", "Faaborg-Midtfyn"], ["157", "Gentofte"], ["159", "Gladsaxe"], ["161", "Glostrup"], ["253", "Greve"], ["270", "Gribskov"],
  ["376", "Guldborgsund"], ["510", "Haderslev"], ["260", "Halsnæs"], ["766", "Hedensted"], ["217", "Helsingør"], ["163", "Herlev"],
  ["657", "Herning"], ["219", "Hillerød"], ["860", "Hjørring"], ["316", "Holbæk"], ["661", "Holstebro"], ["615", "Horsens"], ["167", "Hvidovre"],
  ["169", "Høje-Taastrup"], ["223", "Hørsholm"], ["756", "Ikast-Brande"], ["183", "Ishøj"], ["849", "Jammerbugt"], ["326", "Kalundborg"],
  ["440", "Kerteminde"], ["621", "Kolding"], ["101", "København"], ["259", "Køge"], ["482", "Langeland"], ["350", "Lejre"], ["665", "Lemvig"],
  ["360", "Lolland"], ["173", "Lyngby-Taarbæk"], ["825", "Læsø"], ["846", "Mariagerfjord"], ["410", "Middelfart"], ["773", "Morsø"],
  ["707", "Norddjurs"], ["480", "Nordfyns"], ["450", "Nyborg"], ["370", "Næstved"], ["727", "Odder"], ["461", "Odense"], ["306", "Odsherred"],
  ["730", "Randers"], ["840", "Rebild"], ["760", "Ringkøbing-Skjern"], ["329", "Ringsted"], ["265", "Roskilde"], ["230", "Rudersdal"],
  ["175", "Rødovre"], ["741", "Samsø"], ["740", "Silkeborg"], ["746", "Skanderborg"], ["779", "Skive"], ["330", "Slagelse"], ["269", "Solrød"],
  ["340", "Sorø"], ["336", "Stevns"], ["671", "Struer"], ["479", "Svendborg"], ["706", "Syddjurs"], ["540", "Sønderborg"], ["787", "Thisted"],
  ["550", "Tønder"], ["185", "Tårnby"], ["187", "Vallensbæk"], ["573", "Varde"], ["575", "Vejen"], ["630", "Vejle"], ["820", "Vesthimmerland"],
  ["791", "Viborg"], ["390", "Vordingborg"], ["492", "Ærø"], ["580", "Aabenraa"], ["851", "Aalborg"], ["751", "Aarhus"],
];

// --- Tekst og tal ---

export const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`);
const lokal = (s) => (s === "da" ? "da-DK" : "en-GB");
export const tal = (v, sprog, dec = 0, mindst = dec) =>
  v == null ? "-" : v.toLocaleString(lokal(sprog), { minimumFractionDigits: mindst, maximumFractionDigits: dec });
const kr = (v, s) => (s === "da" ? `${tal(v, s, 2)}\u00a0kr.` : `DKK\u00a0${tal(v, s, 2)}`);
const krPrKwh = (v, s) => (s === "da" ? `${tal(v, s, 2)}\u00a0kr./kWh` : `DKK\u00a0${tal(v, s, 2)}/kWh`);
const procent = (v, s, dec = 1) => (s === "da" ? `${tal(v, s, dec, 0)}\u00a0%` : `${tal(v, s, dec, 0)}%`);

const DELE = new Intl.DateTimeFormat("en-CA", {
  timeZone: "Europe/Copenhagen", year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", hourCycle: "h23",
});
/** Dansk dato og time for et tidspunkt: { dato: "2026-12-22", time: "21" }. */
export function dansk(tid) {
  const d = Object.fromEntries(DELE.formatToParts(new Date(tid)).map((p) => [p.type, p.value]));
  return { dato: `${d.year}-${d.month}-${d.day}`, time: d.hour };
}
/** Datoen i dag (0) eller i morgen (1), dansk tid. Regnes i datoer, så sommertid ikke flytter den. */
export function datoFor(nu, dage) {
  const d = new Date(`${dansk(nu).dato}T12:00:00Z`);
  d.setUTCDate(d.getUTCDate() + dage);
  return d.toISOString().slice(0, 10);
}
const klokken = (tid, s) => `${dansk(tid).time}${s === "da" ? "." : ":"}00`;
const dagNavn = (tid, nu, s) => (dansk(tid).dato === datoFor(nu, 0) ? (s === "da" ? "i dag" : "today") : s === "da" ? "i morgen" : "tomorrow");

// --- Beregninger ---

export const timerFor = (data, dag, nu) => (data.timer || []).filter((t) => dansk(t.tid).dato === datoFor(nu, dag));
const timeStart = (nu) => Math.floor(nu / TIME) * TIME;
const fraNu = (data, felt, nu) => (data.timer || []).filter((t) => t[felt] != null && Date.parse(t.tid) >= timeStart(nu));

/** Den laveste time fra nu og frem. */
export const bedsteTime = (data, felt, nu) =>
  fraNu(data, felt, nu).reduce((b, t) => (b == null || t[felt] < b[felt] ? t : b), null);

/** De `antal` timer i træk med lavest gennemsnit fra nu og frem. */
export function bedsteVindue(data, felt, nu, antal = 3) {
  const t = fraNu(data, felt, nu);
  let bedst = null;
  for (let i = 0; i + antal <= t.length; i++) {
    const del = t.slice(i, i + antal);
    if (Date.parse(del[antal - 1].tid) - Date.parse(del[0].tid) !== (antal - 1) * TIME) continue;
    const snit = del.reduce((s, x) => s + x[felt], 0) / antal;
    if (!bedst || snit < bedst.snit) bedst = { fra: del[0].tid, til: new Date(Date.parse(del[antal - 1].tid) + TIME).toISOString(), snit };
  }
  return bedst;
}

/** Søjlernes farve: dagens egne tredjedele eller faste grænser. */
export function farver(vaerdier, felt, faste) {
  const g = FASTE[felt];
  const fast = (v) => (v == null ? INGEN : v <= g.groen ? GROEN : v <= g.gul ? GUL : ROED);
  const v = vaerdier.filter((x) => x != null).sort((a, b) => a - b);
  if (faste || v.length < 3) return fast;
  const k = Math.max(1, Math.floor(v.length / 3));
  const [lav, hoej] = [v[k - 1], v[v.length - k]];
  return (x) => (x == null ? INGEN : lav === hoej ? GUL : x <= lav ? GROEN : x >= hoej ? ROED : GUL);
}

/** Dagen som helhed mod de seneste 30 dage: { niveau, procent } eller null. */
export function dagNiveau(data, felt, dag, nu) {
  const v = timerFor(data, dag, nu).map((t) => t[felt]).filter((x) => x != null);
  const snit = data.snit30?.[felt];
  if (v.length < 12 || !(snit > 0)) return null;
  const p = Math.round((v.reduce((a, b) => a + b, 0) / v.length / snit - 1) * 100);
  const graense = felt === "pris" ? 15 : 20;
  return { niveau: p >= graense ? "hoej" : p <= -graense ? "lav" : "normal", procent: p };
}

// --- Moduler ---

const ramme = (titel, indhold, data, s, vaelger = "") => `
  <section class="em">
    ${titel || vaelger ? `<header>${titel ? `<h2>${esc(titel)}</h2>` : ""}${vaelger}</header>` : ""}
    ${indhold}
    ${data ? kildeLinje(data, s) : ""}
  </section>`;

const kildeLinje = (data, s) => (data.kilde ? `<p class="em-kilde">${s === "da" ? "Kilde" : "Source"}: <a href="${esc(data.kilde.url)}" target="_blank" rel="noreferrer">${esc(data.kilde.navn)}</a> (${esc(data.kilde.licens)})</p>` : "");

const CO2 = "CO₂";
const besked = (tekst) => `<p class="em-tom">${esc(tekst)}</p>`;

function mangler(data, s) {
  const da = s === "da";
  if (!data) return da ? "Henter ..." : "Loading ...";
  if (data.fejl === "ingen_bil") return da ? "Bilen er ikke fundet. Tilføj den under Indstillinger, Enheder og tjenester, Energimoduler." : "The car was not found. Add it under Settings, Devices & services, Energimoduler.";
  const tilfoej = (da2, en2) => (da ? `${da2} under Indstillinger, Enheder og tjenester, Energimoduler.` : `${en2} under Settings, Devices & services, Energimoduler.`);
  if (data.fejl === "ingen_maaler") return tilfoej("Tilføj din elmåler", "Add your electricity meter");
  if (data.fejl === "ingen_oekonomi") return tilfoej("Tilføj bilens økonomi", "Add your car costs");
  if (data.fejl === "ingen_kommune") return da ? "Vælg din kommune i kortets indstillinger." : "Choose your municipality in the card's settings.";
  if (data.fejl === "ikke_sat_op") return da ? "Området er ikke sat op. Tilføj det under Indstillinger, Enheder og tjenester, Energimoduler." : "This area is not set up. Add it under Settings, Devices & services, Energimoduler.";
  if (data.fejl) return da ? "Der er ingen tal fra Energinet lige nu. Vi prøver igen om lidt." : "There are no figures from Energinet right now. We will try again shortly.";
  return null;
}

const foraeldet = (data, nu, s) => {
  if (!data.hentet || nu - Date.parse(data.hentet) < 2 * TIME) return "";
  return `<p class="em-advarsel">${s === "da" ? `Tallene er fra kl. ${klokken(data.hentet, s)}. Energinet svarer ikke lige nu.` : `The figures are from ${klokken(data.hentet, s)}. Energinet is not responding right now.`}</p>`;
};

function prisIndhold(pris, s) {
  const da = s === "da";
  const dele = [pris?.moms ? (da ? "inkl. moms" : "incl. VAT") : da ? "uden moms" : "excl. VAT"];
  dele.push(pris?.tillaeg > 0 ? (da ? `og ${krPrKwh(pris.tillaeg, s)} i fast tillæg` : `and a fixed ${krPrKwh(pris.tillaeg, s)}`) : da ? "uden transport og afgift" : "excl. transport and tax");
  return `${da ? "Spotpris" : "Spot price"} ${dele.join(da && pris?.tillaeg > 0 ? " " : ", ")}.`;
}

const mereKnap = (mere, s, [vis, skjul] = s === "da" ? ["Forklaring ▼", "Skjul forklaring ▲"] : ["Details ▼", "Hide details ▲"]) => `<button type="button" class="em-mere" data-mere="${mere ? "" : "1"}" aria-expanded="${mere}">${mere ? skjul : vis}</button>`;

/** Elpris eller CO₂ time for time. felt: "pris" | "co2". */
function soejler({ data, felt, dag = 0, valgt = null, faste = false, mere = false, sprog: s, nu }) {
  const da = s === "da";
  const pris = felt === "pris";
  const timer = timerFor(data, dag, nu).filter((t) => t[felt] != null);
  if (!timer.length) {
    return besked(dag === 1 && pris ? (da ? "Prisen for i morgen kommer kl. ca. 13." : "Tomorrow's prices arrive at about 13:00.") : da ? "Ingen tal for dagen endnu." : "No figures for this day yet.");
  }
  const farve = farver(timer.map((t) => t[felt]), felt, faste);
  const max = Math.max(SKALA[felt], ...timer.map((t) => t[felt]));
  const start = timeStart(nu);
  const maerker = new Set(Array.from({ length: Math.min(5, timer.length) }, (_, i, n = Math.min(5, timer.length)) => Math.round((i * (timer.length - 1)) / Math.max(n - 1, 1))));
  const vis = (t) => (pris ? krPrKwh(t.pris, s) : `${tal(t.co2, s)} g ${CO2}/kWh`);
  const note = (t) => (pris ? "" : t.co2Kilde === "maalt" ? (da ? " · målt" : " · measured") : da ? " · prognose" : " · forecast");
  const v = timer.find((t) => t.tid === valgt);
  // Uden et valg vises timen nu, eller dagens snit, når det er i morgen.
  const nuTime = dag === 0 && timer.find((t) => Date.parse(t.tid) === start);
  const snit = timer.reduce((a, t) => a + t[felt], 0) / timer.length;
  const info = v
    ? `<strong>${esc(vis(v))}</strong> ${da ? "kl." : "at"} ${klokken(v.tid, s)}${note(v)}`
    : nuTime
      ? `<strong>${esc(vis({ ...nuTime, co2: data.co2Nu ?? nuTime.co2 }))}</strong> ${da ? "nu" : "now"}`
      : `<strong>${esc(vis({ pris: snit, co2: snit }))}</strong> ${da ? "i snit" : "on average"}`;
  const g = FASTE[felt];
  const noegle = faste
    ? pris
      ? da ? `Grøn til og med ${krPrKwh(g.groen, s)}, gul til ${kr(g.gul, s)}, rød over.` : `Green up to ${krPrKwh(g.groen, s)}, yellow up to ${kr(g.gul, s)}, red above.`
      : da ? `Grøn til og med ${g.groen} g ${CO2}/kWh, gul til ${g.gul} g, rød over.` : `Green up to ${g.groen} g ${CO2}/kWh, yellow up to ${g.gul} g, red above.`
    : pris
      ? da ? "Grøn: dagens billigste tredjedel af timerne. Rød: den dyreste tredjedel." : "Green: the cheapest third of the day's hours. Red: the most expensive third."
      : da ? `Grøn: dagens grønneste tredjedel af timerne. Rød: den tredjedel med mest ${CO2}.` : `Green: the greenest third of the day's hours. Red: the third with the most ${CO2}.`;

  return `
    <div class="em-info" aria-live="polite">${info}</div>
    <div class="em-graf">${timer.map((t, i) => {
      const ms = Date.parse(t.tid);
      const erNu = ms === start;
      return `<button type="button" data-tid="${esc(t.tid)}" class="em-soejle${ms < start ? " em-gaaet" : ""}${t.tid === valgt ? " em-valgt" : ""}" aria-pressed="${t.tid === valgt}" aria-label="${esc(`${da ? "Kl." : "At"} ${klokken(t.tid, s)}: ${vis(t)}${note(t)}`)}">
        ${erNu ? `<span class="em-nu">${da ? "Nu" : "Now"}</span>` : ""}<span class="em-fyld" style="height:${Math.max(3, (Math.max(0, t[felt]) / max) * 100).toFixed(1)}%;background:${farve(t[felt])}"></span>
        ${maerker.has(i) ? `<span class="em-akse">${klokken(t.tid, s)}</span>` : ""}</button>`;
    }).join("")}</div>
    ${mereKnap(mere, s)}
    ${mere ? `<p class="em-note">${noegle} <button type="button" class="em-link" data-faste="${faste ? "" : "1"}">${faste ? (da ? "Brug dagens egne farver" : "Use the day's own colours") : da ? "Brug faste grænser" : "Use fixed thresholds"}</button></p>
    ${niveauLinje(data, felt, dag, nu, s)}
    ${vindueLinje(data, felt, nu, s)}
    ${pris ? `<p class="em-note">${prisIndhold(data.pris, s)}</p>` : ""}
    ${kildeLinje(data, s)}` : ""}`;
}

function niveauLinje(data, felt, dag, nu, s) {
  const n = dagNiveau(data, felt, dag, nu);
  if (!n) return "";
  const da = s === "da";
  const ord = felt === "pris"
    ? { hoej: da ? "dyr" : "expensive", lav: da ? "billig" : "cheap", normal: da ? "normal" : "normal" }
    : { hoej: da ? `høj ${CO2}-udledning` : `high ${CO2} emissions`, lav: da ? `lav ${CO2}-udledning` : `low ${CO2} emissions`, normal: da ? `normal ${CO2}-udledning` : `normal ${CO2} emissions` };
  const forskel = n.procent === 0
    ? da ? "som snittet for de seneste 30 dage" : "the same as the 30-day average"
    : da
      ? `${procent(Math.abs(n.procent), s, 0)} ${n.procent < 0 ? "under" : "over"} snittet for de seneste 30 dage`
      : `${procent(Math.abs(n.procent), s, 0)} ${n.procent < 0 ? "below" : "above"} the 30-day average`;
  return `<p class="em-linje">${da ? "Dagen som helhed" : "The day as a whole"}: ${ord[n.niveau]}, ${forskel}.</p>`;
}

function vindueLinje(data, felt, nu, s) {
  const v = bedsteVindue(data, felt, nu);
  if (!v) return "";
  const da = s === "da";
  const navn = felt === "pris" ? (da ? "Billigste 3 timer i træk" : "Cheapest 3 hours in a row") : da ? "Grønneste 3 timer i træk" : "Greenest 3 hours in a row";
  const hvornaar = `${dagNavn(v.fra, nu, s)} ${da ? "kl." : "at"} ${dansk(v.fra).time}–${dansk(v.til).time}`;
  return `<p class="em-bund">${navn}: <strong>${hvornaar}</strong> · ${felt === "pris" ? krPrKwh(v.snit, s) : `${tal(v.snit, s)} g`}</p>`;
}

function dagVaelger(dag, s) {
  const da = s === "da";
  return `<div class="em-faner" role="group" aria-label="${da ? "Dag" : "Day"}">${[[0, da ? "I dag" : "Today"], [1, da ? "I morgen" : "Tomorrow"]].map(([d, n]) => `<button type="button" data-dag="${d}" aria-pressed="${d === dag}">${n}</button>`).join("")}</div>`;
}

export function donut(kilder, midt, label, s) {
  const r = 52;
  const o = 2 * Math.PI * r;
  const sum = kilder.reduce((a, k) => a + k.andel, 0) || 1;
  let foer = 0;
  const buer = kilder.map((k) => {
    const l = (k.andel / sum) * o;
    const bue = `<circle cx="60" cy="60" r="${r}" fill="none" stroke="${KILDER[k.kilde]?.farve || INGEN}" stroke-width="14" stroke-dasharray="${l.toFixed(2)} ${(o - l).toFixed(2)}" stroke-dashoffset="${(-foer).toFixed(2)}" transform="rotate(-90 60 60)"/>`;
    foer += l;
    return bue;
  }).join("");
  return `<div class="em-donut"><svg viewBox="0 0 120 120" aria-hidden="true">${buer}</svg><div><strong>${procent(midt, s)}</strong><span>${label}</span></div></div>`;
}

const mixTimer = (data, s) => `${s === "da" ? "kl. " : ""}${dansk(data.mix.tid).time}–${dansk(Date.parse(data.mix.tid) + TIME).time}`;

function mix(data, s) {
  const da = s === "da";
  if (!data.mix) return besked(da ? "Produktionen er ikke opgjort endnu." : "Production figures are not ready yet.");
  return `<div class="em-mix">
    ${donut(data.mix.kilder, data.mix.vedvarende, da ? "vedvarende" : "renewable", s)}
    <ul class="em-liste">${data.mix.kilder.map((k) => `<li><i style="background:${KILDER[k.kilde]?.farve || INGEN}"></i><span>${KILDER[k.kilde]?.[s] || esc(k.kilde)}</span><b>${procent(k.andel, s)}</b></li>`).join("")}</ul></div>`;
}

function noegletal(data, nu, s) {
  const da = s === "da";
  const [b, g] = [bedsteTime(data, "pris", nu), bedsteTime(data, "co2", nu)];
  const co2 = data.co2Nu ?? (data.timer || []).find((t) => Date.parse(t.tid) === timeStart(nu))?.co2;
  const felt = (navn, v, under) => `<div><span>${navn}</span><strong>${v}</strong><em>${under}</em></div>`;
  return `<div class="em-tal">
      ${felt(da ? "Billigste time" : "Cheapest hour", b ? kr(b.pris, s) : "-", b ? `${dagNavn(b.tid, nu, s)} ${da ? "kl." : "at"} ${klokken(b.tid, s)}` : "")}
      ${felt(da ? "Vedvarende" : "Renewable", data.mix ? procent(data.mix.vedvarende, s) : "-", da ? "af produktionen" : "of production")}
      ${felt(`${CO2} ${da ? "lige nu" : "right now"}`, co2 != null ? `${tal(co2, s)} g` : "-", da ? "pr. kWh" : "per kWh")}
      ${felt(da ? "Grønneste time" : "Greenest hour", g ? klokken(g.tid, s) : "-", g ? `${dagNavn(g.tid, nu, s)} · ${tal(g.co2, s)} g` : "")}
    </div>`;
}

/** Elnettet lige nu: mix og nøgletal. Noterne står under forklaringen som på de andre kort. */
function elnet(data, { visMix, visTal, mere, sprog: s, nu }) {
  const da = s === "da";
  const noter = [
    data.mix && (visMix || visTal) && (da ? `Produktionen er opgjort for ${mixTimer(data, s)}. Affald tæller ikke som vedvarende.` : `Production is for ${mixTimer(data, s)}. Waste does not count as renewable.`),
    visTal && prisIndhold(data.pris, s),
  ].filter(Boolean);
  return `${visMix ? mix(data, s) : ""}${visTal ? noegletal(data, nu, s) : ""}
    ${mereKnap(mere, s)}
    ${mere ? noter.map((n) => `<p class="em-note">${n}</p>`).join("") + kildeLinje(data, s) : ""}`;
}

// --- Bilen ---

const KG = `kg ${CO2}`;
const beloeb = (v, s) => (s === "da" ? `${tal(v, s, 0)}\u00a0kr.` : `DKK\u00a0${tal(v, s, 0)}`);
const DATO = {};
const datoTekst = (tid, s, valg) => (DATO[s + JSON.stringify(valg)] ||= new Intl.DateTimeFormat(lokal(s), { timeZone: "Europe/Copenhagen", ...valg })).format(new Date(tid));
const klok = (tid, s) => datoTekst(tid, s, { hour: "2-digit", minute: "2-digit" });
const STED = { hjemme: { da: "Hjemme", en: "Home", farve: GROEN }, ude: { da: "Ude", en: "Away", farve: GUL }, ukendt: { da: "Ukendt sted", en: "Unknown place", farve: INGEN } };
const ladningerOrd = (n, s) => (s === "da" ? (n === 1 ? "ladning" : "ladninger") : n === 1 ? "charge" : "charges");

const ingenLadninger = (data, s) => besked(s === "da"
  ? `Ingen ladninger endnu. Loggen begyndte ${datoTekst(data.siden, s, { day: "numeric", month: "long" })} og fyldes, når bilen lader.`
  : `No charges yet. The log started on ${datoTekst(data.siden, s, { day: "numeric", month: "long" })} and fills up when the car charges.`);

function ladningRaekke(l, data, s) {
  const da = s === "da";
  const under = [data.stedKendt && STED[l.sted][s], l.kr != null && kr(l.kr, s), l.co2Kg != null && `${tal(l.co2Kg, s, 1)} ${KG}`].filter(Boolean).join(" · ");
  return `<li><div><strong>${esc(datoTekst(l.start, s, { weekday: "short", day: "numeric", month: "short" }))}</strong><span>${klok(l.start, s)}–${l.igang ? ` <b>${da ? "Lader nu" : "Charging now"}</b>` : klok(l.slut, s)}</span></div>
    <div class="em-hoejre"><strong>${tal(l.kwh, s, 1)} kWh</strong>${under ? `<span>${esc(under)}</span>` : ""}</div></li>`;
}

/** Månedens ladninger og de seneste. */
function ladninger(data, { mere, sprog: s }) {
  const da = s === "da";
  if (!data.ladninger.length) return ingenLadninger(data, s);
  const m = data.maaned;
  const felt = (navn, v, under) => `<div><span>${navn}</span><strong>${v}</strong><em>${under}</em></div>`;
  const delvis = (x) => x.sum != null && x.kwh < m.kwh - 0.05;
  const noter = [
    data.fastpris != null
      ? da ? `Prisen er regnet med din faste pris på ${krPrKwh(data.fastpris, s)}.` : `The cost uses your fixed price of ${krPrKwh(data.fastpris, s)}.`
      : da ? `Prisen er regnet time for time. ${prisIndhold(data.pris, s)}` : `The cost is calculated hour by hour. ${prisIndhold(data.pris, s)}`,
    data.stedKendt && (da ? "Ladninger ude har ingen pris, fordi ladestanderen bestemmer den." : "Charges away from home have no cost, because the charging operator sets the price."),
    delvis(m.kr) && (da ? `Månedens pris dækker ${tal(m.kr.kwh, s)} af ${tal(m.kwh, s)} kWh.` : `This month's cost covers ${tal(m.kr.kwh, s)} of ${tal(m.kwh, s)} kWh.`),
    delvis(m.co2Kg) && (da ? `Månedens ${CO2} dækker ${tal(m.co2Kg.kwh, s)} af ${tal(m.kwh, s)} kWh.` : `This month's ${CO2} covers ${tal(m.co2Kg.kwh, s)} of ${tal(m.kwh, s)} kWh.`),
    da ? `${CO2} er regnet ud fra elnettet i de timer, bilen ladede.` : `${CO2} is based on the power grid in the hours the car charged.`,
  ].filter(Boolean);
  return `<div class="em-tal">
      ${felt(da ? "Ladninger" : "Charges", m.antal, da ? "denne måned" : "this month")}
      ${felt(da ? "Ladet" : "Charged", `${tal(m.kwh, s)} kWh`, m.antal ? `${tal(m.kwh / m.antal, s)} kWh ${da ? "i snit" : "on average"}` : "")}
      ${felt(da ? "Pris" : "Cost", m.kr.sum != null ? beloeb(m.kr.sum, s) : "-", m.kr.kwh > 0 ? krPrKwh(m.kr.sum / m.kr.kwh, s) : "")}
      ${felt(CO2, m.co2Kg.sum != null ? `${tal(m.co2Kg.sum, s, 1)} kg` : "-", m.co2Kg.kwh > 0 ? `${tal((m.co2Kg.sum / m.co2Kg.kwh) * 1000, s)} g/kWh` : "")}
    </div>
    <ul class="em-log">${data.ladninger.slice(0, mere ? 20 : 3).map((l) => ladningRaekke(l, data, s)).join("")}</ul>
    ${mereKnap(mere, s, data.ladninger.length > 3 ? (da ? ["Vis flere ▼", "Vis færre ▲"] : ["Show more ▼", "Show fewer ▲"]) : undefined)}
    ${mere ? noter.map((n) => `<p class="em-note">${n}</p>`).join("") + kildeLinje(data, s) : ""}`;
}

/** Årets ladninger fordelt på hjemme og ude. */
function hjemmeUde(data, { mere, sprog: s }) {
  const da = s === "da";
  const a = data.aar;
  const kendt = a.hjemme.antal + a.ude.antal;
  if (!data.stedKendt) return besked(da ? "Bilen har ingen sensor for stedet. Vælg en under Indstillinger, Enheder og tjenester, Energimoduler." : "The car has no location sensor. Choose one under Settings, Devices & services, Energimoduler.");
  if (!kendt && !a.ukendt.antal) return ingenLadninger(data, s);
  if (!kendt) return besked(da ? `Vi kender ikke stedet for årets ${a.ukendt.antal} ${ladningerOrd(a.ukendt.antal, s)} endnu.` : `The place of this year's ${a.ukendt.antal} ${ladningerOrd(a.ukendt.antal, s)} is not known yet.`);
  const hjem = Math.round((a.hjemme.antal / kendt) * 100);
  const ude = hjem < 50;
  const kwh = a.hjemme.kwh + a.ude.kwh;
  const andelKwh = kwh > 0 ? ((ude ? a.ude.kwh : a.hjemme.kwh) / kwh) * 100 : null;
  return `<div class="em-info"><strong>${procent(ude ? 100 - hjem : hjem, s, 0)}</strong> ${ude ? (da ? `af ladningerne i ${a.aar} var ude` : `of charges in ${a.aar} were away`) : da ? `af ladningerne i ${a.aar} var hjemme` : `of charges in ${a.aar} were at home`}</div>
    <div class="em-bjaelke" role="img" aria-label="${da ? `${hjem} % hjemme, ${100 - hjem} % ude` : `${hjem}% at home, ${100 - hjem}% away`}"><i style="width:${hjem}%;background:${GROEN}"></i><i style="width:${100 - hjem}%;background:${GUL}"></i></div>
    <ul class="em-liste">${["hjemme", "ude", "ukendt"].filter((k) => k !== "ukendt" || a.ukendt.antal).map((k) => `<li><i style="background:${STED[k].farve}"></i><span>${STED[k][s]}</span><b>${a[k].antal} ${ladningerOrd(a[k].antal, s)} · ${tal(a[k].kwh, s)} kWh</b></li>`).join("")}</ul>
    ${mereKnap(mere, s)}
    ${mere ? [
      andelKwh != null && (da ? `Målt i kWh er ${procent(andelKwh, s, 0)} ladet ${ude ? "ude" : "hjemme"}.` : `Measured in kWh, ${procent(andelKwh, s, 0)} was charged ${ude ? "away" : "at home"}.`),
      a.ukendt.antal && (da ? "Ladninger med ukendt sted er ikke med i procenten." : "Charges with an unknown place are not included in the percentage."),
      datoTekst(data.siden, s, { year: "numeric" }) === String(a.aar) && (da ? `Loggen begyndte ${datoTekst(data.siden, s, { day: "numeric", month: "long" })}.` : `The log started on ${datoTekst(data.siden, s, { day: "numeric", month: "long" })}.`),
    ].filter(Boolean).map((n) => `<p class="em-note">${n}</p>`).join("") : ""}`;
}

// --- Husstand og bil ---

const HUS = "#3b82f6";
const BILFARVE = GROEN;
const flise = (navn, v, under = "") => `<div><span>${navn}</span><strong>${v}</strong><em>${under}</em></div>`;
const noteliste = (noter) => noter.filter(Boolean).map((n) => `<p class="em-note">${n}</p>`).join("");
const maanedTekst = (m, s, valg = { month: "long", year: "numeric" }) => datoTekst(`${m}-15T12:00:00Z`, s, valg);
const dagTekst = (d, s) => datoTekst(`${d}T12:00:00Z`, s, { day: "numeric", month: "short" });

const farveNoegle = (punkter) => `<p class="em-noegle">${punkter.map(([farve, navn]) => `<span><i style="background:${farve}"></i>${navn}</span>`).join("")}</p>`;

/** Stablede søjler. raekker: [{ id, akse, label, dele: [[værdi, farve]] }], nederste del først. */
function stabler(raekker, valgt) {
  const sum = (r) => r.dele.reduce((a, [v]) => a + v, 0);
  const max = Math.max(...raekker.map(sum)) || 1;
  return `<div class="em-graf">${raekker.map((r) => `<button type="button" data-tid="${esc(r.id)}" class="em-soejle${r.id === valgt ? " em-valgt" : ""}" aria-pressed="${r.id === valgt}" aria-label="${esc(r.label)}">
      <span class="em-stak" style="height:${((sum(r) / max) * 100).toFixed(1)}%">${r.dele.slice().reverse().filter(([v]) => v > 0).map(([v, farve]) => `<i style="flex:${v.toFixed(3)} 0 0;background:${farve}"></i>`).join("")}</span>
      ${r.akse ? `<span class="em-akse">${esc(r.akse)}</span>` : ""}</button>`).join("")}</div>`;
}
// Sidste måned har altid en etiket, og derfra hver anden, når der er mange.
const maanedAkse = (alle, i, s) => ((alle.length - 1 - i) % (alle.length > 6 ? 2 : 1) ? "" : maanedTekst(alle[i].maaned, s, { month: "short" }).replace(".", ""));

/** Husstandens elforbrug: den valgte måned og et år i søjler. */
function husstand(data, { mere, valgt, sprog: s }) {
  const da = s === "da";
  const alle = data.maaneder;
  if (!alle.some((m) => m.kwh > 0)) return besked(da ? "Intet forbrug endnu. Tallene kommer, når elmåleren tæller." : "No use yet. The figures appear when the meter counts.");
  const m = alle.find((x) => x.maaned === valgt) || alle.at(-1);
  const harBil = alle.some((x) => x.bilKwh > 0);
  const delvis = (x) => x.sum != null && x.kwh < m.kwh * 0.99 - 0.05;
  const navn = maanedTekst(m.maaned, s);
  return `<div class="em-tal">
      ${flise(da ? "Forbrug" : "Use", `${tal(m.kwh, s)} kWh`, da ? "hele husstanden" : "whole household")}
      ${flise(da ? "Pris" : "Cost", m.kr.sum != null ? beloeb(m.kr.sum, s) : "-", m.kr.kwh > 0 ? krPrKwh(m.kr.sum / m.kr.kwh, s) : "")}
      ${flise(CO2, m.co2Kg.sum != null ? `${tal(m.co2Kg.sum, s, 1)} kg` : "-", m.co2Kg.kwh > 0 ? `${tal((m.co2Kg.sum / m.co2Kg.kwh) * 1000, s)} g/kWh` : "")}
      ${harBil ? flise(da ? "Bilen hjemme" : "Car at home", m.bilKwh != null && m.kwh > 0 ? procent((m.bilKwh / m.kwh) * 100, s, 0) : "-", m.bilKwh != null ? `${tal(m.bilKwh, s)} kWh` : "") : ""}
    </div>
    ${stabler(alle.map((x, i) => ({
      id: x.maaned, akse: maanedAkse(alle, i, s), dele: [[x.kwh - (x.bilKwh ?? 0), HUS], [x.bilKwh ?? 0, BILFARVE]],
      label: `${maanedTekst(x.maaned, s)}: ${tal(x.kwh, s)} kWh`,
    })), valgt)}
    ${harBil ? farveNoegle([[HUS, da ? "Huset" : "House"], [BILFARVE, da ? "Bilen hjemme" : "Car at home"]]) : ""}
    ${mereKnap(mere, s)}
    ${mere ? noteliste([
      data.fastpris != null
        ? da ? `Prisen er regnet med din faste pris på ${krPrKwh(data.fastpris, s)}.` : `The cost uses your fixed price of ${krPrKwh(data.fastpris, s)}.`
        : da ? `Prisen er regnet time for time. ${prisIndhold(data.pris, s)}` : `The cost is calculated hour by hour. ${prisIndhold(data.pris, s)}`,
      delvis(m.kr) && (da ? `Prisen for ${navn} dækker ${tal(m.kr.kwh, s)} af ${tal(m.kwh, s)} kWh.` : `The cost for ${navn} covers ${tal(m.kr.kwh, s)} of ${tal(m.kwh, s)} kWh.`),
      delvis(m.co2Kg) && (da ? `${CO2} for ${navn} dækker ${tal(m.co2Kg.kwh, s)} af ${tal(m.kwh, s)} kWh.` : `${CO2} for ${navn} covers ${tal(m.co2Kg.kwh, s)} of ${tal(m.kwh, s)} kWh.`),
      da ? `Pris og ${CO2} er talt fra ${datoTekst(data.siden, s, { day: "numeric", month: "long", year: "numeric" })}.` : `Cost and ${CO2} have been counted since ${datoTekst(data.siden, s, { day: "numeric", month: "long", year: "numeric" })}.`,
      harBil && data.bilSiden && (da ? `Bilen er talt fra ${datoTekst(data.bilSiden, s, { day: "numeric", month: "long", year: "numeric" })}. Før det er dens strøm en del af huset.` : `The car has been counted since ${datoTekst(data.bilSiden, s, { day: "numeric", month: "long", year: "numeric" })}. Before that, its power is part of the house.`),
    ]) + kildeLinje(data, s) : ""}`;
}

/** CO₂ fra husstanden og bilen måned for måned, og de måneder, der fylder mest. */
function aftryk(data, { mere, valgt, sprog: s }) {
  const da = s === "da";
  const kendt = data.maaneder.filter((m) => m.aftryk).map((m) => ({ ...m, kg: (m.aftryk.husKg ?? 0) + (m.aftryk.bilKg ?? 0) }));
  if (!kendt.length) return besked(da ? `Intet ${CO2} endnu. Det tælles time for time fra nu af.` : `No ${CO2} yet. It is counted hour by hour from now on.`);
  // Kun måneder, hvor alt er talt, kan være den største.
  const top = kendt.filter((m) => m.aftryk.helt).sort((a, b) => b.kg - a.kg);
  const v = kendt.find((m) => m.maaned === valgt);
  const m = v || top[0] || kendt.at(-1);
  const delvise = kendt.filter((x) => !x.aftryk.helt && !(data.harMaaler && x.aftryk.husKg == null));
  const [harHus, harBil] = [kendt.some((x) => x.aftryk.husKg != null), kendt.some((x) => x.aftryk.bilKg != null)];
  const info = v ? maanedTekst(m.maaned, s) : top.length > 1 ? `${da ? "størst i" : "highest in"} ${maanedTekst(m.maaned, s)}` : `${da ? "i" : "in"} ${maanedTekst(m.maaned, s)}`;
  return `<div class="em-info" aria-live="polite"><strong>${tal(m.kg, s, 1)} ${KG}</strong> ${info}</div>
    ${stabler(kendt.map((x, i) => ({
      id: x.maaned, akse: maanedAkse(kendt, i, s), dele: [[x.aftryk.husKg ?? 0, HUS], [x.aftryk.bilKg ?? 0, BILFARVE]],
      label: `${maanedTekst(x.maaned, s)}: ${tal(x.kg, s, 1)} ${KG}`,
    })), valgt)}
    ${farveNoegle([harHus && [HUS, da ? "Husstanden" : "Household"], harBil && [BILFARVE, da ? "Bilen" : "The car"]].filter(Boolean))}
    ${mereKnap(mere, s)}
    ${mere ? `${top.length > 1 ? `<h3>${da ? "Størst aftryk" : "Biggest footprint"}</h3>` : ""}<ul class="em-log">${(top.length > 1 ? top : []).slice(0, 3).map((x) => `<li><div><strong>${maanedTekst(x.maaned, s)}</strong></div><div class="em-hoejre"><strong>${tal(x.kg, s, 1)} kg</strong><span>${[x.aftryk.husKg != null && `${da ? "Hus" : "House"} ${tal(x.aftryk.husKg, s, 1)}`, x.aftryk.bilKg != null && `${da ? "Bil" : "Car"} ${tal(x.aftryk.bilKg, s, 1)}`].filter(Boolean).join(" · ")}</span></div></li>`).join("")}</ul>` + noteliste([
      da ? `${CO2} er regnet ud fra elnettet i de timer, strømmen blev brugt.` : `${CO2} is based on the power grid in the hours the power was used.`,
      harHus && harBil && (da ? "Det, bilen lader hjemme, er trukket fra husstanden, så det kun tæller én gang." : "What the car charges at home is taken out of the household, so it only counts once."),
      harHus && harBil && kendt.some((x) => x.aftryk.husKg == null) && (da ? `Husstandens ${CO2} er talt fra ${datoTekst(data.siden, s, { day: "numeric", month: "long", year: "numeric" })}. Før det viser søjlerne kun bilen.` : `The household's ${CO2} has been counted since ${datoTekst(data.siden, s, { day: "numeric", month: "long", year: "numeric" })}. Before that, the bars only show the car.`),
      delvise.length > 0 && (da ? `${CO2} mangler for en del af forbruget i ${delvise.map((x) => maanedTekst(x.maaned, s)).join(", ")}, så det rigtige tal er højere.` : `${CO2} is missing for part of the use in ${delvise.map((x) => maanedTekst(x.maaned, s)).join(", ")}, so the true figure is higher.`),
    ]) + kildeLinje(data, s) : ""}`;
}

const GRUPPE = {
  anskaffelse: { da: "Køb og finansiering", en: "Purchase and financing", farve: HUS },
  drift: { da: "Drift", en: "Running costs", farve: GROEN },
  vedligehold: { da: "Vedligeholdelse", en: "Maintenance", farve: GUL },
  forsikring: { da: "Forsikring", en: "Insurance", farve: "#a78bfa" },
};
const POST = {
  vaerditab: ["Værditab", "Loss of value"], finansiering_kr: ["Renter og gebyrer", "Interest and fees"], ejerafgift: ["Ejerafgift", "Ownership tax"],
  stroem: ["Strøm", "Electricity"], braendstof: ["Brændstof", "Fuel"], ladeabonnement: ["Ladeabonnement", "Charging subscription"], ladegebyrer: ["Ladning ude", "Charging away"],
  broafgift: ["Bro og vej", "Bridge and road tolls"], parkering: ["Parkering", "Parking"], service: ["Service", "Service"], reparationer: ["Reparationer", "Repairs"],
  daek: ["Dæk", "Tyres"], syn: ["Syn", "Inspection"], bilpleje: ["Bilpleje", "Car care"], forsikring: ["Forsikring", "Insurance"], vejhjaelp: ["Vejhjælp", "Roadside assistance"],
};

/** Hvad bilen koster om måneden ud fra ejerens egne tal. */
function oekonomi(data, { mere, sprog: s }) {
  const da = s === "da";
  if (!data.udfyldt) return besked(da ? "Der er ingen tal endnu. Skriv dem under Indstillinger, Enheder og tjenester, Energimoduler." : "There are no figures yet. Enter them under Settings, Devices & services, Energimoduler.");
  const grupper = data.grupper.filter((g) => g.poster.length);
  const postNavn = (p) => (p === "finansiering_kr" && data.leasing ? (da ? "Leasingydelse" : "Lease payment") : POST[p]?.[da ? 0 : 1] ?? esc(p));
  const el = data.maaltStroem;
  return `<div class="em-info"><strong>${beloeb(data.prMaaned, s)}</strong> ${da ? "om måneden" : "a month"}</div>
    <div class="em-bjaelke" aria-hidden="true">${grupper.map((g) => `<i style="flex:${g.kr} 0 0;background:${GRUPPE[g.gruppe].farve}"></i>`).join("")}</div>
    <ul class="em-liste">${grupper.map((g) => `<li><i style="background:${GRUPPE[g.gruppe].farve}"></i><span>${GRUPPE[g.gruppe][s]}</span><b>${beloeb(g.kr, s)}</b></li>${mere ? g.poster.map((p) => `<li class="em-under"><span>${postNavn(p.post)}</span><b>${beloeb(p.kr, s)}</b></li>`).join("") : ""}`).join("")}</ul>
    <p class="em-bund">${da ? "Om året" : "A year"}: <strong>${beloeb(data.prAar, s)}</strong>${data.prKm != null ? ` · ${da ? "pr. km" : "per km"}: <strong>${kr(data.prKm, s)}</strong>` : ""}</p>
    ${mereKnap(mere, s, da ? ["Vis posterne ▼", "Skjul posterne ▲"] : ["Show the items ▼", "Hide the items ▲"])}
    ${mere ? noteliste([
      da ? "Alt er dine egne tal, regnet om til en måned. Tomme felter tæller ikke med." : "These are your own figures, converted to one month. Empty fields are not counted.",
      el && (da ? `Strømmen er bilens ladelog for ${maanedTekst(el.maaned, s)}: ${tal(el.kwh, s)} kWh.` : `Electricity is the car's charge log for ${maanedTekst(el.maaned, s)}: ${tal(el.kwh, s)} kWh.`),
      el?.kwhUdenPris > 0 && (da ? `${tal(el.kwhUdenPris, s)} kWh af dem har ingen pris, fx ladninger ude.` : `${tal(el.kwhUdenPris, s)} kWh of them have no price, e.g. charges away from home.`),
      data.harBil && !el && !grupper.some((g) => g.poster.some((p) => p.post === "stroem")) && (da ? "Strømmen kommer med, når ladeloggen har en hel måned med pris." : "Electricity is included once the charge log has a full month with a price."),
      data.prKm != null && (da ? `Prisen pr. km er regnet med ${tal(data.kmAar, s)} km om året.` : `The cost per km uses ${tal(data.kmAar, s)} km a year.`),
    ]) : ""}`;
}

// --- Kommunen og Danmark ---

const kommuneNavn = (nr) => KOMMUNER.find(([n]) => n === nr)?.[1] || nr;
const mio = (kwh, s) => (kwh >= 1e6 ? `${tal(kwh / 1e6, s, 1)} ${s === "da" ? "mio." : "million"} kWh` : `${tal(kwh, s)} kWh`);
const FORSINKELSE = { da: "Energinet opgør tallene 9-15 dage efter.", en: "Energinet settles the figures 9-15 days later." };

/** Hvor meget af kommunens forbrug dens egen vedvarende energi dækker. */
function kommune(data, { mere, valgt, sprog: s }) {
  const da = s === "da";
  const navn = esc(kommuneNavn(data.kommune));
  const v = data.dage.find((d) => d.dato === valgt);
  const vis = (x) => procent(x, s, x < 10 ? 1 : 0);
  const sidst = data.dage.length - 1;
  const max = Math.max(1, ...data.dage.map((d) => d.andel));
  return `<div class="em-info em-lang" aria-live="polite"><strong>${vis(v ? v.andel : data.andel)}</strong> ${v
      ? `${dagTekst(v.dato, s)}`
      : da ? `af strømmen i ${navn} kom fra kommunens egen vind, sol og anden vedvarende energi` : `of the power used in ${navn} came from the municipality's own wind, solar and other renewables`}</div>
    <div class="em-graf em-lav">${data.dage.map((d, i) => `<button type="button" data-tid="${d.dato}" class="em-soejle${d.dato === valgt ? " em-valgt" : ""}" aria-pressed="${d.dato === valgt}" aria-label="${esc(`${dagTekst(d.dato, s)}: ${vis(d.andel)}`)}"><span class="em-fyld" style="height:${Math.max(2, (d.andel / max) * 100).toFixed(1)}%;background:${GROEN}"></span>${i === 0 || i === sidst ? `<span class="em-akse">${dagTekst(d.dato, s)}</span>` : ""}</button>`).join("")}</div>
    ${mereKnap(mere, s)}
    ${mere ? noteliste([
      da ? `Den højeste søjle er ${vis(max)}. ${navn} bruger ${mio(data.kwhPrDag, s)} om dagen i snit.` : `The highest bar is ${vis(max)}. ${navn} uses ${mio(data.kwhPrDag, s)} a day on average.`,
      da ? "Tallet regnes time for time. Overskud fra en blæsende time tæller ikke med i de andre timer." : "The figure is calculated hour by hour. A surplus from a windy hour does not count towards other hours.",
      FORSINKELSE[s],
    ]) + kildeLinje(data, s) : ""}`;
}

const FORBRUGER = {
  Erhverv: { da: "Erhverv", en: "Businesses", farve: HUS },
  Privat: { da: "Private hjem", en: "Homes", farve: GROEN },
  "Offentlig forvaltning, undervisning og sundhed": { da: "Det offentlige", en: "Public sector", farve: GUL },
};
const OVERSAT = {
  "Region Hovedstaden": "Capital Region", "Region Sjælland": "Zealand", "Region Syddanmark": "Southern Denmark", "Region Midtjylland": "Central Jutland", "Region Nordjylland": "North Jutland",
  "Parcel- og rækkehuse": "Houses", Etageejendom: "Flats", Fritidshuse: "Holiday homes", Andet: "Other",
};
const landNavn = (n, s) => esc(s === "da" ? n.replace(/^Region /, "").replace("Etageejendom", "Lejligheder") : OVERSAT[n] || n);

/** Danmarks elforbrug i den seneste uge, Energinet har opgjort. */
function danmark(data, { mere, sprog: s }) {
  const da = s === "da";
  const raekker = (titel, r) => (r.length ? `<h3>${titel}</h3><ul class="em-liste">${r.map((x) => `<li><span>${landNavn(x.navn, s)}</span><b>${procent(x.andel, s, 0)}</b></li>`).join("")}</ul>` : "");
  return `<div class="em-info"><strong>${mio(data.kwhPrDag, s)}</strong> ${da ? "om dagen i snit" : "a day on average"}</div>
    <div class="em-bjaelke" aria-hidden="true">${data.forbrugere.map((x) => `<i style="flex:${x.kwh} 0 0;background:${FORBRUGER[x.navn]?.farve || INGEN}"></i>`).join("")}</div>
    <ul class="em-liste">${data.forbrugere.map((x) => `<li><i style="background:${FORBRUGER[x.navn]?.farve || INGEN}"></i><span>${FORBRUGER[x.navn]?.[s] || esc(x.navn)}</span><b>${procent(x.andel, s, 0)}</b></li>`).join("")}</ul>
    ${mereKnap(mere, s, da ? ["Regioner og boliger ▼", "Vis mindre ▲"] : ["Regions and homes ▼", "Show less ▲"])}
    ${mere ? raekker(da ? "Regioner" : "Regions", data.regioner) + raekker(da ? "Private hjem" : "Homes", data.boliger) + noteliste([
      data.elvarme != null && (da ? `Boliger med elvarme eller varmepumpe bruger ${procent(data.elvarme, s, 0)} af hjemmenes strøm.` : `Homes with electric heating or a heat pump use ${procent(data.elvarme, s, 0)} of the power used in homes.`),
      da ? `Tallene er for ${data.dage} hele døgn. ${FORSINKELSE.da}` : `The figures cover ${data.dage} full days. ${FORSINKELSE.en}`,
    ]) + kildeLinje(data, s) : ""}`;
}

const periode = (fra, til, s) => `${dagTekst(fra, s)}–${dagTekst(til, s)}`;

// Kort, der ikke følger et prisområde: hvordan de tegnes, og hvad der står øverst til højre.
const ANDRE = {
  ladninger: [ladninger, (d, s) => maanedTekst(d.maaned.maaned, s)],
  "hjemme-ude": [hjemmeUde, (d) => String(d.aar.aar)],
  husstand: [husstand, (d, s, valgt) => maanedTekst((d.maaneder.find((m) => m.maaned === valgt) || d.maaneder.at(-1)).maaned, s)],
  aftryk: [aftryk, () => ""],
  oekonomi: [oekonomi, () => ""],
  kommune: [kommune, (d, s) => periode(d.dage[0].dato, d.dage.at(-1).dato, s)],
  danmark: [danmark, (d, s) => periode(d.fra, d.til, s)],
};

export const MODULER = {
  elpris: { da: "Elpris", en: "Power price" },
  co2: { da: CO2, en: CO2 },
  mix: { da: "Elnettet lige nu", en: "The grid right now" },
  ladninger: { da: "Mine ladninger", en: "My charges" },
  "hjemme-ude": { da: "Hjemme eller ude", en: "Home or away" },
  oekonomi: { da: "Bilens økonomi", en: "Car costs" },
  husstand: { da: "Husstandens elforbrug", en: "Household electricity" },
  aftryk: { da: "Bil og husstand", en: "Car and home" },
  kommune: { da: "Hvor grøn er min kommune?", en: "How green is my municipality?" },
  danmark: { da: "Danmarks elforbrug", en: "Denmark's power use" },
};

/**
 * HTML for ét modul.
 * @param {keyof typeof MODULER} modul
 * @param {object|null} data   dataformatet, { fejl } eller null (hentes)
 * @param {{ sprog?: string, titel?: string, dag?: 0|1, valgt?: string|null, faste?: boolean, mere?: boolean, nu?: number, mix?: boolean, noegletal?: boolean }} [valg]
 */
export function tegn(modul, data, valg = {}) {
  const s = valg.sprog === "da" ? "da" : "en";
  const nu = valg.nu ?? Date.now();
  const titel = valg.titel ?? MODULER[modul][s];
  const mgl = mangler(data, s);
  if (mgl) return ramme(titel, besked(mgl), null, s);
  if (ANDRE[modul]) {
    if (modul === "husstand" && !data.harMaaler) return ramme(titel, besked(mangler({ fejl: "ingen_maaler" }, s)), null, s);
    const [indhold, under] = ANDRE[modul];
    const tid = under(data, s, valg.valgt);
    return ramme(titel, indhold(data, { mere: valg.mere, valgt: valg.valgt, sprog: s }), null, s, tid && `<span class="em-tid">${esc(tid)}</span>`);
  }
  if (modul === "mix") {
    const visMix = valg.mix !== false;
    const kl = visMix && data.mix ? `<span class="em-tid">${mixTimer(data, s)}</span>` : "";
    return ramme(titel, foraeldet(data, nu, s) + elnet(data, { visMix, visTal: valg.noegletal !== false, mere: valg.mere, sprog: s, nu }), null, s, kl);
  }
  const felt = modul === "elpris" ? "pris" : "co2";
  const dag = valg.dag === 1 ? 1 : 0;
  // Kilden står under forklaringen, så kortet er roligt, indtil man beder om mere.
  return ramme(titel, foraeldet(data, nu, s) + soejler({ data, felt, dag, valgt: valg.valgt, faste: valg.faste, mere: valg.mere, sprog: s, nu }), null, s, dagVaelger(dag, s));
}

// Farver og skrift kan sættes udefra med --em-*. Ellers følges Home Assistants tema.
export const CSS = `
  .em { --em-tekst: var(--primary-text-color, #111); --em-daempet: var(--secondary-text-color, #666); --em-svag: var(--disabled-text-color, #aaa); --em-streg: var(--divider-color, #ddd);
    padding: 20px; color: var(--em-tekst); font-size: 14px; line-height: 1.5; container-type: inline-size; }
  .em * { box-sizing: border-box; }
  .em header { display: flex; align-items: center; justify-content: space-between; gap: 8px 12px; margin-bottom: 10px; }
  .em h2 { margin: 0; font-size: 14px; line-height: 1.3; font-weight: 700; text-transform: uppercase; letter-spacing: .04em; }
  .em p { margin: 8px 0 0; }
  .em button { font: inherit; color: inherit; background: none; border: 0; padding: 0; cursor: pointer; }
  .em button:focus-visible { outline: 2px solid var(--primary-color, #16a34a); outline-offset: 2px; }
  .em-tom { color: var(--em-daempet); }
  .em-advarsel { color: var(--warning-color, #b45309); }
  .em-faner { display: inline-flex; border: 1px solid var(--em-streg); margin-left: auto; }
  .em .em-faner button { padding: 4px 10px; font-size: 12px; font-weight: 700; color: var(--em-daempet); }
  .em .em-faner button + button { border-left: 1px solid var(--em-streg); }
  .em .em-faner button[aria-pressed="true"] { background: var(--em-tekst); color: var(--card-background-color, #fff); }
  .em-info { min-height: 24px; color: var(--em-daempet); }
  .em-info strong { font-size: 17px; }
  .em .em-mere { margin-top: 2px; font-size: 12px; color: var(--em-daempet); }
  .em-graf { display: flex; gap: 2px; height: 100px; margin: 2px 0 26px; }
  .em .em-soejle { position: relative; flex: 1 1 0; min-width: 0; height: 100%; display: flex; flex-direction: column; justify-content: flex-end; }
  .em-fyld { display: block; width: 100%; border-radius: 3px 3px 0 0; }
  .em-gaaet .em-fyld { opacity: .35; }
  .em-valgt .em-fyld, .em-soejle:hover .em-fyld { opacity: 1; box-shadow: 0 0 0 2px var(--em-tekst); }
  .em-nu { align-self: center; font-size: 10px; font-weight: 700; text-transform: uppercase; letter-spacing: .04em; margin-bottom: 3px; }
  .em-akse { position: absolute; top: calc(100% + 8px); left: 50%; transform: translateX(-50%); font-size: 11px; line-height: 1; color: var(--em-daempet); white-space: nowrap; }
  .em-soejle:first-child .em-akse { left: 0; transform: none; }
  .em-soejle:last-child .em-akse { left: auto; right: 0; transform: none; }
  .em .em-note { color: var(--em-daempet); font-size: 13px; }
  .em .em-link { color: var(--em-tekst); text-decoration: underline; text-underline-offset: 2px; }
  .em .em-bund { margin-top: 14px; padding-top: 12px; border-top: 1px solid var(--em-streg); color: var(--em-daempet); }
  .em-bund strong, .em-info strong { color: var(--em-tekst); }
  .em .em-kilde { margin-top: 14px; font-size: 11px; color: var(--em-daempet); }
  .em-kilde a { color: inherit; }
  .em-tid { margin-left: auto; font-size: 12px; color: var(--em-daempet); white-space: nowrap; }
  .em-mix { display: flex; align-items: center; gap: 18px; margin-bottom: 14px; }
  .em-donut { position: relative; flex: none; width: 104px; height: 104px; }
  .em-donut svg { display: block; width: 100%; height: 100%; }
  .em-donut div { position: absolute; inset: 0; display: flex; flex-direction: column; align-items: center; justify-content: center; line-height: 1.2; }
  .em-donut strong { font-size: 16px; }
  .em-donut span { font-size: 10px; color: var(--em-daempet); }
  .em-liste { list-style: none; margin: 0; padding: 0; flex: 1; min-width: 0; font-size: 13px; line-height: 1.55; }
  .em-liste li { display: flex; align-items: baseline; gap: 8px; }
  .em-liste i { flex: none; width: 9px; height: 9px; border-radius: 50%; }
  .em-liste span { flex: 1; min-width: 0; overflow-wrap: anywhere; }
  .em-liste b { font-weight: 600; white-space: nowrap; }
  .em-tal { display: grid; grid-template-columns: 1fr 1fr; gap: 10px 16px; margin-bottom: 10px; line-height: 1.35; }
  .em-tal div { display: flex; flex-direction: column; min-width: 0; }
  .em-tal span, .em-tal em { font-style: normal; font-size: 12px; color: var(--em-daempet); }
  .em-tal strong { font-size: 17px; white-space: nowrap; }
  .em-log { list-style: none; margin: 0 0 6px; padding: 0; font-size: 13px; line-height: 1.4; }
  .em-log li { display: flex; justify-content: space-between; gap: 12px; padding: 8px 0; border-top: 1px solid var(--em-streg); }
  .em-log strong { font-weight: 600; white-space: nowrap; }
  .em-log span { font-size: 12px; color: var(--em-daempet); white-space: nowrap; }
  .em-log div { display: flex; flex-direction: column; }
  .em-log .em-hoejre { text-align: right; min-width: 0; }
  .em-log .em-hoejre span { white-space: normal; }
  .em-log b { color: ${GROEN}; font-weight: 600; }
  .em-bjaelke { display: flex; height: 10px; border-radius: 5px; overflow: hidden; margin: 8px 0 12px; background: var(--em-streg); }
  .em-bjaelke i { display: block; }
  .em-bjaelke { gap: 1px; }
  .em-stak { display: flex; flex-direction: column; width: 100%; min-height: 2px; border-radius: 3px 3px 0 0; overflow: hidden; background: var(--em-streg); }
  .em-stak i { display: block; }
  .em-valgt .em-stak, .em-soejle:hover .em-stak { box-shadow: 0 0 0 2px var(--em-tekst); }
  .em-lav { height: 64px; margin-top: 8px; }
  .em-lang { line-height: 1.4; }
  .em .em-noegle { display: flex; flex-wrap: wrap; gap: 2px 14px; margin: 0 0 4px; font-size: 12px; color: var(--em-daempet); }
  .em-noegle i { display: inline-block; width: 9px; height: 9px; border-radius: 50%; margin-right: 6px; }
  .em .em-under { padding-left: 17px; color: var(--em-daempet); font-size: 12px; }
  .em .em-under b { font-weight: 400; }
  .em h3 { margin: 12px 0 4px; font-size: 13px; line-height: 1.4; font-weight: 600; }
  @container (max-width: 285px) { .em-mix { flex-direction: column; align-items: stretch; gap: 10px; } .em-donut { align-self: center; } }
  @container (max-width: 270px) { .em-graf { gap: 1px; } }
`;
