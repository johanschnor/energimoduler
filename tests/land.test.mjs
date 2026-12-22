// Husstand, økonomi, kommune og Danmarks elforbrug.
import assert from "node:assert/strict";
import { test } from "node:test";

import { KOMMUNER, tegn } from "../custom_components/energimoduler/frontend/visning.js";

const kilde = { navn: "Energinet", url: "https://www.energidataservice.dk", licens: "CC BY 4.0" };
const tekst = (m, d, v = {}) => tegn(m, d, { sprog: "da", ...v }).replace(/<[^>]*>/g, " ").replace(/\s+/g, " ").replace(/ ([.,])/g, "$1");

const maaned = (m, mere = {}) => ({ maaned: m, kwh: 400, bilKwh: 100, kr: { sum: 600, kwh: 400 }, co2Kg: { sum: 40, kwh: 400 }, aftryk: { husKg: 30, bilKg: 12, helt: true }, ...mere });
const hus = (mere = {}) => ({
  format: 1, harMaaler: true, siden: "2026-10-05T10:00:00Z", bilSiden: "2026-10-05T10:00:00Z", fastpris: null, pris: { moms: true, tillaeg: 0 }, kilde,
  maaneder: [
    maaned("2026-09", { bilKwh: null, kr: { sum: null, kwh: 0 }, co2Kg: { sum: null, kwh: 0 }, aftryk: null }),
    maaned("2026-10", { kr: { sum: 450, kwh: 300 }, co2Kg: { sum: 30, kwh: 300 }, aftryk: { husKg: 20, bilKg: 10, helt: false } }),
    maaned("2026-11", { aftryk: { husKg: 50, bilKg: 11.5, helt: true } }),
    maaned("2026-12"),
  ], ...mere,
});

test("husstanden: måneden nu, og en valgt måned", () => {
  const t = tekst("husstand", hus());
  assert.match(t, /december 2026/);
  assert.match(t, /Forbrug 400 kWh hele husstanden Pris 600 kr\. 1,50 kr\.\/kWh CO₂ 40,0 kg 100 g\/kWh Bilen hjemme 25 % 100 kWh/);
  assert.match(t, /Huset Bilen hjemme Forklaring ▼/);
  const sep = tekst("husstand", hus(), { valgt: "2026-09", mere: true });
  assert.match(sep, /september 2026 .*Pris - CO₂ - Bilen hjemme - /);
  assert.match(sep, /Pris og CO₂ er talt fra 5\. oktober 2026\..*Bilen er talt fra 5\. oktober 2026/);
  assert.match(tekst("husstand", hus(), { valgt: "2026-10", mere: true }), /Prisen for oktober 2026 dækker 300 af 400 kWh/);
});

test("husstanden uden bil nævner ikke bilen", () => {
  const d = hus({ bilSiden: null });
  d.maaneder = d.maaneder.map((m) => ({ ...m, bilKwh: null, aftryk: m.aftryk && { ...m.aftryk, bilKg: null } }));
  assert.doesNotMatch(tekst("husstand", d, { mere: true }), /[Bb]il|NaN|null|undefined/);
  assert.doesNotMatch(tekst("aftryk", d, { mere: true }).replace("Bil og husstand", ""), /[Bb]il|NaN|null|undefined/);
});

test("aftrykket: den største måned, top tre og det, der mangler", () => {
  const t = tekst("aftryk", hus(), { mere: true });
  assert.match(t, /61,5 kg CO₂ størst i november 2026/);
  assert.match(t, /november 2026 61,5 kg Hus 50,0 · Bil 11,5 december 2026 42,0 kg Hus 30,0 · Bil 12,0 CO₂ er regnet/); // oktober er ikke talt helt
  assert.match(t, /mangler for en del af forbruget i oktober 2026,/);
  assert.match(tekst("aftryk", hus(), { valgt: "2026-12" }), /42,0 kg CO₂ december 2026/);
  assert.match(tekst("aftryk", hus({ harMaaler: false })), /61,5/);
});

test("uden måler eller tal siger kortet, hvad der mangler", () => {
  assert.match(tekst("husstand", hus({ harMaaler: false })), /Tilføj din elmåler under Indstillinger/);
  assert.match(tekst("aftryk", { fejl: "ingen_maaler" }), /Tilføj din elmåler/);
  assert.match(tekst("oekonomi", { fejl: "ingen_oekonomi" }), /Tilføj bilens økonomi/);
  assert.match(tekst("kommune", { fejl: "ingen_kommune" }), /Vælg din kommune i kortets/);
  const nul = maaned("2026-12", { kwh: 0, bilKwh: null, aftryk: null });
  assert.match(tekst("husstand", hus({ maaneder: [nul] })), /Intet forbrug endnu/);
  assert.match(tekst("aftryk", hus({ maaneder: [nul] })), /Intet CO₂ endnu/);
});

const oek = (mere = {}) => ({
  format: 1, navn: "Tesla", harBil: true, udfyldt: true, leasing: false, prMaaned: 5000, prAar: 60000, prKm: 3, kmAar: 20000,
  maaltStroem: { maaned: "2026-11", kr: 250, kwh: 200, kwhUdenPris: 40 },
  grupper: [
    { gruppe: "anskaffelse", kr: 4000, poster: [{ post: "vaerditab", kr: 3900 }, { post: "finansiering_kr", kr: 100 }] },
    { gruppe: "drift", kr: 250, poster: [{ post: "stroem", kr: 250 }] },
    { gruppe: "vedligehold", kr: 0, poster: [] },
    { gruppe: "forsikring", kr: 750, poster: [{ post: "forsikring", kr: 750 }] },
  ], ...mere,
});

test("økonomien: måned, år og km, og posterne bagefter", () => {
  const t = tekst("oekonomi", oek());
  assert.match(t, /5\.000 kr\. om måneden Køb og finansiering 4\.000 kr\. Drift 250 kr\. Forsikring 750 kr\. Om året: 60\.000 kr\. · pr\. km: 3,00 kr\./);
  assert.doesNotMatch(t, /Vedligeholdelse|Værditab/);
  const m = tekst("oekonomi", oek(), { mere: true });
  assert.match(m, /Værditab 3\.900 kr\. Renter og gebyrer 100 kr\./);
  assert.match(m, /ladelog for november 2026: 200 kWh\. 40 kWh af dem har ingen pris/);
  assert.match(tekst("oekonomi", oek({ leasing: true }), { mere: true }), /Leasingydelse 100 kr\./);
  assert.match(tekst("oekonomi", oek({ udfyldt: false })), /ingen tal endnu/);
});

const kom = { format: 1, kommune: "710", andel: 38.4, kwhPrDag: 1234567, kilde, dage: [{ dato: "2026-11-13", kwh: 1, veKwh: 1, andel: 4.5 }, { dato: "2026-12-12", kwh: 1, veKwh: 1, andel: 81.2 }] };

test("kommunen: perioden står altid på kortet", () => {
  const t = tekst("kommune", kom);
  assert.match(t, /13\. nov\.?–12\. dec\.? 38 % af strømmen i Favrskov/);
  assert.match(tekst("kommune", kom, { valgt: "2026-11-13" }), /4,5 % 13\. nov/);
  assert.match(tekst("kommune", kom, { mere: true }), /1,2 mio\. kWh om dagen/);
});

test("alle 98 kommuner er der, og kun én gang", () => {
  assert.equal(new Set(KOMMUNER.map(([nr]) => nr)).size, 98);
  assert.deepEqual([KOMMUNER[0][1], KOMMUNER.at(-1)[1]], ["Albertslund", "Aarhus"]);
});

test("Danmark: ugen, forbrugerne og resten bagefter", () => {
  const d = {
    format: 1, fra: "2026-12-06", til: "2026-12-12", dage: 7, kwhPrDag: 112345678, elvarme: 43.4, kilde,
    forbrugere: [{ navn: "Erhverv", kwh: 60, andel: 60 }, { navn: "Privat", kwh: 32, andel: 32 }, { navn: "Offentlig forvaltning, undervisning og sundhed", kwh: 8, andel: 8 }],
    regioner: [{ navn: "Region Midtjylland", kwh: 5, andel: 26 }], boliger: [{ navn: "Etageejendom", kwh: 5, andel: 12 }],
  };
  const t = tekst("danmark", d);
  assert.match(t, /6\. dec\.?–12\. dec\.? 112,3 mio\. kWh om dagen i snit Erhverv 60 % Private hjem 32 % Det offentlige 8 %/);
  assert.doesNotMatch(t, /Midtjylland/);
  assert.match(tekst("danmark", d, { mere: true }), /Midtjylland 26 % .*Lejligheder 12 % .*43 % af hjemmenes strøm.*7 hele døgn/);
  assert.match(tekst("danmark", d, { mere: true, sprog: "en" }), /Central Jutland 26% .*Flats 12%/);
});
