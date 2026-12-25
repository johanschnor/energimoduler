// Flådens side: læg en CSV-fil ind, se hvad den indeholder, og få tallene pr. bil.
// Al læsning og regning sker i flaade.py.

import { esc } from "./visning.js";

const $ = (id) => document.getElementById(id);
const VIS = 10;
let sprog = "da";
let fil = null; // { navn, tekst, omraade, slags?, kolonner?, plade? }
let data = null;
let periode = "";
let visMaal = "co2";
const aaben = { alle: false, forklar: false, groen: false, ret: false, ha: false };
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
  nummerplade: t("Nummerplade", "Number plate"), braendstof: t("Brændstof", "Fuel"), liter: t("Liter", "Litres"), kwh: "kWh", km: "Km", stand: t("Km-stand", "Odometer"),
  beloeb: t("Beløb", "Amount"), sted: t("Sted", "Place"), land: t("Land", "Country"), omraade: t("Prisområde", "Price area"),
});
const fejltekst = (f) => ({
  ikke_csv: t("Filen kan ikke læses som CSV.", "The file cannot be read as CSV."),
  excel: t("Det er en Excel-fil. Gem den som CSV, og vælg den igen.", "This is an Excel file. Save it as CSV and choose it again."),
  tom: t("Filen har ingen rækker.", "The file has no rows."),
  for_mange: t(`Filen har ${tal(f.antal || 0)} rækker. Der kan være ${tal(f.maks || 0)} i én fil, så del den op.`, `The file has ${tal(f.antal || 0)} rows. One file can hold ${tal(f.maks || 0)}, so split it.`),
  laengde: t("Filen er for stor. Del den op i kortere perioder.", "The file is too large. Split it into shorter periods."),
  plade: t("Nummerpladen skal have 2-10 bogstaver og tal.", "The number plate must have 2-10 letters and digits."),
  ha_adresse: t("Adressen kan ikke bruges. Uden for dit eget netværk skal den begynde med https.", "The address cannot be used. Outside your own network it must start with https."),
  ha_noegle: t("Home Assistant afviser adgangsnøglen.", "Home Assistant rejects the access token."),
  ha_gammel: t("Home Assistant svarer, men mangler Energimoduler 0.6.0 eller nyere.", "Home Assistant answers but lacks Energimoduler 0.6.0 or later."),
  ha_svar: t("Der kommer ikke et brugbart svar fra den adresse. Er Home Assistant tændt?", "No usable answer from that address. Is Home Assistant running?"),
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
      <span class="note">${t("Tankninger, ladninger eller kørsel", "Refuelling, charging or driving")}</span><button type="button" class="knap" id="haAabn" aria-expanded="${aaben.ha}">Home Assistant</button></div><p id="fejl" role="alert">${esc(besked)}</p>`;
    $("haAabn").onclick = () => { aaben.ha = !aaben.ha; $("haAabn").setAttribute("aria-expanded", aaben.ha); tegnHa(); };
    $("valg").onchange = (e) => e.target.files[0] && vaelg(e.target.files[0]);
    return;
  }
  const navne = FELTER();
  const ladning = p.slags === "ladning";
  const vaelgKolonner = p.mangler.length > 0 || fil.kolonner;
  const enhed = { el: "kWh", diesel: t("l diesel", "l diesel"), benzin: t("l benzin", "l petrol"), km: "km" };
  const valg = (navn, liste, v) => `<select data-navn="${navn}">${liste.map(([id, n]) => `<option value="${id}"${String(id) === String(v ?? "") ? " selected" : ""}>${esc(n)}</option>`).join("")}</select>`;
  const kolonner = [["", t("Ingen", "None")], ...p.overskrifter.map((o, i) => [i, `${o || t("Uden navn", "No name")}${p.eksempel[i] ? ` (${p.eksempel[i].slice(0, 24)})` : ""}`])];
  const noter = [
    p.kendte && t(`${tal(p.kendte)} er lagt ind før og tælles ikke igen.`, `${tal(p.kendte)} were added before and are not counted again.`),
    p.udenSlut && t(`${tal(p.udenSlut)} ladninger har ingen sluttid, så hele ladningen regnes i den time, den startede.`, `${tal(p.udenSlut)} charges have no end time, so the whole charge is counted in the hour it started.`),
    p.udland && t(`${tal(p.udland)} ladninger uden for Danmark får ingen CO₂.`, `${tal(p.udland)} charges outside Denmark get no CO₂.`),
  ].filter(Boolean);
  $("import").innerHTML = `<h2>${esc(fil.navn)}</h2>
    <div class="felter">
      <label>${t("Filen er", "The file holds")}${valg("slags", [["tankning", t("Tankninger", "Refuelling")], ["ladning", t("Ladninger", "Charging")], ["koersel", t("Kørsel", "Driving")]], p.slags)}</label>
      ${ladning ? `<label>${t("Adresser uden postnummer", "Addresses without a postcode")}${valg("omraade", [["DK1", t("Vest for Storebælt", "West of the Great Belt")], ["DK2", t("Øst for Storebælt", "East of the Great Belt")]], fil.omraade)}</label>` : ""}
      ${!("nummerplade" in p.kolonner) ? `<label>${t("Nummerplade for hele filen", "Number plate for the whole file")}<input type="text" data-navn="plade" autocomplete="off" value="${esc(fil.plade || "")}"></label>` : ""}
      ${vaelgKolonner ? p.felter.map((f) => `<label>${esc(navne[f])}${valg(`k.${f}`, kolonner, p.kolonner[f])}</label>`).join("") : ""}
    </div>
    ${p.mangler.length ? `<p>${t("Mangler", "Missing")}: ${p.mangler.map((f) => esc(navne[f])).join(", ")}.</p>`
      : `<p><b style="color:var(--primary-text-color)">${tal(p.antal)} ${p.antal === 1 ? t("række", "row") : t("rækker", "rows")}, ${tal(p.biler)} ${p.biler === 1 ? t("bil", "car") : t("biler", "cars")}${Object.keys(p.summer).length ? `, ${Object.entries(p.summer).map(([k, v]) => `${tal(v)} ${enhed[k]}`).join(", ")}` : ""}</b>${p.fra ? `<br>${dato(p.fra)} – ${dato(p.til)}` : ""}</p>`}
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

// --- Home Assistant ---

function tegnHa(besked = "") {
  const h = data?.ha;
  // Mangler en bil sin nummerplade, eller svarer Home Assistant ikke, skal det ses uden at lede efter det.
  const vis = aaben.ha || (h && (h.fejl || h.biler.some((b) => !b.plade)));
  $("ha").hidden = !vis;
  if (!vis) return;
  const klokken = (iso) => new Date(iso).toLocaleString(sprog === "da" ? "da-DK" : "en-GB", { timeZone: "Europe/Copenhagen", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
  const form = `<form id="haForm" novalidate><div class="felter"><label>${t("Adresse", "Address")}<input type="text" name="adresse" autocomplete="off" placeholder="homeassistant.local:8123" value="${esc(h?.adresse || "")}"></label>
    <label>${t("Adgangsnøgle", "Access token")}<input type="password" name="noegle" autocomplete="off"></label></div><button class="knap fyldt">${t("Forbind", "Connect")}</button></form>`;
  $("ha").innerHTML = `<h2>Home Assistant</h2>${h && !h.fejl ? `<p>${t("Hentet", "Fetched")} ${klokken(h.hentet)}. ${t("Nye ladninger kommer hver halve time.", "New charges arrive every half hour.")}</p>` : ""}
    ${h?.fejl ? `<p>${esc(fejltekst(h))}</p>` : ""}
    ${h && !h.biler.length ? `<p>${t("Der er ingen biler i Energimoduler på din Home Assistant endnu.", "There are no cars in Energimoduler on your Home Assistant yet.")}</p>` : ""}
    ${h?.biler.length ? `<div class="felter">${h.biler.map((b) => `<label>${t("Nummerplade", "Number plate")}, ${esc(b.navn)}<input type="text" data-ha="${esc(b.id)}" autocomplete="off" value="${esc(b.plade || "")}"></label>`).join("")}</div><p>${t("Biler uden nummerplade er ikke med i flåden.", "Cars without a number plate are not included in the fleet.")}</p>` : ""}
    ${!h || h.fejl ? `${form}<p>${t("Kræver Energimoduler 0.6.0 med mindst én bil. Lav nøglen i Home Assistant under din profil, Sikkerhed, Langtidsholdbare adgangstokens. Den gemmes ukrypteret på denne computer, så brug helst en bruger uden administratorrettigheder.", "Needs Energimoduler 0.6.0 with at least one car. Make the token in Home Assistant under your profile, Security, Long-lived access tokens. It is stored unencrypted on this computer, so preferably use a user without administrator rights.")}</p>` : ""}
    <p id="haFejl" role="alert">${esc(besked)}</p>`;
  if ($("haForm")) $("haForm").onsubmit = async (e) => {
    e.preventDefault();
    const f = Object.fromEntries(new FormData(e.target));
    const knap = e.target.querySelector("button");
    knap.disabled = true;
    try { await kald("api/flaade/ha", f); aaben.ha = true; await hent(); tegnHa(); } catch (fejl) { $("haFejl").textContent = fejltekst(fejl); knap.disabled = false; }
  };
  for (const i of $("ha").querySelectorAll("[data-ha]")) i.onchange = async () => {
    try { await kald("api/flaade/ha/biler", { id: i.dataset.ha, plade: i.value }); $("haFejl").textContent = ""; aaben.ha = true; setTimeout(hent, 800); } catch (fejl) { $("haFejl").textContent = fejltekst(fejl); }
  };
}

// --- Overblikket ---

const FARVE = { el: "#16a34a", diesel: "#b91c1c", benzin: "#f87171", rest: "var(--disabled-text-color)" };

/** Søjler: grupper er [{ navn, titel, dele: [[farve, tal]] }]. */
function soejler(grupper, enhed, hver = 1) {
  const top = Math.max(...grupper.map((g) => g.dele.reduce((s, [, v]) => s + v, 0)), 0);
  return `<p class="note top-tal">${tal(top)} ${enhed}</p><div class="soejler" role="img" aria-label="${esc(grupper.filter((g) => g.dele.some(([, v]) => v)).map((g) => g.titel).join("; "))}">${grupper.map((g, i) =>
    `<div title="${esc(g.titel)}"><span class="stak">${g.dele.filter(([, v]) => v > 0).map(([f, v]) => `<i style="height:${top ? (100 * v) / top : 0}%;background:${f}"></i>`).join("")}</span><small>${i % hver ? "" : esc(g.navn)}</small></div>`).join("")}</div>`;
}
const signatur = (punkter) => `<p class="note signatur">${punkter.map(([f, n]) => `<span><i style="background:${f}"></i>${esc(n)}</span>`).join("")}</p>`;
const knapper = (navn, liste, valgt) => `<span class="valg" role="group">${liste.map(([id, n]) => `<button type="button" data-${navn}="${id}" aria-pressed="${id === valgt}">${esc(n)}</button>`).join("")}</span>`;
const fold = (id, navn, aaben) => `<button type="button" class="fold" id="${id}" aria-expanded="${aaben}">${navn} ${aaben ? "▲" : "▼"}</button>`;

function tegnUdvikling() {
  const u = data.udvikling;
  const har = { el: u.some((m) => m.kwh), diesel: u.some((m) => m.diesel), benzin: u.some((m) => m.benzin) };
  const maal = [["co2", "CO₂"], har.el && ["kwh", "kWh"], (har.diesel || har.benzin) && ["liter", t("Liter", "Litres")]].filter(Boolean);
  if (!maal.some(([id]) => id === visMaal)) visMaal = "co2";
  const enhed = { co2: "kg CO₂e", kwh: "kWh", liter: t("liter", "litres") }[visMaal];
  const grupper = u.map((m) => {
    const dele = visMaal === "co2" ? [[FARVE.el, m.co2.el], [FARVE.benzin, m.co2.benzin], [FARVE.diesel, m.co2.diesel]]
      : visMaal === "kwh" ? [[FARVE.el, m.kwh]] : [[FARVE.benzin, m.benzin], [FARVE.diesel, m.diesel]];
    return { navn: maanedNavn(m.maaned).slice(0, 3), titel: `${maanedNavn(m.maaned)}: ${tal(dele.reduce((s, [, v]) => s + v, 0))} ${enhed}${visMaal === "co2" && m.mangler ? "*" : ""}`, dele };
  });
  const navne = [har.el && visMaal !== "liter" && [FARVE.el, t("El", "Electricity")], har.diesel && visMaal !== "kwh" && [FARVE.diesel, "Diesel"], har.benzin && visMaal !== "kwh" && [FARVE.benzin, t("Benzin", "Petrol")]].filter(Boolean);
  return `<section class="boks"><div class="linje hoved"><h2>${t("Udvikling", "Trend")}</h2>${knapper("maal", maal, visMaal)}</div>${soejler(grupper, enhed)}${signatur(navne)}</section>`;
}

function tegnGroen() {
  const g = data.groen;
  if (!g) return "";
  const pct = (v) => `${tal(v * 100)} %`;
  if (!g.kwh) return `<section class="boks"><h2>${t("Grøn strøm", "Green power")}</h2><p>${data.henter ? t("Henter tal fra Energinet …", "Fetching figures from Energinet …") : t("Energinet har ingen tal for ladningerne endnu.", "Energinet has no figures for the charges yet.")}</p></section>`;
  const klokken = (i) => String(i).padStart(2, "0");
  return `<section class="boks"><h2>${t("Grøn strøm", "Green power")}</h2>
    <div class="tal"><div><b>${pct(g.andel)}</b><span>${t("grøn, da bilerne ladede", "green when the cars charged")}</span></div><div><b>${pct(g.nettet)}</b><span>${t("elnettet hele døgnet", "the grid all day")}</span></div><div><b>${pct(g.bedste)}</b><span>${t("i døgnets fire grønneste timer", "in the day's four greenest hours")}</span></div></div>
    ${soejler(g.timer.map((h, i) => ({ navn: klokken(i), titel: `${t("Kl.", "At")} ${klokken(i)}: ${tal(h.kwh)} kWh, ${h.kwh ? pct(h.groen / h.kwh) : "–"} ${t("grøn", "green")}`, dele: [[FARVE.rest, h.kwh - h.groen], [FARVE.el, h.groen]] })), "kWh", 3)}
    ${signatur([[FARVE.el, t("Grøn", "Green")], [FARVE.rest, t("Resten", "The rest")]])}
    ${fold("forklarGroen", t("Forklaring", "Explanation"), aaben.groen)}
    ${aaben.groen ? `<p>${t("Viser, hvor meget af strømmen i elnettet der kom fra vind, sol, vand og biomasse i den time og landsdel, hvor bilerne ladede, efter Energinets deklaration. Det er ikke det samme som at have købt grøn strøm.", "Shows how much of the power in the grid came from wind, sun, water and biomass in the hour and region where the cars charged, from Energinet's declaration. It is not the same as having bought green power.")}${g.uden ? ` ${t(`${tal(g.uden)} kWh er ikke med, fordi tal mangler eller ladningen var uden for Danmark.`, `${tal(g.uden)} kWh are not included, because figures are missing or the charge was outside Denmark.`)}` : ""}</p>` : ""}</section>`;
}

function tegnBiler() {
  const { biler, ialt } = data;
  if (aaben.ret) {
    const aar = data.periode.slice(0, 4);
    return `<div class="rul"><table><thead><tr><th scope="col">${t("Bil", "Car")}</th><th scope="col">${t("Ejer", "Owner")}</th>${data.periode.length === 4 ? `<th scope="col">${t("Km i", "Km in")} ${aar}</th>` : ""}</tr></thead><tbody>${biler.map((b) => `<tr><td>${esc(b.plade)}</td>
      <td><select data-ejer="${esc(b.plade)}" aria-label="${t("Ejer af", "Owner of")} ${esc(b.plade)}">${[["firma", t("Firmabil", "Company car")], ["privat", t("Medarbejderens egen", "Employee's own")]].map(([id, n]) => `<option value="${id}"${id === b.ejer ? " selected" : ""}>${n}</option>`).join("")}</select></td>
      ${data.periode.length === 4 ? `<td><input type="text" inputmode="numeric" class="km" data-km="${esc(b.plade)}" aria-label="Km ${esc(b.plade)}" value="${b.egneKm ? tal(b.egneKm) : ""}" placeholder="${b.km ? tal(b.km) : ""}"></td>` : ""}</tr>`).join("")}</tbody></table></div>
      <p>${t("Leasede biler er firmabiler. Lad km være tom for at bruge filernes tal.", "Leased cars are company cars. Leave km empty to use the files' figures.")}</p>`;
  }
  const [harEl, harL, harKm] = [ialt.kwh > 0, ialt.diesel + ialt.benzin > 0, ialt.km > 0];
  const stoerst = Math.max(...biler.map((b) => b.co2), 0);
  const o = (v) => (v ? tal(v) : "–");
  return `<div class="rul"><table><thead><tr><th scope="col">${t("Bil", "Car")}</th>${harEl ? `<th scope="col">kWh</th>` : ""}${harL ? `<th scope="col">${t("Liter", "Litres")}</th>` : ""}${harKm ? `<th scope="col">Km</th>` : ""}<th scope="col">kg CO₂e</th>${harKm ? `<th scope="col" class="bred">${t("g pr. km", "g per km")}</th>` : ""}<td class="andel"></td></tr></thead>
    <tbody>${(aaben.alle ? biler : biler.slice(0, VIS)).map((b) => `<tr><td>${esc(b.plade)}</td>${harEl ? `<td>${o(b.kwh)}</td>` : ""}${harL ? `<td>${o(b.diesel + b.benzin)}</td>` : ""}${harKm ? `<td>${o(b.km)}</td>` : ""}<td>${co2(b)}</td>${harKm ? `<td class="bred">${b.km && b.co2 && !(b.venter + b.ukendt) ? tal((1000 * b.co2) / b.km) : "–"}</td>` : ""}<td class="andel" aria-hidden="true"><i style="width:${stoerst ? (100 * b.co2) / stoerst : 0}%;background:${FARVE[b.diesel ? "diesel" : b.benzin ? "benzin" : "el"]}"></i></td></tr>`).join("")}</tbody></table></div>`;
}

// Mangler CO2 for noget, er tallet for lavt og må ikke stå alene.
const co2 = (b) => (!b.antal || b.venter + b.ukendt === b.antal ? "–" : `${tal(b.co2)}${b.venter + b.ukendt ? "*" : ""}`);

function tegn() {
  const { biler, ialt, maaneder, filer } = data;
  if (!filer.length) {
    $("overblik").innerHTML = `<p>${t("Her kommer forbrug og CO₂ pr. bil, når du har lagt en fil ind.", "Use and CO₂ per car appear here once you add a file.")}</p>`;
    return;
  }
  const aar = [...new Set(maaneder.map((m) => m.slice(0, 4)))];
  const noter = [
    ialt.venter && (data.pause ? t("Energinet har bedt om en pause. CO₂ for resten kommer af sig selv.", "Energinet has asked for a pause. CO₂ for the rest follows by itself.")
      : data.henter ? t("Henter CO₂ time for time …", "Fetching CO₂ hour by hour …") : t(`* ${tal(ialt.venter)} ladninger venter på Energinets tal.`, `* ${tal(ialt.venter)} charges are waiting for Energinet's figures.`)),
    ialt.ukendt && t(`* ${tal(ialt.ukendt)} ladninger er uden CO₂, fordi elnettets tal mangler eller de er uden for Danmark.`, `* ${tal(ialt.ukendt)} charges have no CO₂, because grid figures are missing or they are outside Denmark.`),
    data.sprunget && (data.sprunget === 1 ? t("En km-stand passer ikke med de andre og er sprunget over.", "One odometer reading does not fit the others and was skipped.") : t(`${tal(data.sprunget)} km-stande passer ikke med de andre og er sprunget over.`, `${tal(data.sprunget)} odometer readings do not fit the others and were skipped.`)),
  ].filter(Boolean);
  const kasse = (v, n) => `<div><b>${v}</b><span>${n}</span></div>`;
  const scope = [["1", t("scope 1, brændstof i firmabiler", "scope 1, fuel in company cars")], ["2", t("scope 2, el i firmabiler", "scope 2, electricity in company cars")], ["3", t("scope 3, medarbejdernes egne biler", "scope 3, employees' own cars")]].filter(([n]) => data.scope[n] > 0);
  $("overblik").innerHTML = `<section class="boks">
    <div class="linje hoved"><h2>${t("Overblik", "Overview")}</h2>
      <span class="linje"><a class="knap" href="flaade-rapport?periode=${data.periode}">${t("Rapport", "Report")}</a><select id="periode" aria-label="${t("Periode", "Period")}">${aar.map((a) => `<option value="${a}">${a}</option>${maaneder.filter((m) => m.startsWith(a)).map((m) => `<option value="${m}">${maanedNavn(m)}</option>`).join("")}`).join("")}</select></span></div>
    <div class="tal">${kasse(co2(ialt), data.scope["3"] ? t("kg CO₂e i alt", "kg CO₂e in total") : "kg CO₂e")}${ialt.kwh ? kasse(tal(ialt.kwh), t("kWh ladet", "kWh charged")) : ""}${ialt.diesel ? kasse(tal(ialt.diesel), t("liter diesel", "litres of diesel")) : ""}${ialt.benzin ? kasse(tal(ialt.benzin), t("liter benzin", "litres of petrol")) : ""}${ialt.km ? kasse(tal(ialt.km), "km") : ""}</div>
    ${scope.length ? `<div class="tal scope">${scope.map(([n, navn]) => kasse(`${tal(data.scope[n])} kg`, navn)).join("")}</div>` : ""}
    ${noter.map((n) => `<p role="status">${esc(n)}</p>`).join("")}
    ${fold("forklar", t("Forklaring", "Explanation"), aaben.forklar)}
    ${aaben.forklar ? `<p>${t("El: Filen siger, hvornår og hvor bilen ladede, og elnettets CO₂ for de timer hentes hos Energinet for Vest- eller Østdanmark. Ladningens kWh fordeles jævnt på timerne og ganges med CO₂ pr. kWh i hver time, også metan og lattergas.", "Electricity: the file says when and where the car charged, and the grid's CO₂ for those hours is fetched from Energinet for western or eastern Denmark. The charge's kWh are spread evenly over the hours and multiplied by the CO₂ per kWh in each hour, including methane and nitrous oxide.")}</p>
      <p>${t("Mangler sluttiden, regnes hele ladningen i den time, den startede. Mangler klokkeslættet helt, regnes den kl. 12, og så er tallet mere usikkert. De nyeste timer kan ændre sig lidt, når Energinet er færdig med dem. Mangler en time hos Energinet, bruges de nærmeste.", "Without an end time, the whole charge is counted in the hour it started. With no time of day at all, it is counted at 12:00, and the figure is less certain. The latest hours may change slightly once Energinet has finalised them. If Energinet lacks an hour, the nearest ones are used.")}</p>
      <p>${t(`Brændstof: Diesel tæller ${tal(data.faktor.diesel, 3)} og benzin ${tal(data.faktor.benzin, 3)} kg CO₂e pr. liter efter Energistyrelsens tal for 2025 og IPCC. Produktion af brændstof og biler er ikke med.`, `Fuel: diesel counts ${tal(data.faktor.diesel, 3)} and petrol ${tal(data.faktor.benzin, 3)} kg CO₂e per litre, from the Danish Energy Agency's 2025 figures and the IPCC. Producing the fuel and the cars is not included.`)}</p>
      <p>${t("Scope følger GHG-protokollen. Ejede og leasede biler er firmabiler. Medarbejdernes egne biler er scope 3, kategori 6, og her skal kun kørsel for virksomheden lægges ind. I et klimaregnskab vises scope 3 for sig.", "Scopes follow the GHG Protocol. Owned and leased cars are company cars. Employees' own cars are scope 3, category 6, and only driving for the company should be added. In a climate account, scope 3 is shown separately.")}</p>
      <p>${t("Km er ture fra en fil, ellers forskellen mellem den første og sidste km-stand. Gram pr. km er kun rigtigt, når både forbrug og km er med for hele perioden.", "Km are trips from a file, otherwise the difference between the first and last odometer reading. Grams per km are only right when both use and km cover the whole period.")}</p>` : ""}
  </section>
  <section class="boks"><div class="linje hoved"><h2>${tal(biler.length)} ${biler.length === 1 ? t("bil", "car") : t("biler", "cars")}</h2><button type="button" class="knap" id="ret2" aria-pressed="${aaben.ret}">${aaben.ret ? t("Færdig", "Done") : t("Ejer og km", "Owner and km")}</button></div>${tegnBiler()}
    <p id="bilfejl" role="alert"></p>${biler.length > VIS && !aaben.ret ? fold("flere", aaben.alle ? t("Vis færre", "Show fewer") : `${t("Vis alle", "Show all")} ${tal(biler.length)}`, aaben.alle) : ""}</section>
  ${ialt.antal ? tegnUdvikling() : ""}${tegnGroen()}
  <section class="boks"><h2>${t("Filer", "Files")}</h2><div class="rul"><table><tbody>${filer.map((f) => `<tr><td class="navn">${esc(f.navn)}<br><span class="note">${tal(f.antal)} ${{ ladning: t("ladninger", "charges"), tankning: t("tankninger", "refuellings"), koersel: t("rækker med kørsel", "rows of driving"), ha: t("ladninger", "charges") }[f.slags]}, ${dato(f.tid)}</span></td><td><button type="button" class="knap" data-fil="${f.nr}">${t("Fjern", "Remove")}</button></td></tr>`).join("")}</tbody></table></div>
    <p>${t("Alt gemmes kun på denne computer.", "Everything is stored on this computer only.")}</p></section>`;
  $("periode").value = data.periode;
  $("periode").onchange = (e) => { periode = e.target.value; aaben.alle = false; hent().then(() => $("periode")?.focus()); };
  for (const [id, navn] of [["flere", "alle"], ["forklar", "forklar"], ["forklarGroen", "groen"], ["ret2", "ret"]]) {
    if ($(id)) $(id).onclick = () => { aaben[navn] = !aaben[navn]; tegn(); $(id)?.focus(); };
  }
  const i = (valg) => $("overblik").querySelectorAll(valg);
  for (const k of i("[data-maal]")) k.onclick = () => { visMaal = k.dataset.maal; tegn(); $("overblik").querySelector(`[data-maal="${visMaal}"]`).focus(); };
  for (const k of i("[data-ejer]")) k.onchange = () => retBil({ plade: k.dataset.ejer, ejer: k.value });
  for (const k of i("[data-km]")) k.onchange = () => {
    const s = k.value.replace(/[\s.,]|km/gi, "");
    if (!/^\d*$/.test(s)) { $("bilfejl").textContent = t("Skriv km som et helt tal.", "Enter km as a whole number."); return; }
    retBil({ plade: k.dataset.km, aar: Number(data.periode), km: Number(s) || null });
  };
  for (const k of i("[data-fil]")) k.onclick = async () => {
    const f = filer.find((x) => x.nr === Number(k.dataset.fil));
    if (!confirm(t(`Fjern ${f.navn}? Ejer og km for biler, der kun findes i den fil, bliver også slettet.`, `Remove ${f.navn}? Owner and km of cars found only in that file are deleted too.`))) return;
    try { await kald("api/flaade/fjern", { fil: f.nr }); } catch (fejl) { if (!fil) tegnImport(null, fejltekst(fejl)); }
    await hent();
  };
}

async function retBil(d) {
  try {
    await kald("api/flaade/bil", d);
    $("bilfejl").textContent = "";
    // Tegnes ikke om, mens der skrives. Tallene kommer med, når der trykkes Færdig.
    data = await kald(`api/flaade?periode=${encodeURIComponent(periode)}`);
  } catch (fejl) { $("bilfejl").textContent = fejl.fejl === "km" ? t("Km skal være mellem 1 og 1.000.000.", "Km must be between 1 and 1,000,000.") : fejltekst(fejl); }
}

async function hent() {
  clearTimeout(ur);
  try {
    const ny = await kald(`api/flaade?periode=${encodeURIComponent(periode)}`);
    // Tegn kun igen, når noget er nyt, så en åben liste ikke lukker.
    // Og aldrig, mens ejer og km bliver rettet.
    const nyt = JSON.stringify(ny) !== JSON.stringify(data);
    data = ny;
    if (nyt && !$("ha").contains(document.activeElement)) tegnHa();
    if (nyt && !(aaben.ret && $("overblik").contains(document.activeElement))) tegn();
  } catch (fejl) { if (!fil) tegnImport(null, fejltekst(fejl)); }
  ur = setTimeout(hent, data?.ialt.venter || (data?.henter && data.groen) ? 2500 : 60000);
}

async function start() {
  try {
    const { valg, kunFlaade } = await kald("api/status");
    $("tilbage").hidden = kunFlaade;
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
