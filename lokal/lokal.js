// Siden uden Home Assistant. Kortene er de samme filer; her er kun det, Home
// Assistant ellers leverer: tallene (fra start.py), rammen og indstillingerne.

const $ = (id) => document.getElementById(id);
const HVERT = 60000;

customElements.define("ha-card", class extends HTMLElement {
  connectedCallback() { Object.assign(this.style, { display: "block", background: "var(--card-background-color)", border: "1px solid var(--divider-color)", borderRadius: "12px" }); }
});
await import("./energimoduler.js");
const { KOMMUNER, MODULER, esc } = await import("./visning.js");

let status = null;
let sprog = "da";
let tekster = {};
const t = (da, en) => (sprog === "da" ? da : en);

async function kald(sti, krop) {
  const r = await fetch(sti, krop && { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(krop) });
  const d = await r.json();
  if (!r.ok) throw Object.assign(new Error(d.fejl), d);
  return d;
}

// --- Tallene til kortene ---

const lyttere = new Map(); // cb -> slags
let nede = false;
async function send(cb, slags) {
  try {
    const d = await kald(`/api/kort?slags=${slags}`);
    if (lyttere.has(cb)) cb(d);
    if (nede) { nede = false; besked(); }
    return d;
  } catch {
    nede = true;
    besked();
    return null;
  }
}
const connection = {
  subscribeMessage(cb, { type }) {
    const slags = type.split("/")[1];
    lyttere.set(cb, slags);
    // Lige efter starten er der ingen tal endnu. Så prøves der hurtigere igen.
    const foerste = async (forsoeg) => {
      const d = await send(cb, slags);
      if (lyttere.has(cb) && forsoeg < 20 && (!d || d.fejl === "ingen_data")) setTimeout(foerste, 3000, forsoeg + 1);
    };
    foerste(0);
    return Promise.resolve(() => lyttere.delete(cb));
  },
};
function besked() {
  $("besked").hidden = !nede;
  $("besked").textContent = t("Siden kan ikke få fat i programmet. Er det stoppet? Start det igen med python3 lokal/start.py.", "The page cannot reach the program. Has it stopped? Start it again with python3 lokal/start.py.");
}
async function hentIgen() {
  if (document.hidden) return;
  try {
    const ny = await kald("/api/status");
    const andet = JSON.stringify(ny) !== JSON.stringify(status);
    status = ny;
    if (andet) visKort();
  } catch { nede = true; besked(); return; }
  for (const [cb, slags] of lyttere) send(cb, slags);
}

// --- Kortene ---

function visKort() {
  const vis = Object.keys(MODULER).filter((m) => status.klar.includes(m) && !status.valg.skjult.includes(m));
  const nu = Object.fromEntries([...$("kort").children].map((k) => [k.dataset.modul, k]));
  for (const [m, k] of Object.entries(nu)) if (!vis.includes(m)) k.remove();
  vis.forEach((m, i) => {
    let k = nu[m];
    if (!k) {
      k = document.createElement(`energimoduler-${m}`);
      k.dataset.modul = m;
      k.setConfig({});
    }
    k.hass = { language: sprog, connection };
    if ($("kort").children[i] !== k) $("kort").insertBefore(k, $("kort").children[i] || null);
  });
}

// --- Indstillingerne ---

const tekst = (v) => (v == null ? "" : String(v).replace(".", sprog === "da" ? "," : "."));
/** "1.234,50", "1,234.50", "12 000" og "1,5" -> tal. Tomt giver null, og noget ulæseligt giver NaN. */
export function laesTal(v) {
  const s = String(v).replace(/[\s\u00a0]/g, "").replace(/(kr\.?|km|%)$/i, "");
  if (s === "") return null;
  if (/^\d{1,3}([.,]\d{3})+$/.test(s)) return Number(s.replace(/[.,]/g, ""));
  if (/^\d+([.,]\d+)?$/.test(s)) return Number(s.replace(",", "."));
  if (/^\d{1,3}(\.\d{3})+,\d+$/.test(s)) return Number(s.replace(/\./g, "").replace(",", "."));
  if (/^\d{1,3}(,\d{3})+\.\d+$/.test(s)) return Number(s.replace(/,/g, ""));
  return NaN;
}
const felt = (navn, etiket, v, hjaelp = "", slags = "tal") =>
  `<label>${esc(etiket)}<input name="${navn}" data-slags="${slags}" ${slags === "dato" ? 'type="date"' : 'type="text" inputmode="decimal" autocomplete="off"'} value="${esc(slags === "dato" ? v ?? "" : tekst(v))}">${hjaelp ? `<small>${esc(hjaelp)}</small>` : ""}</label>`;
const valgfelt = (navn, etiket, valg, v, hjaelp = "") =>
  `<label>${esc(etiket)}<select name="${navn}">${valg.map(([id, n]) => `<option value="${esc(id)}"${id === (v ?? "") ? " selected" : ""}>${esc(n)}</option>`).join("")}</select>${hjaelp ? `<small>${esc(hjaelp)}</small>` : ""}</label>`;
const kryds = (navn, etiket, til, note = "") => `<label class="kryds"><input type="checkbox" name="${navn}"${til ? " checked" : ""}><span>${esc(etiket)}${note ? ` <small>${esc(note)}</small>` : ""}</span></label>`;

function mangler(m) {
  if (status.klar.includes(m)) return "";
  if (m === "kommune") return t("Vælg en kommune ovenfor.", "Choose a municipality above.");
  if (m === "oekonomi") return t("Udfyld mindst ét beløb nedenfor.", "Fill in at least one amount below.");
  if (m === "hjemme-ude") return t("Kræver, at bilens målinger siger, om den er hjemme.", "Needs the car's readings to say whether it is at home.");
  return t("Vises, når der kommer målinger.", "Shown once readings arrive.");
}

function tegnForm() {
  const v = status.valg;
  const step = tekster.config_subentries.oekonomi.step.user;
  const [omr, opt] = [tekster.selector.omraade.options, tekster.config.step.user];
  const oek = v.oekonomi;
  const poster = Object.entries(status.poster).map(([g, felter]) => {
    const s = step.sections[g];
    const navne = g === "anskaffelse" ? ["finansiering", "koebspris", "koebsdato", "afskrivning", ...felter] : felter;
    return `<h3>${esc(s.name)}</h3><div class="felter">${navne.map((f) => {
      const [navn, nu, hj] = [`oekonomi.${g}.${f}`, oek[g]?.[f], s.data_description?.[f]?.replace(t("hvis du har valgt en bil ovenfor. ", "if you chose a car above. "), t("hvis bilen sender målinger. ", "if the car sends readings. "))];
      if (f === "finansiering") return valgfelt(navn, s.data[f], Object.entries(tekster.selector.finansiering.options), nu ?? "kontant");
      return felt(navn, `${s.data[f]}${f === "afskrivning" ? " (%)" : f === "koebsdato" ? "" : t(" (kr.)", " (DKK)")}`, nu, hj, f === "koebsdato" ? "dato" : "tal");
    }).join("")}</div>`;
  }).join("");
  const eks = (d) => esc(`curl -H "Content-Type: application/json" -d '${JSON.stringify(d)}' ${location.origin}/api/maaling`);
  $("form").innerHTML = `
    <h2>${t("Elnettet", "The grid")}</h2>
    <div class="felter">
      ${valgfelt("omraade", opt.data.omraade, Object.entries(omr).map(([k, n]) => [k.toUpperCase(), n]), v.omraade)}
      ${felt("tillaeg", `${opt.data.tillaeg} (${t("kr./kWh", "DKK/kWh")})`, v.tillaeg || null, opt.data_description.tillaeg.replace(t("Lad det stå på 0", "Leave it at 0"), t("Lad feltet være tomt", "Leave it empty")))}
      ${valgfelt("kommune", t("Din kommune", "Your municipality"), [["", t("Ingen", "None")], ...KOMMUNER], v.kommune)}
      ${valgfelt("sprog", t("Sprog", "Language"), [["", t("Som browseren", "Same as the browser")], ["da", "Dansk"], ["en", "English"]], v.sprog)}
    </div>
    ${kryds("moms", opt.data.moms, v.moms)}
    <h2>${t("Kort på siden", "Cards on the page")}</h2>
    <div class="felter">${Object.entries(MODULER).map(([m, n]) => kryds(`vis.${m}`, n[sprog], !v.skjult.includes(m), mangler(m))).join("")}</div>
    <h2>${esc(step.title)}</h2>
    <p>${esc(step.description)}</p>
    <div class="felter">${felt("oekonomi.km_aar", `${step.data.km_aar} (km)`, oek.km_aar, step.data_description.km_aar)}</div>
    ${poster}
    <h2>${t("Elmåler og bil", "Electricity meter and car")}</h2>
    <p>${t("Kortene om husstanden og bilens ladninger kræver, at noget sender målerens tal hertil, fx et lille script hvert femte minut. Tallet er tællerens stand i kWh, ikke forbruget siden sidst.", "The cards about your home and the car's charges need something to send the meter's figure here, e.g. a small script every five minutes. The figure is the meter reading in kWh, not the use since last time.")}</p>
    <pre>${eks({ maaler: "hus", kwh: 20001.4 })}\n${eks({ maaler: "bil", kwh: 4120.6, lader: true, hjemme: true })}</pre>
    <p>${t("lader og hjemme er valgfrie. Sender du aldrig hjemme, tæller alle ladninger som hjemme.", "lader (charging) and hjemme (at home) are optional. If you never send hjemme, all charges count as at home.")}</p>
    <div class="felter">
      ${felt("fastprisHus", `${t("Fast elpris, husstand", "Fixed power price, home")} (${t("kr./kWh", "DKK/kWh")})`, v.fastprisHus, t("Valgfri. Tom: elprisen time for time.", "Optional. Empty: the power price hour by hour."))}
      ${felt("fastprisBil", `${t("Fast elpris, bil", "Fixed power price, car")} (${t("kr./kWh", "DKK/kWh")})`, v.fastprisBil, t("Valgfri. Tom: elprisen time for time.", "Optional. Empty: the power price hour by hour."))}
    </div>
    <div class="bund"><button class="knap fyldt">${t("Gem", "Save")}</button><button type="button" class="knap" id="luk">${t("Luk uden at gemme", "Close without saving")}</button><p id="fejl" role="alert"></p></div>`;
  $("luk").onclick = () => aabn(false);
}

function laesForm() {
  const ud = { oekonomi: {}, skjult: [] };
  for (const i of $("form").querySelectorAll("[name]")) {
    let v = i.type === "checkbox" ? i.checked : i.value;
    if (i.dataset.slags === "tal") {
      v = laesTal(v);
      if (Number.isNaN(v)) throw Object.assign(new Error("tal"), { felt: i.name });
    } else if (v === "") v = null;
    const dele = i.name.split(".");
    if (dele[0] === "vis") { if (!v) ud.skjult.push(dele[1]); continue; }
    const sidste = dele.pop();
    dele.reduce((o, d) => (o[d] ??= {}), ud)[sidste] = v;
  }
  ud.tillaeg ??= 0;
  return ud;
}

async function gem(e) {
  e.preventDefault();
  try {
    await kald("/api/indstillinger", laesForm());
    await start();
    aabn(false);
    for (const [cb, slags] of lyttere) send(cb, slags);
  } catch (fejl) {
    const i = fejl.felt && [...$("form").querySelectorAll("[name]")].find((x) => x.name === fejl.felt || x.name.endsWith(`.${fejl.felt}`));
    $("fejl").textContent = i ? t(`Feltet "${i.labels[0].firstChild.textContent}" kan ikke læses.`, `The field "${i.labels[0].firstChild.textContent}" cannot be read.`) : t("Det kunne ikke gemmes. Kører programmet?", "It could not be saved. Is the program running?");
    i?.focus();
  }
}

function aabn(ja) {
  $("form").hidden = !ja;
  $("aabn").setAttribute("aria-expanded", ja);
  $("aabn").hidden = ja;
  if (ja) { tegnForm(); $("form").querySelector("select").focus(); } else { window.scrollTo(0, 0); $("aabn").focus(); }
}

async function start() {
  status = await kald("/api/status");
  sprog = status.valg.sprog || (navigator.language?.startsWith("da") ? "da" : "en");
  document.documentElement.lang = sprog;
  tekster = await kald(`/tekster/${sprog}.json`);
  $("aabn").textContent = t("Indstillinger", "Settings");
  $("flaade").textContent = t("Flåde", "Fleet");
  // Flåden kan kun åbnes på computeren selv.
  $("flaade").hidden = !/^(localhost|127\..*|\[::1\])$/.test(location.hostname);
  visKort();
}

$("aabn").onclick = () => aabn(true);
$("form").addEventListener("submit", gem);
const foerste = async () => { try { await start(); nede = false; besked(); } catch { nede = true; besked(); setTimeout(foerste, 5000); } };
await foerste();
setInterval(hentIgen, HVERT);
document.addEventListener("visibilitychange", hentIgen);
