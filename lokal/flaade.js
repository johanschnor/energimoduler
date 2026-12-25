// Flådens side: læg en CSV-fil ind, se hvad den indeholder, og få tallene pr. bil.
// Al læsning og regning sker i flaade.py.

import { esc } from "./visning.js";

const $ = (id) => document.getElementById(id);
const VIS = 10;
let sprog = "da";
let fil = null; // { navn, tekst, omraade, slags?, kolonner?, plade? }
let data = null;
let periode = "";
let alle = false;
let forklar = false;
let ur = 0;
const t = (da, en) => (sprog === "da" ? da : en);
const tal = (v, d = 0) => new Intl.NumberFormat(sprog === "da" ? "da-DK" : "en-GB", { minimumFractionDigits: d, maximumFractionDigits: d }).format(v);
const dato = (iso) => new Date(iso).toLocaleDateString(sprog === "da" ? "da-DK" : "en-GB", { timeZone: "Europe/Copenhagen", day: "numeric", month: "short", year: "numeric" });
const maanedNavn = (m) => { const s = new Date(`${m}-15T12:00:00Z`).toLocaleDateString(sprog === "da" ? "da-DK" : "en-GB", { month: "long", year: "numeric" }); return s[0].toUpperCase() + s.slice(1); };

async function kald(sti, krop) {
  let r;
  try {
    r = await fetch(sti, krop && { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(krop) });
  } catch { throw Object.assign(new Error("nede"), { fejl: "nede" }); }
  const d = await r.json();
  if (!r.ok) throw Object.assign(new Error(d.fejl), d);
  return d;
}

const FELTER = () => ({
  dato: t("Dato", "Date"), tid: t("Klokkeslæt", "Time"), slut: t("Sluttid", "End time"), varighed: t("Varighed", "Duration"),
  nummerplade: t("Nummerplade", "Number plate"), braendstof: t("Brændstof", "Fuel"), liter: t("Liter", "Litres"), kwh: "kWh",
  beloeb: t("Beløb", "Amount"), sted: t("Sted", "Place"), land: t("Land", "Country"), omraade: t("Prisområde", "Price area"),
});
const fejltekst = (f) => ({
  ikke_csv: t("Filen kan ikke læses som CSV.", "The file cannot be read as CSV."),
  excel: t("Det er en Excel-fil. Gem den som CSV, og vælg den igen.", "This is an Excel file. Save it as CSV and choose it again."),
  tom: t("Filen har ingen rækker.", "The file has no rows."),
  for_mange: t(`Filen har ${tal(f.antal || 0)} rækker. Der kan være ${tal(f.maks || 0)} i én fil, så del den op.`, `The file has ${tal(f.antal || 0)} rows. One file can hold ${tal(f.maks || 0)}, so split it.`),
  laengde: t("Filen er for stor. Del den op i kortere perioder.", "The file is too large. Split it into shorter periods."),
  plade: t("Nummerpladen skal have 2-10 bogstaver og tal.", "The number plate must have 2-10 letters and digits."),
  ingen_raekker: t("Filen har ingen rækker, der kan bruges.", "The file has no usable rows."),
  nede: t("Siden kan ikke få fat i programmet. Er det stoppet?", "The page cannot reach the program. Has it stopped?"),
}[f.fejl] || t("Det lykkedes ikke. Prøv igen.", "That did not work. Try again."));
const raekkefejl = (f) => {
  const v = f.vaerdi ? `"${f.vaerdi}"` : t("Feltet er tomt", "The field is empty");
  return `${t("Linje", "Line")} ${f.linje}: ${v}${f.fejl === "braendstof" ? t(" er ikke benzin eller diesel", " is not petrol or diesel")
    : f.fejl === "fremtid" ? t(" ligger i fremtiden", " is in the future")
    : f.fejl === "for_meget" ? t(" er for meget på én gang", " is too much for one row")
    : ` (${FELTER()[f.fejl] || f.fejl})`}`;
};

// --- Læg en fil ind ---

function tegnImport(p = null, besked = "") {
  if (!fil) {
    $("import").innerHTML = `<div class="linje"><label class="knap fyldt" for="valg">${t("Vælg CSV-fil", "Choose CSV file")}</label><input type="file" id="valg" accept=".csv,.txt,text/csv" style="position:absolute;opacity:0;width:1px;height:1px">
      <span class="note">${t("Tankninger eller ladninger", "Refuelling or charging")}</span></div><p id="fejl" role="alert">${esc(besked)}</p>`;
    $("valg").onchange = (e) => e.target.files[0] && vaelg(e.target.files[0]);
    return;
  }
  const navne = FELTER();
  const ladning = p.slags === "ladning";
  const vaelgKolonner = p.mangler.length > 0 || fil.kolonner;
  const enhed = { el: "kWh", diesel: t("l diesel", "l diesel"), benzin: t("l benzin", "l petrol") };
  const valg = (navn, liste, v) => `<select data-navn="${navn}">${liste.map(([id, n]) => `<option value="${id}"${String(id) === String(v ?? "") ? " selected" : ""}>${esc(n)}</option>`).join("")}</select>`;
  const kolonner = [["", t("Ingen", "None")], ...p.overskrifter.map((o, i) => [i, `${o || t("Uden navn", "No name")}${p.eksempel[i] ? ` (${p.eksempel[i].slice(0, 24)})` : ""}`])];
  const noter = [
    p.kendte && t(`${tal(p.kendte)} er lagt ind før og tælles ikke igen.`, `${tal(p.kendte)} were added before and are not counted again.`),
    p.udenSlut && t(`${tal(p.udenSlut)} ladninger har ingen sluttid, så hele ladningen regnes i den time, den startede.`, `${tal(p.udenSlut)} charges have no end time, so the whole charge is counted in the hour it started.`),
    p.udland && t(`${tal(p.udland)} ladninger uden for Danmark får ingen CO₂.`, `${tal(p.udland)} charges outside Denmark get no CO₂.`),
  ].filter(Boolean);
  $("import").innerHTML = `<h2>${esc(fil.navn)}</h2>
    <div class="felter">
      <label>${t("Filen er", "The file holds")}${valg("slags", [["tankning", t("Tankninger", "Refuelling")], ["ladning", t("Ladninger", "Charging")]], p.slags)}</label>
      ${ladning ? `<label>${t("Adresser uden postnummer", "Addresses without a postcode")}${valg("omraade", [["DK1", t("Vest for Storebælt", "West of the Great Belt")], ["DK2", t("Øst for Storebælt", "East of the Great Belt")]], fil.omraade)}</label>` : ""}
      ${!("nummerplade" in p.kolonner) ? `<label>${t("Nummerplade for hele filen", "Number plate for the whole file")}<input type="text" data-navn="plade" autocomplete="off" value="${esc(fil.plade || "")}"></label>` : ""}
      ${vaelgKolonner ? p.felter.map((f) => `<label>${esc(navne[f])}${valg(`k.${f}`, kolonner, p.kolonner[f])}</label>`).join("") : ""}
    </div>
    ${p.mangler.length ? `<p>${t("Mangler", "Missing")}: ${p.mangler.map((f) => esc(navne[f])).join(", ")}.</p>`
      : `<p><b style="color:var(--primary-text-color)">${tal(p.antal)} ${p.antal === 1 ? t("række", "row") : t("rækker", "rows")}, ${tal(p.biler)} ${p.biler === 1 ? t("bil", "car") : t("biler", "cars")}${p.antal ? `, ${Object.entries(p.summer).map(([k, v]) => `${tal(v)} ${enhed[k]}`).join(", ")}` : ""}</b>${p.fra ? `<br>${dato(p.fra)} – ${dato(p.til)}` : ""}</p>`}
    ${noter.map((n) => `<p>${esc(n)}</p>`).join("")}
    ${p.antalFejl ? `<p>${p.antalFejl === 1 ? t("En række kan ikke bruges:", "One row cannot be used:") : t(`${tal(p.antalFejl)} rækker kan ikke bruges:`, `${tal(p.antalFejl)} rows cannot be used:`)}<br>${p.fejl.slice(0, 5).map((f) => esc(raekkefejl(f))).join("<br>")}${p.antalFejl > 5 ? "<br>…" : ""}</p>` : ""}
    <div class="linje" style="margin-top:1rem"><button type="button" class="knap fyldt" id="gem"${p.mangler.length || !p.antal ? " disabled hidden" : ""}>${t("Læg ind", "Add")}</button>
      ${vaelgKolonner ? "" : `<button type="button" class="knap" id="ret">${t("Ret kolonner", "Change columns")}</button>`}<button type="button" class="knap" id="fortryd">${t("Fortryd", "Cancel")}</button></div>
    <p id="fejl" role="alert">${esc(besked)}</p>`;
  for (const s of $("import").querySelectorAll("[data-navn]")) s.onchange = () => {
    const n = s.dataset.navn;
    if (n.startsWith("k.")) {
      fil.kolonner = { ...p.kolonner };
      if (s.value === "") delete fil.kolonner[n.slice(2)]; else fil.kolonner[n.slice(2)] = Number(s.value);
    } else {
      fil[n] = s.value;
      if (n === "slags") delete fil.kolonner;
    }
    proev(p);
  };
  if ($("ret")) $("ret").onclick = () => { fil.kolonner = { ...p.kolonner }; tegnImport(p); };
  $("fortryd").onclick = () => { fil = null; tegnImport(); };
  $("gem").onclick = async () => {
    $("gem").disabled = true;
    try {
      await kald("api/flaade/importer", fil);
      fil = null;
      periode = "";
      tegnImport();
      await hent();
    } catch (fejl) { tegnImport(p, fejltekst(fejl)); }
  };
}

async function vaelg(f) {
  const b = new Uint8Array(await f.arrayBuffer());
  if (b[0] === 0x50 && b[1] === 0x4b) return tegnImport(null, fejltekst({ fejl: "excel" }));
  // Excel på dansk Windows gemmer i windows-1252 eller UTF-16.
  let tekst;
  if ((b[0] === 0xff && b[1] === 0xfe) || (b[0] === 0xfe && b[1] === 0xff)) tekst = new TextDecoder(b[0] === 0xff ? "utf-16le" : "utf-16be").decode(b);
  else try { tekst = new TextDecoder("utf-8", { fatal: true }).decode(b); } catch { tekst = new TextDecoder("windows-1252").decode(b); }
  fil = { navn: f.name, tekst, omraade: "DK1" };
  await proev(null);
}

async function proev(foer) {
  const denne = fil;
  try {
    const p = await kald("api/flaade/proev", fil);
    if (fil === denne) tegnImport(p);
  } catch (fejl) {
    if (foer) return tegnImport(foer, fejltekst(fejl));
    fil = null;
    tegnImport(null, fejltekst(fejl));
  }
}

// --- Overblikket ---

function tegn() {
  const { biler, ialt, maaneder, filer } = data;
  if (!filer.length) {
    $("overblik").innerHTML = `<p>${t("Her kommer forbrug og CO₂ pr. bil, når du har lagt en fil ind.", "Use and CO₂ per car appear here once you add a file.")}</p>`;
    return;
  }
  const aar = [...new Set(maaneder.map((m) => m.slice(0, 4)))];
  const [harEl, harD, harB] = ["kwh", "diesel", "benzin"].map((k) => ialt[k] > 0);
  const stoerst = Math.max(...biler.map((b) => b.co2), 0);
  // Mangler CO2 for noget, er tallet for lavt og må ikke stå alene.
  const co2 = (b) => (b.antal && b.venter + b.ukendt === b.antal ? "–" : `${tal(b.co2)}${b.venter + b.ukendt ? "*" : ""}`);
  const vis = alle ? biler : biler.slice(0, VIS);
  const noter = [
    ialt.venter && (data.pause ? t("Energinet har bedt om en pause. CO₂ for resten kommer af sig selv.", "Energinet has asked for a pause. CO₂ for the rest follows by itself.")
      : data.henter ? t("Henter CO₂ time for time …", "Fetching CO₂ hour by hour …") : t(`* ${tal(ialt.venter)} ladninger venter på Energinets tal.`, `* ${tal(ialt.venter)} charges are waiting for Energinet's figures.`)),
    ialt.ukendt && t(`* ${tal(ialt.ukendt)} ladninger er uden CO₂, fordi elnettets tal mangler eller de er uden for Danmark.`, `* ${tal(ialt.ukendt)} charges have no CO₂, because grid figures are missing or they are outside Denmark.`),
  ].filter(Boolean);
  $("overblik").innerHTML = `<section class="boks">
    <div class="linje" style="justify-content:space-between;margin-bottom:1rem"><h2 style="margin:0">${t("Overblik", "Overview")}</h2>
      <select id="periode" aria-label="${t("Periode", "Period")}">${aar.map((a) => `<option value="${a}">${a}</option>${maaneder.filter((m) => m.startsWith(a)).map((m) => `<option value="${m}">${maanedNavn(m)}</option>`).join("")}`).join("")}</select></div>
    <div class="tal"><div><b>${co2(ialt)}</b><span>kg CO₂e</span></div>${harEl ? `<div><b>${tal(ialt.kwh)}</b><span>${t("kWh ladet", "kWh charged")}</span></div>` : ""}${harD ? `<div><b>${tal(ialt.diesel)}</b><span>${t("liter diesel", "litres of diesel")}</span></div>` : ""}${harB ? `<div><b>${tal(ialt.benzin)}</b><span>${t("liter benzin", "litres of petrol")}</span></div>` : ""}<div><b>${tal(biler.length)}</b><span>${biler.length === 1 ? t("bil", "car") : t("biler", "cars")}</span></div></div>
    ${noter.map((n) => `<p role="status">${esc(n)}</p>`).join("")}
    <div class="rul" style="margin-top:1.25rem"><table><thead><tr><th scope="col">${t("Bil", "Car")}</th>${harEl ? "<th scope='col'>kWh</th>" : ""}${harD ? `<th scope="col">Diesel, l</th>` : ""}${harB ? `<th scope="col">${t("Benzin", "Petrol")}, l</th>` : ""}<th scope="col">kg CO₂e</th><td class="andel"></td></tr></thead>
    <tbody>${vis.map((b) => `<tr><td>${esc(b.plade)}</td>${[[harEl, b.kwh], [harD, b.diesel], [harB, b.benzin]].filter(([h]) => h).map(([, v]) => `<td>${v ? tal(v) : "–"}</td>`).join("")}<td>${co2(b)}</td><td class="andel" aria-hidden="true"><i class="${b.diesel ? "diesel" : b.benzin ? "benzin" : ""}" style="width:${stoerst ? (100 * b.co2) / stoerst : 0}%"></i></td></tr>`).join("")}</tbody></table></div>
    <div class="linje">${biler.length > VIS ? `<button type="button" class="fold" id="flere" aria-expanded="${alle}">${alle ? `${t("Vis færre", "Show fewer")} ▲` : `${t("Vis alle", "Show all")} ${tal(biler.length)} ▼`}</button>` : ""}<button type="button" class="fold" id="forklar" aria-expanded="${forklar}">${t("Forklaring", "Explanation")} ${forklar ? "▲" : "▼"}</button></div>
    ${forklar ? `<p>${t(`Ladninger regnes med elnettets CO₂ i de timer, bilen ladede, fra Energinet, tillagt metan og lattergas. De nyeste timer kan ændre sig lidt, når Energinet er færdig med dem. Mangler en time hos Energinet, bruges de nærmeste. Diesel tæller ${tal(data.faktor.diesel, 3)} og benzin ${tal(data.faktor.benzin, 3)} kg CO₂e pr. liter efter Energistyrelsens tal for 2025 og IPCC. Produktion af brændstof og biler er ikke med.`, `Charging uses the grid's CO₂ in the hours the car charged, from Energinet, plus methane and nitrous oxide. The latest hours may change slightly once Energinet has finalised them. If Energinet lacks an hour, the nearest ones are used. Diesel counts ${tal(data.faktor.diesel, 3)} and petrol ${tal(data.faktor.benzin, 3)} kg CO₂e per litre, from the Danish Energy Agency's 2025 figures and the IPCC. Producing the fuel and the cars is not included.`)}</p>` : ""}
  </section>
  <section class="boks"><h2>${t("Filer", "Files")}</h2><div class="rul"><table><tbody>${filer.map((f) => `<tr><td class="navn">${esc(f.navn)}<br><span class="note">${tal(f.antal)} ${f.slags === "ladning" ? t("ladninger", "charges") : t("tankninger", "refuellings")}, ${dato(f.tid)}</span></td><td><button type="button" class="knap" data-fil="${f.nr}">${t("Fjern", "Remove")}</button></td></tr>`).join("")}</tbody></table></div>
    <p>${t("Alt gemmes kun på denne computer.", "Everything is stored on this computer only.")}</p></section>`;
  $("periode").value = data.periode;
  $("periode").onchange = (e) => { periode = e.target.value; alle = false; hent().then(() => $("periode")?.focus()); };
  if ($("flere")) $("flere").onclick = () => { alle = !alle; tegn(); $("flere").focus(); };
  $("forklar").onclick = () => { forklar = !forklar; tegn(); $("forklar").focus(); };
  for (const k of $("overblik").querySelectorAll("[data-fil]")) k.onclick = async () => {
    const f = filer.find((x) => x.nr === Number(k.dataset.fil));
    if (!confirm(t(`Fjern ${f.navn} og dens rækker?`, `Remove ${f.navn} and its rows?`))) return;
    try { await kald("api/flaade/fjern", { fil: f.nr }); } catch (fejl) { if (!fil) tegnImport(null, fejltekst(fejl)); }
    await hent();
  };
}

async function hent() {
  clearTimeout(ur);
  try {
    const ny = await kald(`api/flaade?periode=${encodeURIComponent(periode)}`);
    // Tegn kun igen, når noget er nyt, så en åben liste ikke lukker.
    if (JSON.stringify(ny) !== JSON.stringify(data)) { data = ny; tegn(); }
  } catch (fejl) { if (!fil) tegnImport(null, fejltekst(fejl)); }
  ur = setTimeout(hent, data?.ialt.venter ? 2500 : 60000);
}

async function start() {
  try {
    const { valg } = await kald("api/status");
    sprog = valg.sprog || (navigator.language?.startsWith("da") ? "da" : "en");
  } catch { /* hent() viser fejlen */ }
  document.documentElement.lang = sprog;
  $("titel").textContent = t("Flåde", "Fleet");
  document.title = `${t("Flåde", "Fleet")} · Energimoduler`;
  $("tilbage").textContent = t("Til kortene", "To the cards");
  tegnImport();
  await hent();
}
await start();
