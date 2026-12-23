// Widgetterne med de seneste 90 dage og med tal fra hjemmet.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { fil } from "../scripts/iphone.mjs";
import { billeder, koer, tekst } from "./scriptable.mjs";

const NU = Date.parse("2026-12-22T13:20:00Z");
const TIME = 3600000;
const FAMILIER = ["small", "medium", "large", "accessoryRectangular", "accessoryCircular", "accessoryInline"];
const alt = (r) => tekst(r.widget);
const iso = (ms) => new Date(ms).toISOString().slice(0, 19);

/** Energinet med én række i timen: 500 kr./MWh om dagen og 1.500 kl. 17-01 dansk vintertid. CO2 er 100 og 200. */
const energinet = (nu, { status = () => 200, pris = (t) => (t.getUTCHours() >= 16 ? 1500 : 500) } = {}) => {
  let nr = 0;
  return async (url) => {
    const s = status(nr++);
    if (s !== 200) return { status: s, tekst: "Try again in 60 seconds" };
    const u = new URL(url);
    const [fra, til] = ["start", "end"].map((k) => Date.parse(`${u.searchParams.get(k)}Z`));
    const priser = u.pathname.endsWith("DayAheadPrices");
    const records = [];
    for (let t = fra; t < Math.min(til, priser ? Infinity : nu); t += TIME) records.push(priser ? { TimeUTC: iso(t), DayAheadPriceDKK: pris(new Date(t)) } : { Minutes5UTC: iso(t), CO2Emission: new Date(t).getUTCHours() >= 16 ? 200 : 100 });
    return { status: 200, tekst: JSON.stringify({ records }) };
  };
};
const dage = (modul, valg = {}) => koer(fil(modul), { nu: NU, svar: energinet(valg.nu ?? NU), ...valg });

test("90 dage: dagens snit, hele perioden og alle størrelser på begge sprog", async () => {
  for (const modul of ["elpris-90", "co2-90"]) for (const familie of FAMILIER) for (const sprog of ["da-DK", "en-GB"]) {
    const r = await dage(modul, { familie, sprog });
    assert.doesNotMatch(alt(r) + billeder(r.widget).join(""), /undefined|NaN|null/);
    if (sprog === "en-GB") assert.doesNotMatch(alt(r), /dage|snit|kr\.|i dag/);
  }
  const p = alt(await dage("elpris-90", { familie: "medium" }));
  // 16 timer à 500 og 8 à 1.500: 833 kr./MWh, 1,04 med moms.
  assert.match(p, /90 dage/);
  assert.match(p, /1,04 kr\.\/kWh i snit i dag/);
  const b = billeder((await dage("elpris-90", { familie: "medium" })).widget)[0];
  assert.match(b, />okt</);
  assert.match(b, />nov</);
});

test("90 dage: færdige dage hentes kun én gang", async () => {
  const lager = new Map();
  assert.equal((await dage("co2-90", { lager })).kald.length, 3);
  assert.equal((await dage("co2-90", { lager })).kald.length, 0);
  const r = await dage("co2-90", { lager, nu: NU + 4 * TIME });
  assert.equal(r.kald.length, 1);
  assert.match(r.kald[0], /start=2026-12-21T23:00&end=2026-12-22T23:00/);
  // Næste dag er både i går og i dag åbne.
  assert.match((await dage("co2-90", { lager, nu: NU + 24 * TIME })).kald[0], /start=2026-12-21T23:00&end=2026-12-23T23:00/);
});

test("90 dage: beder Energinet om en pause, vises det hentede, og resten kommer senere", async () => {
  const lager = new Map();
  const a = await dage("co2-90", { lager, svar: energinet(NU, { status: (i) => (i ? 429 : 200) }) });
  assert.match(alt(a), /30 dage/);
  assert.equal((await dage("co2-90", { lager, nu: NU + 30000 })).kald.length, 0);
  const b = await dage("co2-90", { lager, nu: NU + 90000 });
  assert.equal(b.kald.filter((u) => u.includes("start=2026-12-21")).length, 1);
  assert.match(alt(b), /90 dage/);
});

test("90 dage: negative priser og sommertid", async () => {
  const nu = Date.parse("2026-11-05T12:00:00Z");
  const r = await dage("elpris-90", { nu, familie: "medium", svar: energinet(nu, { pris: () => -100 }) });
  assert.match(alt(r), /-0,13/);
  assert.doesNotMatch(billeder(r.widget)[0], /NaN/);
  assert.match(alt(r), /90 dage/);
});

// --- Hjemmet ---

const BIL = {
  format: 1, stedKendt: true, siden: "2026-10-01T10:00:00Z",
  maaned: { maaned: "2026-12", antal: 7, kwh: 227, kr: { sum: 214, kwh: 227 }, co2Kg: { sum: 20.4, kwh: 227 } },
  aar: { aar: 2026, hjemme: { antal: 21, kwh: 680 }, ude: { antal: 5, kwh: 162 }, ukendt: { antal: 0, kwh: 0 } },
  ladninger: Array.from({ length: 9 }, (_, i) => ({ start: iso(NU - i * 72 * TIME) + "Z", slut: iso(NU + 3 * TIME - i * 72 * TIME) + "Z", kwh: 32.4, sted: i % 3 ? "hjemme" : "ude", kr: i % 3 ? 35.64 : null, co2Kg: 2.9 })),
};
const HUS = {
  format: 1, harMaaler: true, bilSiden: "2026-10-01T10:00:00Z",
  maaneder: ["2026-09", "2026-10", "2026-11", "2026-12"].map((maaned, i) => ({ maaned, samletKwh: { hus: 200, bil: i ? 100 + i : null }, aftryk: i ? { husKg: 20, bilKg: 10 + i, helt: i > 1 } : null })),
};
const OEKONOMI = {
  format: 1, udfyldt: true, prMaaned: 3476, prAar: 41709, prKm: 2.78, kmAar: 15000,
  grupper: [["anskaffelse", 3071], ["drift", 405], ["vedligehold", 0], ["forsikring", 500]].map(([gruppe, kr]) => ({ gruppe, kr, poster: kr ? [{ post: "x", kr }] : [] })),
};
const SVAR = { bil: BIL, husstand: HUS, oekonomi: OEKONOMI };
const HJEM = ["ladninger", "hjemme-ude", "oekonomi", "aftryk", "forbrug"];
const ring = (adresse = "http://homeassistant.local:8123", noegle = "hemmelig") => new Map([["energimoduler-hjem", JSON.stringify({ adresse, noegle })]]);
const server = (aendret = {}) => async (url) => ({ status: 200, tekst: JSON.stringify({ ...SVAR, ...aendret }[url.split("?")[0].split("/").pop()]) });
const hjem = (modul, valg = {}) => koer(fil(modul), { nu: NU, svar: server(), ring: ring(), ...valg });

test("hjemmet: alle størrelser på begge sprog", async () => {
  for (const modul of HJEM) for (const familie of FAMILIER) for (const sprog of ["da-DK", "en-GB"]) {
    const r = await hjem(modul, { familie, sprog });
    assert.ok(alt(r), `${modul} ${familie}`);
    assert.doesNotMatch(alt(r) + billeder(r.widget).join(""), /undefined|NaN|null|Invalid/);
    if (sprog === "en-GB") assert.doesNotMatch(alt(r), /hjemme|ladning|kr\.|måned|Bilen|pr\./i, `${modul} ${familie}`);
  }
});

test("hjemmet: tallene er dem, kortene får", async () => {
  assert.match(alt(await hjem("ladninger")), /227 kWh 7 ladninger 214\skr\. 20,4 kg CO₂/);
  assert.match(alt(await hjem("hjemme-ude", { familie: "medium" })), /81\s% af ladningerne var hjemme/);
  assert.match(alt(await hjem("oekonomi", { familie: "medium" })), /2,78\skr\. pr\. km.*3\.476\skr\. om måneden/);
  assert.match(alt(await hjem("aftryk", { familie: "medium" })), /33,0 kg CO₂ i december/);
  assert.match(alt(await hjem("forbrug", { familie: "medium" })), /303 kWh i december/);
});

test("hjemmet: en pris, der ikke dækker alt, er mindst", async () => {
  const bil = { ...BIL, maaned: { ...BIL.maaned, kr: { sum: 100, kwh: 90 } } };
  assert.match(alt(await hjem("ladninger", { svar: server({ bil }) })), /mindst 100\skr\./);
});

test("hjemmet: nøglen sendes kun i hovedet, og bilen kan vælges", async () => {
  const r = await hjem("ladninger", { parameter: "Min bil" });
  assert.equal(r.kald[0], "http://homeassistant.local:8123/api/energimoduler/bil?bil=Min%20bil");
  assert.equal(r.kaldt[0].headers.Authorization, "Bearer hemmelig");
  assert.equal(r.kaldt[0].allowInsecureRequest, true);
  assert.equal((await hjem("ladninger", { ring: ring("https://x.ui.nabu.casa") })).kaldt[0].allowInsecureRequest, false);
  assert.equal((await hjem("ladninger", { ring: ring("http://pi.local:8787", "") })).kaldt[0].headers, undefined);
  for (const v of r.lager.values()) assert.doesNotMatch(v, /hemmelig/);
});

test("hjemmet: uden forbindelse bruges de gemte tal med dato, men ikke fra en anden adresse", async () => {
  const lager = new Map();
  await hjem("ladninger", { lager });
  const nede = { lager, nu: NU + 5 * TIME, svar: async () => { throw new Error("nede"); } };
  assert.match(alt(await hjem("ladninger", nede)), /Fra 14\.20.*227/);
  assert.match(alt(await hjem("ladninger", { ...nede, ring: ring("http://andet.local") })), /Kan ikke få fat i dine tal/);
});

test("hjemmet: en forkert nøgle prøves ikke igen og igen", async () => {
  const lager = new Map();
  const svar = async () => ({ status: 401, tekst: "" });
  assert.match(alt(await hjem("ladninger", { lager, svar })), /Adgangsnøglen virker ikke/);
  assert.equal((await hjem("aftryk", { lager, svar })).kald.length, 0);
});

test("hjemmet: hver fejl siger, hvad man skal gøre", async () => {
  assert.match(alt(await hjem("ladninger", { ring: new Map() })), /Åbn scriptet/);
  assert.match(alt(await hjem("ladninger", { svar: async () => ({ status: 404, tekst: "" }) })), /0\.5\.0/);
  assert.match(alt(await hjem("ladninger", { svar: server({ bil: { fejl: "ingen_bil" } }) })), /Tilføj bilen/);
  assert.match(alt(await hjem("forbrug", { svar: server({ husstand: { fejl: "ingen_maaler" } }) })), /elmåler/);
  assert.match(alt(await hjem("oekonomi", { svar: server({ oekonomi: { ...OEKONOMI, udfyldt: false } }) })), /Skriv bilens tal/);
});

test("hjemmet: forbindelsen gemmes i nøgleringen, og adressen tjekkes", async () => {
  const forbind = async (adresse, noegle = "ny", foer = new Map()) => {
    const r = await hjem("ladninger", { app: true, ring: foer, valg: foer.size ? [1, 0, -1] : [0, -1], felter: [adresse, noegle] });
    return [foer.has("energimoduler-hjem") ? JSON.parse(foer.get("energimoduler-hjem")) : null, r];
  };
  const [ok, r] = await forbind(" homeassistant.local:8123/lovelace ");
  assert.deepEqual(ok, { adresse: "http://homeassistant.local:8123", noegle: "ny" });
  assert.match(r.besked.message, /Hentet 22\. dec\.,? .*fra http:\/\/homeassistant\.local:8123/);
  assert.equal((await forbind("https://min.duckdns.org"))[0].adresse, "https://min.duckdns.org");
  assert.equal((await forbind("min.duckdns.org"))[0].adresse, "https://min.duckdns.org");
  assert.equal((await forbind("192.168.1.20:8787", ""))[0].adresse, "http://192.168.1.20:8787");
  for (const daarlig of ["http://min.duckdns.org", "http://8.8.8.8", "http://10.ond.dk", "http://10.0.0.1@ond.dk", "", "to ord"]) assert.equal((await forbind(daarlig))[0], null, daarlig);
  // Den gamle nøgle følger ikke med til en ny adresse.
  assert.equal((await forbind("homeassistant.local:8123", "", ring()))[0].noegle, "hemmelig");
  assert.equal((await forbind("https://andet.dk", "", ring()))[0].noegle, "");
});

test("ingen emojis", () => {
  for (const m of [...HJEM, "elpris-90", "co2-90"]) assert.doesNotMatch(readFileSync(fil(m), "utf8"), /\p{Extended_Pictographic}/u);
});
