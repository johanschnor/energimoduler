// Flådens rapport: samme indhold på siden, på print og i CSV. Tallene regnes i flaade.py.

const lokale = (sprog) => (sprog === "da" ? "da-DK" : "en-GB");
export const talTekst = (v, d, sprog) => new Intl.NumberFormat(lokale(sprog), { minimumFractionDigits: d, maximumFractionDigits: d }).format(v);
const periodeNavn = (p, sprog) => {
  if (p.length === 4) return p;
  const s = new Date(`${p}-15T12:00:00Z`).toLocaleDateString(lokale(sprog), { month: "long", year: "numeric" });
  return s[0].toUpperCase() + s.slice(1);
};

/**
 * Rapportens afsnit: [{ titel, hoved, raekker: [{ celler: [tekst | [tal, decimaler] | null], slags? }], note? }].
 * slags er "fed" (en sum) eller "ind" (heraf).
 */
export function afsnit(d, sprog) {
  const t = (da, en) => (sprog === "da" ? da : en);
  const f = (v, dec) => talTekst(v, dec, sprog);
  const { energi: e, scope: s, marked: m, liter: l, el, antal } = d;
  const mwh = (navn, kwh, slags = "ind") => ({ celler: [navn, [kwh / 1000, 2], "MWh"], slags });
  const ton = (navn, kg, slags) => ({ celler: [navn, [kg / 1000, 2], "t CO₂e"], slags });
  const hoved = [t("Nøgletal", "Figure"), t("Værdi", "Value"), t("Enhed", "Unit")];
  const privat = d.biler.some((b) => b.ejer === "privat");
  const mangler = d.ialt.venter + d.ialt.ukendt;
  const ud = [
    {
      titel: t("Energiforbrug, firmabiler", "Energy use, company cars"), hoved,
      raekker: [
        mwh(t("Energi i alt", "Total energy"), e.iAlt, "fed"),
        ...(el.firma ? [mwh(t("El, vedvarende", "Electricity, renewable"), e.elGroen), mwh(t("El, ikke vedvarende", "Electricity, non-renewable"), e.elAnden)] : []),
        ...(e.elUkendt > 0.5 ? [mwh(t("El, ikke fordelt", "Electricity, not split"), e.elUkendt)] : []),
        ...(e.diesel ? [mwh("Diesel", e.diesel)] : []),
        ...(e.benzin ? [mwh(t("Benzin", "Petrol"), e.benzin)] : []),
      ],
      note: t("El er fordelt time for time efter elnettets andel af vind, sol, vand og biomasse, hvor og hvornår bilerne ladede. Affald tæller som ikke vedvarende.", "Electricity is split hour by hour by the grid's share of wind, sun, water and biomass where and when the cars charged. Waste counts as non-renewable.")
        + (e.elUkendt > 0.5 ? t(" Ikke fordelt er ladning uden for Danmark eller i timer uden tal.", " Not split is charging outside Denmark or in hours without figures.") : ""),
    },
    {
      titel: t("Udledning efter scope", "Emissions by scope"), hoved,
      raekker: [
        ton(t("Scope 1, brændstof i firmabiler", "Scope 1, fuel in company cars"), s["1"]),
        ton(t("Scope 2, el i firmabiler, lokationsbaseret", "Scope 2, electricity in company cars, location-based"), s["2"]),
        ton(t("Scope 1 og 2 i alt", "Scope 1 and 2 in total"), s["1"] + s["2"], "fed"),
        ...(el.dansk ? [ton(t("Til sammenligning: scope 2, markedsbaseret", "For comparison: scope 2, market-based"), m.co2)] : []),
        ...(privat ? [ton(t("Scope 3, kategori 6, medarbejdernes egne biler", "Scope 3, category 6, employees' own cars"), s["3"])] : []),
      ],
      note: [
        t("Ejede og leasede biler er firmabiler og hører til scope 1 og 2, uanset hvor de lades.", "Owned and leased cars are company cars and belong to scope 1 and 2, wherever they are charged."),
        privat && t("Scope 3 vises for sig og er ikke lagt til scope 1 og 2.", "Scope 3 is shown separately and is not added to scope 1 and 2."),
        el.dansk && t(`Markedsbaseret er ${f(el.dansk / 1000, 2)} MWh ladet i Danmark ganget med ${f(m.faktor, 2)} g CO₂e/kWh fra Energinets generelle eldeklaration for ${m.aar}. Har virksomheden en elaftale med oprindelsesgarantier, gælder elhandlerens egen deklaration i stedet.`, `Market-based is ${f(el.dansk / 1000, 2)} MWh charged in Denmark times ${f(m.faktor, 2)} g CO₂e/kWh from Energinet's general electricity declaration for ${m.aar}. If the company has a power contract with guarantees of origin, the supplier's own declaration applies instead.`),
      ].filter(Boolean).join(" "),
    },
  ];
  const kg = (v) => [v, 0];
  if (d.maaneder.length > 1) {
    const kol = [["kwh", "kWh", d.ialt.kwh], ["liter", t("Liter", "Litres"), d.ialt.diesel + d.ialt.benzin], ["1", t("Scope 1, kg", "Scope 1, kg"), s["1"]], ["2", "Scope 2, kg", s["2"]], ["3", "Scope 3, kg", privat]].filter(([, , v]) => v);
    ud.push({
      titel: t("Måned for måned", "Month by month"), hoved: [t("Måned", "Month"), ...kol.map(([, n]) => n)],
      raekker: d.maaneder.map((x) => ({ celler: [periodeNavn(x.maaned, sprog) + (x.mangler ? "*" : ""), ...kol.map(([k]) => kg(x[k]))] })),
    });
  }
  const harKm = d.ialt.km > 0;
  const [harEl, harL] = [d.ialt.kwh > 0, d.ialt.diesel + d.ialt.benzin > 0];
  ud.push({
    titel: t("Biler", "Cars"),
    hoved: [t("Nummerplade", "Number plate"), t("Ejer", "Owner"), ...(harEl ? ["kWh"] : []), ...(harL ? [t("Liter", "Litres")] : []), ...(harKm ? ["Km"] : []), "kg CO₂e", ...(harKm ? [t("g pr. km", "g per km")] : [])],
    raekker: d.biler.map((b) => {
      const uden = b.venter + b.ukendt;
      return { celler: [b.plade + (uden ? "*" : ""), b.ejer === "privat" ? t("Medarbejder", "Employee") : t("Firma", "Company"), ...(harEl ? [b.kwh ? kg(b.kwh) : null] : []), ...(harL ? [b.diesel + b.benzin ? kg(b.diesel + b.benzin) : null] : []),
        ...(harKm ? [b.km ? kg(b.km) : null] : []), b.antal && uden < b.antal ? kg(b.co2) : null, ...(harKm ? [b.km && b.co2 && !uden ? kg((1000 * b.co2) / b.km) : null] : [])] };
    }),
    note: harKm ? t("Km er skrevet ind, eller kommer fra ture eller km-stand i filerne.", "Km were entered by hand or come from trips or odometer readings in the files.") : "",
  });
  ud.push({
    titel: t("Metode og kilder", "Method and sources"),
    note: [
      t(`Grundlag: ${f(antal.ladninger || 0, 0)} ladninger og ${f(antal.tankninger || 0, 0)} tankninger fra ${d.biler.length} biler, lagt ind fra virksomhedens egne filer.`, `Basis: ${f(antal.ladninger || 0, 0)} charges and ${f(antal.tankninger || 0, 0)} refuellings from ${d.biler.length} cars, added from the company's own files.`),
      harEl && t("El: Hver ladnings kWh er fordelt jævnt på de timer, den varede, og ganget med elnettets CO₂ i samme time og landsdel (Energinet, CO2Emis) med tillæg for metan og lattergas (Energinet, DeclarationGridEmission, 125 %-metoden). Mangler en time, bruges de nærmeste. Vedvarende andel: Energinet, DeclarationGridmix.", "Electricity: each charge's kWh are spread evenly over the hours it lasted and multiplied by the grid's CO₂ in the same hour and region (Energinet, CO2Emis) plus methane and nitrous oxide (Energinet, DeclarationGridEmission, 125% method). If an hour is missing, the nearest are used. Renewable share: Energinet, DeclarationGridmix."),
      antal.udenSlut && t(`${f(antal.udenSlut, 0)} ladninger har ingen sluttid og er regnet i den time, de startede.`, `${f(antal.udenSlut, 0)} charges have no end time and are counted in the hour they started.`),
      harL && t(`Brændstof: ${f(d.faktor.diesel, 3)} kg CO₂e pr. liter diesel og ${f(d.faktor.benzin, 3)} pr. liter benzin. Energiindhold ${f(d.braendvaerdi.diesel, 3)} og ${f(d.braendvaerdi.benzin, 3)} kWh pr. liter. Energistyrelsens standardfaktorer for rapporteringsåret 2025, med tillæg for metan og lattergas efter IPCC 2006. Iblandet biobrændstof er ikke trukket fra.`, `Fuel: ${f(d.faktor.diesel, 3)} kg CO₂e per litre of diesel and ${f(d.faktor.benzin, 3)} per litre of petrol. Energy content ${f(d.braendvaerdi.diesel, 3)} and ${f(d.braendvaerdi.benzin, 3)} kWh per litre. The Danish Energy Agency's standard factors for reporting year 2025, plus methane and nitrous oxide per IPCC 2006. Blended biofuel is not deducted.`),
      t("Produktion af biler, brændstof og strøm før forbrug er ikke med. Rapporten er ikke gennemgået af en revisor.", "Producing cars, fuel and upstream energy is not included. The report has not been reviewed by an auditor."),
    ].filter(Boolean).join("\n"),
  });
  const advarsler = [
    !d.slut && t(`Rapporten er lavet ${new Date(d.lavet).toLocaleDateString(lokale(sprog), { timeZone: "Europe/Copenhagen", day: "numeric", month: "long", year: "numeric" })}, før perioden er slut.`, `The report was made on ${new Date(d.lavet).toLocaleDateString(lokale(sprog), { timeZone: "Europe/Copenhagen", day: "numeric", month: "long", year: "numeric" })}, before the end of the period.`),
    mangler && t(`* ${f(mangler, 0)} ladninger har ingen CO₂ endnu og er ikke med i udledningen. Den rigtige udledning er højere.`, `* ${f(mangler, 0)} charges have no CO₂ yet and are not included in the emissions. The true figure is higher.`),
    d.ialt.foreloebig && t(`${f(d.ialt.foreloebig, 0)} ladninger er foreløbige, fordi Energinet ikke har opgjort metan og lattergas endnu.`, `${f(d.ialt.foreloebig, 0)} charges are provisional, because Energinet has not finalised methane and nitrous oxide yet.`),
    d.periode.length === 4 && d.slut && d.maaneder.length < 12 && t(`Der er kun tal for ${d.maaneder.length} af årets 12 måneder.`, `There are figures for only ${d.maaneder.length} of the year's 12 months.`),
  ].filter(Boolean);
  return { titel: t("Flådens energi og CO₂", "Fleet energy and CO₂"), periode: periodeNavn(d.periode, sprog), advarsler, afsnit: ud };
}

/** Dansk Excel vil have semikolon og komma, engelsk omvendt. BOM får æ, ø og å med. */
export function csv(raekker, sprog) {
  const [skil, komma] = sprog === "da" ? [";", ","] : [",", "."];
  const celle = (v) => {
    if (v == null) return "";
    if (typeof v === "number") return String(Number(v.toFixed(6))).replace(".", komma);
    // Tekst fra filerne må ikke kunne blive til en formel i regnearket.
    const s = /^[=+\-@\t\r]/.test(v) ? `'${v}` : v;
    return /["\r\n;,]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
  };
  return `\ufeff${raekker.map((r) => r.map(celle).join(skil)).join("\r\n")}\r\n`;
}
export function csvNoegletal(d, navn, sprog) {
  const r = afsnit(d, sprog);
  const ud = [[r.titel, navn || ""], [sprog === "da" ? "Periode" : "Period", r.periode], ...r.advarsler.map((a) => [a])];
  for (const a of r.afsnit) {
    ud.push([], [a.titel]);
    if (a.hoved) ud.push(a.hoved);
    for (const x of a.raekker || []) ud.push(x.celler.map((c) => (Array.isArray(c) ? c[0] : c)));
    if (a.note) ud.push(...a.note.split("\n").map((n) => [n]));
  }
  return csv(ud, sprog);
}
export function csvRaekker(raekker, sprog) {
  const t = (da, en) => (sprog === "da" ? da : en);
  const tid = (iso) => (iso ? new Date(iso).toLocaleString("sv-SE", { timeZone: "Europe/Copenhagen" }).slice(0, 16) : null);
  const type = { el: t("El", "Electricity"), diesel: "Diesel", benzin: t("Benzin", "Petrol"), km: t("Kørsel", "Driving"), stand: t("Km-stand", "Odometer") };
  const enhed = { el: "kWh", diesel: t("liter", "litres"), benzin: t("liter", "litres"), km: "km", stand: "km" };
  const tilstand = { ok: "", venter: t("venter", "waiting"), foreloebig: t("foreløbig", "provisional"), ukendt: t("ingen tal", "no figures") };
  return csv([
    [t("Start", "Start"), t("Slut", "End"), t("Nummerplade", "Number plate"), t("Ejer", "Owner"), "Type", t("Mængde", "Quantity"), t("Enhed", "Unit"), t("kg CO2e pr. enhed", "kg CO2e per unit"), "kg CO2e", "Scope", t("Prisområde", "Price area"), t("Km-stand", "Odometer"), t("Beløb", "Amount"), t("Sted", "Place"), t("Bemærkning", "Remark")],
    ...raekker.map((r) => {
      const forbrug = r.type !== "km" && r.type !== "stand";
      return [tid(r.start), tid(r.slut), r.plade, r.ejer === "privat" ? t("Medarbejder", "Employee") : t("Firma", "Company"), type[r.type], r.maengde, enhed[r.type], forbrug && r.co2 != null ? r.co2 / r.maengde : null, forbrug ? r.co2 : null, forbrug ? (r.ejer === "privat" ? 3 : r.type === "el" ? 2 : 1) : null, r.omraade, r.stand, r.beloeb, r.sted, tilstand[r.tilstand]];
    }),
  ], sprog);
}

// --- Siden ---

async function start() {
  const { esc } = await import("./visning.js");
  const $ = (id) => document.getElementById(id);
  const hent = async (sti) => { const r = await fetch(sti); const d = await r.json(); if (!r.ok) throw Object.assign(new Error(d.fejl), d); return d; };
  let sprog = navigator.language?.startsWith("da") ? "da" : "en";
  const t = (da, en) => (sprog === "da" ? da : en);
  const periode = new URLSearchParams(location.search).get("periode") || "";
  let status, d;
  try {
    status = await hent("api/status");
    sprog = status.valg.sprog || sprog;
    d = await hent(`api/flaade/rapport?periode=${encodeURIComponent(periode)}`);
  } catch (fejl) {
    $("fejl").textContent = fejl.fejl === "ingen_raekker" ? t("Læg en fil ind på flådens side først.", "Add a file on the fleet page first.") : t("Rapporten kan ikke hentes. Kører programmet?", "The report cannot be fetched. Is the program running?");
  }
  document.documentElement.lang = sprog;
  $("tilbage").textContent = t("Til flåden", "To the fleet");
  for (const [id, da, en] of [["csv1", "Nøgletal som CSV", "Key figures as CSV"], ["csv2", "Alle rækker som CSV", "All rows as CSV"], ["print", "Print eller gem som PDF", "Print or save as PDF"]]) {
    $(id).textContent = t(da, en);
    $(id).hidden = !d;
  }
  $("navn").hidden = !d;
  if (!d) return;
  $("navn").placeholder = t("Virksomhedens navn", "Company name");
  $("navn").setAttribute("aria-label", $("navn").placeholder);
  try { $("navn").value = localStorage.getItem("flaade-navn") || ""; } catch { /* gemmes så ikke */ }
  const r = afsnit(d, sprog);
  const celle = (c) => (c == null ? "–" : Array.isArray(c) ? talTekst(...c, sprog) : esc(c));
  const tegn = () => {
    document.title = [t("Flåderapport", "Fleet report"), $("navn").value, d.periode].filter(Boolean).join(" ");
    $("rapport").innerHTML = `<h1>${esc(r.titel)}</h1><p>${[$("navn").value, r.periode].filter(Boolean).map(esc).join(", ")}</p>
      ${r.advarsler.length ? `<div class="adv">${r.advarsler.map((a) => `<p style="color:inherit">${esc(a)}</p>`).join("")}</div>` : ""}
      ${r.afsnit.map((a) => `<h2>${esc(a.titel)}</h2>${a.raekker ? `<div class="rul"><table><thead><tr>${a.hoved.map((h) => `<th scope="col">${esc(h)}</th>`).join("")}</tr></thead><tbody>${a.raekker.map((x) => `<tr${x.slags ? ` class="${x.slags}"` : ""}>${x.celler.map((c) => `<td>${celle(c)}</td>`).join("")}</tr>`).join("")}</tbody></table></div>` : ""}${a.note ? `<p class="note">${esc(a.note)}</p>` : ""}`).join("")}
      <p class="note" style="margin-top:1.5rem">${t("Lavet", "Made")} ${new Date(d.lavet).toLocaleDateString(lokale(sprog), { timeZone: "Europe/Copenhagen", day: "numeric", month: "long", year: "numeric" })} ${t("med", "with")} Energimoduler ${esc(status.version)}. ${t("Eldata", "Electricity data")}: Energinet, CC BY 4.0.</p>`;
    $("rapport").hidden = false;
  };
  tegn();
  $("navn").oninput = () => { tegn(); try { localStorage.setItem("flaade-navn", $("navn").value); } catch { /* gemmes så ikke */ } };
  const gem = (navn, tekst) => {
    const a = document.createElement("a");
    a.href = URL.createObjectURL(new Blob([tekst], { type: "text/csv;charset=utf-8" }));
    a.download = `${navn}-${d.periode}.csv`;
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 1000);
  };
  $("print").onclick = () => window.print();
  $("csv1").onclick = () => gem(t("flaade-noegletal", "fleet-figures"), csvNoegletal(d, $("navn").value, sprog));
  $("csv2").onclick = async () => {
    try { gem(t("flaade-raekker", "fleet-rows"), csvRaekker((await hent(`api/flaade/raekker?periode=${d.periode}`)).raekker, sprog)); $("fejl").textContent = ""; } catch { $("fejl").textContent = t("Rækkerne kan ikke hentes. Kører programmet?", "The rows cannot be fetched. Is the program running?"); }
  };
}
if (typeof document !== "undefined") await start();
