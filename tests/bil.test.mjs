// Bilens to kort.
import assert from "node:assert/strict";
import { test } from "node:test";

import { tegn } from "../custom_components/energimoduler/frontend/visning.js";

const ladning = (dag, mere = {}) => ({ start: `2026-12-${dag}T21:05:00Z`, slut: `2026-12-${dag}T23:40:00Z`, kwh: 21.4, sted: "hjemme", kr: 18.2, co2Kg: 2.31, ...mere });
const data = (mere = {}) => ({
  format: 1, navn: "Tesla", stedKendt: true, fastpris: null, siden: "2026-03-02T10:00:00Z", pris: { moms: true, tillaeg: 0 },
  maaned: { maaned: "2026-12", antal: 9, kwh: 214, kr: { sum: 143.1, kwh: 170 }, co2Kg: { sum: 18.6, kwh: 214 } },
  aar: { aar: 2026, hjemme: { antal: 83, kwh: 1600 }, ude: { antal: 12, kwh: 520 }, ukendt: { antal: 0, kwh: 0 } },
  ladninger: [ladning(22, { igang: true }), ladning(20, { sted: "ude", kr: null }), ladning(18), ladning(16), ladning(14)],
  kilde: { navn: "Energinet", url: "https://www.energidataservice.dk", licens: "CC BY 4.0" }, ...mere,
});
const tekst = (m, d = data(), v = {}) => tegn(m, d, { sprog: "da", ...v }).replace(/<[^>]*>/g, " ").replace(/\s+/g, " ");

test("mine ladninger: måneden og de tre seneste", () => {
  const t = tekst("ladninger");
  assert.match(t, /december 2026/);
  assert.match(t, /Ladet 214 kWh 24 kWh i snit Pris 143 kr\. 0,84 kr\.\/kWh CO₂ 18,6 kg 87 g\/kWh/);
  assert.match(t, /tirs?\.? 22\. dec\.? 22\.05– Lader nu 21,4 kWh Hjemme · 18,20 kr\. · 2,3 kg CO₂/);
  assert.match(t, /20\. dec\.? 22\.05–00\.40 21,4 kWh Ude · 2,3 kg CO₂/);
  assert.equal(t.match(/21,4 kWh/g).length, 3);
  assert.match(t, /Vis flere ▼/);
  assert.doesNotMatch(t, /dækker/);
});

test("mine ladninger: flere og forklaringen", () => {
  const t = tekst("ladninger", data(), { mere: true });
  assert.equal(t.match(/21,4 kWh/g).length, 5);
  assert.match(t, /Månedens pris dækker 170 af 214 kWh/);
  assert.match(t, /Ladninger ude har ingen pris/);
  assert.match(tekst("ladninger", data({ fastpris: 2.5 }), { mere: true }), /din faste pris på 2,50 kr\.\/kWh/);
});

test("uden sted og tal vises der ikke noget forkert", () => {
  const t = tekst("ladninger", data({ stedKendt: false, maaned: { maaned: "2026-12", antal: 0, kwh: 0, kr: { sum: null, kwh: 0 }, co2Kg: { sum: null, kwh: 0 } }, ladninger: [ladning("02", { kr: null, co2Kg: null })] }));
  assert.match(t, /Ladninger 0 denne måned Ladet 0 kWh Pris - CO₂ - /);
  assert.doesNotMatch(t, /NaN|null|undefined|Hjemme/);
  assert.match(t, /Forklaring ▼/);
});

test("hjemme eller ude", () => {
  const t = tekst("hjemme-ude", data(), { mere: true });
  assert.match(t, /87 % af ladningerne i 2026 var hjemme/);
  assert.match(t, /Hjemme 83 ladninger · 1\.600 kWh Ude 12 ladninger · 520 kWh/);
  assert.match(t, /Målt i kWh er 75 % ladet hjemme\. Loggen begyndte 2\. marts\./);
  const ude = tekst("hjemme-ude", data({ aar: { aar: 2026, hjemme: { antal: 1, kwh: 10 }, ude: { antal: 3, kwh: 90 }, ukendt: { antal: 1, kwh: 5 } } }), { mere: true });
  assert.match(ude, /75 % af ladningerne i 2026 var ude/);
  assert.match(ude, /Hjemme 1 ladning · .*Ukendt sted 1 ladning .*Målt i kWh er 90 % ladet ude\. Ladninger med ukendt sted/);
});

test("tomme tilstande siger, hvad man skal gøre", () => {
  const nul = { antal: 0, kwh: 0 };
  assert.match(tekst("ladninger", data({ ladninger: [] })), /Ingen ladninger endnu\. Loggen begyndte 2\. marts/);
  assert.match(tekst("hjemme-ude", data({ stedKendt: false })), /ingen sensor for stedet/);
  assert.match(tekst("hjemme-ude", data({ aar: { aar: 2026, hjemme: nul, ude: nul, ukendt: { antal: 2, kwh: 9 } } })), /ikke stedet for årets 2 ladninger/);
  assert.match(tekst("ladninger", { fejl: "ingen_bil" }), /Bilen er ikke fundet/);
  assert.match(tekst("ladninger", null), /Henter/);
});

test("engelsk", () => {
  assert.match(tekst("ladninger", data(), { sprog: "en" }), /My charges December 2026 .*Cost DKK 143 DKK 0\.84\/kWh/);
  assert.match(tekst("hjemme-ude", data(), { sprog: "en" }), /87% of charges in 2026 were at home/);
});
