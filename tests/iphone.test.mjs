import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { byg, fil, MODULER } from "../scripts/iphone.mjs";
import { billeder, koer, tekst } from "./scriptable.mjs";

const NU = Date.parse("2026-12-22T13:20:00Z"); // kl. 14.20 dansk tid
const TIME = 3600000;
const t = (ms) => new Date(ms).toISOString().slice(0, 19);

/** Energinet, som det ser ud ved `nu`: priser i kvarterer, CO2 pr. 5 minutter. */
function energinet({ nu = NU, fra = "2026-12-21T23:00:00Z", timer = 48, pris = (i) => 400 + i * 10, status = 200, mangler = [] } = {}) {
  const start = Date.parse(fra);
  return async (url) => {
    if (status !== 200) return { status, tekst: "Rate limit. Try again in 90 seconds." };
    const u = new URL(url);
    const navn = u.pathname.split("/").pop();
    if (mangler.includes(navn)) return { status: 500, tekst: "fejl" };
    assert.match(u.searchParams.get("filter"), /^\{"PriceArea":\["DK[12]"\]\}$/);
    const raekker = [];
    if (navn === "DayAheadPrices") for (let i = 0; i < timer * 4; i++) raekker.push({ TimeUTC: t(start + i * TIME / 4), DayAheadPriceDKK: pris(Math.floor(i / 4)) });
    if (navn === "CO2Emis") for (let m = start; m <= nu; m += 300000) raekker.push({ Minutes5UTC: t(m), CO2Emission: 120 });
    if (navn === "CO2EmisProg") for (let m = start; m < start + timer * TIME; m += 300000) raekker.push({ Minutes5UTC: t(m), CO2Emission: 90 });
    if (navn === "GenerationProdTypeExchange") raekker.push({ TimeUTC: t(Date.parse("2026-12-22T11:00:00Z")), OffshoreWindPower: 50, OnshoreWindPower: 10, SolarPower: 0, Biomass: 20, Waste: 10, FossilGas: 10 });
    return { status: 200, tekst: JSON.stringify({ records: raekker }) };
  };
}
const kør = (modul, valg = {}) => koer(fil(modul), { nu: NU, svar: energinet(), ...valg });
const alt = (r) => tekst(r.widget);

test("de færdige scripts svarer til kilden", () => {
  for (const m of Object.keys(MODULER)) assert.equal(readFileSync(fil(m), "utf8"), byg(m), "kør node scripts/iphone.mjs");
});

test("prisen nu er med moms, og de billigste 3 timer er fra nu og frem", async () => {
  const r = await kør("elpris", { familie: "medium" });
  // Time 14: (400 + 140) / 1000 * 1,25 = 0,675
  assert.match(alt(r), /0,68 kr\.\/kWh nu/);
  assert.match(alt(r), /Billigst i dag 14–17/);
  assert.equal(r.kald.length, 1);
  assert.ok(r.faerdig);
});

test("CO₂ bruger målingen nu og prognosen for resten", async () => {
  const r = await kør("co2", { familie: "medium" });
  assert.match(alt(r), /120 g CO₂\/kWh nu/);
  assert.match(alt(r), /Grønnest i dag 15–18/);
});

test("affald tæller ikke som vedvarende, og timen står der", async () => {
  const r = await kør("mix", { familie: "large" });
  assert.match(alt(r), /80\s% vedvarende/);
  assert.match(alt(r), /kl\. 12–13/);
  assert.match(alt(r), /Affald 10\s%/);
  assert.doesNotMatch(alt(r), /Sol /);
});

test("hver størrelse kan tegnes, på dansk og engelsk", async () => {
  for (const modul of ["elpris", "co2", "mix"]) {
    for (const familie of ["small", "medium", "large", "accessoryRectangular", "accessoryCircular", "accessoryInline"]) {
      for (const sprog of ["da-DK", "en-GB"]) {
        const r = await kør(modul, { familie, sprog });
        assert.ok(alt(r), `${modul} ${familie}`);
        assert.doesNotMatch(alt(r) + billeder(r.widget).join(""), /undefined|NaN|null/);
        if (sprog === "en-GB") assert.doesNotMatch(alt(r), /Billigst|Grønn|kr\.|vedv|i dag|i morgen/);
      }
    }
  }
});

test("området kan vælges på widgetten", async () => {
  assert.match((await kør("elpris", { parameter: " dk2 " })).kald[0], /DK2/);
  assert.match((await kør("elpris")).kald[0], /DK1/);
});

test("de gemte tal deles, så Energinet ikke kaldes igen med det samme", async () => {
  const lager = new Map();
  assert.equal((await kør("mix", { lager })).kald.length, 4);
  assert.equal((await kør("elpris", { lager })).kald.length, 0);
  assert.equal((await kør("elpris", { lager, parameter: "DK2" })).kald.length, 1);
  assert.equal((await kør("elpris", { lager, nu: NU + 31 * 60000 })).kald.length, 1);
});

test("beder Energinet om en pause, bruges de gemte tal, og der ventes", async () => {
  const lager = new Map();
  await kør("elpris", { lager });
  const senere = NU + TIME;
  const a = await kør("elpris", { lager, nu: senere, svar: energinet({ status: 429 }) });
  assert.equal(a.kald.length, 1);
  assert.match(alt(a), /0,69/);
  assert.equal((await kør("elpris", { lager, nu: senere + 60000 })).kald.length, 0);
  assert.equal((await kør("elpris", { lager, nu: senere + 95000 })).kald.length, 1);
});

test("gamle tal siger, hvornår de er fra", async () => {
  const lager = new Map();
  await kør("elpris", { lager });
  assert.match(alt(await kør("elpris", { lager, nu: NU + 3 * TIME, svar: energinet({ status: 503 }) })), /Fra kl\. 14\.00/);
});

test("uden tal vises en besked i stedet for en tom widget", async () => {
  for (const modul of ["elpris", "co2", "mix", "elpris-90", "co2-90"]) assert.match(alt(await kør(modul, { svar: async () => { throw new Error("intet net"); } })), /Ingen tal fra Energinet/);
});

test("mixet vises, selv om priserne mangler", async () => {
  const r = await kør("mix", { familie: "large", svar: energinet({ mangler: ["DayAheadPrices"] }) });
  assert.match(alt(r), /80\s% vedvarende/);
  assert.match(alt(r), /Billigste time -/);
});

test("før priserne for i morgen er kommet, vises kun i dag", async () => {
  const r = await kør("elpris", { familie: "medium", svar: energinet({ timer: 24 }) });
  assert.doesNotMatch(billeder(r.widget).join(""), /I morgen/);
  assert.match(billeder((await kør("elpris", { familie: "medium" })).widget).join(""), /I morgen/);
});

test("dagen har 23 og 25 timer, når uret stilles", async () => {
  for (const [nu, fra, antal] of [["2027-03-28T10:00:00Z", "2027-03-27T23:00:00Z", 23], ["2026-10-25T10:00:00Z", "2026-10-24T22:00:00Z", 25]]) {
    const r = await kør("elpris", { nu: Date.parse(nu), svar: energinet({ nu: Date.parse(nu), fra, timer: 60 }) });
    assert.equal(billeder(r.widget)[0].match(/<path/g).length, antal);
    assert.match(r.kald[0], new RegExp(`start=${fra.slice(0, 16)}`));
  }
});

test("klokkeslættene står under deres egen søjle", async () => {
  const [b] = billeder((await kør("elpris")).widget);
  const x = Object.fromEntries([...b.matchAll(/<text x="([\d.]+)"[^>]*>(\d\d)</g)].map((m) => [m[2], Number(m[1])]));
  assert.deepEqual(Object.keys(x).sort(), ["00", "06", "12", "18"]);
  assert.ok(Math.abs(x["18"] - 3 * x["06"]) < 0.01 && Math.abs(x["12"] - 2 * x["06"]) < 0.01);
});

test("negative priser kan vises", async () => {
  assert.match(alt(await kør("elpris", { svar: energinet({ pris: () => -80 }) })), /-0,10/);
});

test("et tryk viser forklaringen med kilde og prisens indhold", async () => {
  const r = await kør("elpris", { app: true, valg: 0 });
  assert.match(r.besked.message, /Billigste 3 timer i træk: i dag kl\. 14–17/);
  assert.match(r.besked.message, /Spotpris inkl\. moms, uden transport og afgift/);
  assert.match(r.besked.message, /Energinet, Energi Data Service \(CC BY 4\.0\)/);
  assert.ok(r.vist);
  assert.equal(r.widget, null);
});

test("ingen emojis i scripts", () => {
  for (const m of Object.keys(MODULER)) assert.doesNotMatch(readFileSync(fil(m), "utf8"), /\p{Extended_Pictographic}/u);
});
