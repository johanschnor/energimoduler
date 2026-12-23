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
