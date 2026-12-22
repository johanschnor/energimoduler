// node --test tests/
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";

import { bedsteTime, bedsteVindue, dagNiveau, dansk, datoFor, farver, tegn, timerFor } from "../custom_components/energimoduler/frontend/visning.js";

const NU = Date.parse("2026-12-22T20:10:00Z"); // 21.10 dansk tid
const START = Date.parse("2026-12-21T23:00:00Z");
const timer = (antal = 48) => Array.from({ length: antal }, (_, i) => ({
  tid: new Date(START + i * 3600000).toISOString().replace(".000", ""),
  pris: i === 0 ? 0.1 : i === 30 ? 0.3 : 0.8, co2: i === 40 ? 60 : 120, co2Kilde: i < 22 ? "maalt" : "prognose",
}));
const data = (mere = {}) => ({
  format: 1, omraade: "DK1", hentet: "2026-12-22T20:09:00Z", pris: { moms: true, tillaeg: 0 }, timer: timer(), co2Nu: 131,
  mix: { tid: "2026-12-22T18:00:00Z", kilder: [{ kilde: "vind", andel: 70.5 }, { kilde: "affald", andel: 5.4 }, { kilde: "fossil", andel: 24.1 }], vedvarende: 70.5 },
  snit30: { pris: 1, co2: 100 }, kilde: { navn: "Energinet", url: "https://www.energidataservice.dk", licens: "CC BY 4.0" }, ...mere,
});
const vis = (m, v = {}, d = data()) => tegn(m, d, { sprog: "da", nu: NU, ...v });
const tekst = (h) => h.replace(/<[^>]*>/g, " ").replace(/\s+/g, " ");

test("dage og timer er danske, også når uret stilles", () => {
  assert.deepEqual(dansk("2026-12-22T23:30:00Z"), { dato: "2026-12-23", time: "00" });
  assert.equal(datoFor(Date.parse("2026-10-24T22:30:00Z"), 1), "2026-10-26");
  assert.equal(timerFor(data(), 0, NU).length, 24);
});

test("en time, der er gået, er aldrig den billigste", () => {
  assert.equal(bedsteTime(data(), "pris", NU).tid, "2026-12-23T05:00:00Z");
  assert.match(tekst(vis("mix")), /Billigste time 0,30\skr\. i morgen kl\. 06\.00/);
});

test("vinduet er sammenhængende", () => {
  const v = bedsteVindue(data(), "pris", NU);
  assert.equal(v.fra, "2026-12-23T03:00:00Z");
  const hul = data({ timer: timer().filter((_, i) => i !== 29 && i !== 31) });
  assert.ok(bedsteVindue(hul, "pris", NU).snit > 0.79);
  assert.equal(bedsteVindue(data({ timer: [] }), "pris", NU), null);
});

test("farver: tredjedele, faste grænser og ens værdier", () => {
  const f = farver([1, 2, 3, 4, 5, 6], "pris");
  assert.deepEqual([f(1), f(3), f(6)], ["#16a34a", "#f59e0b", "#dc2626"]);
  assert.equal(farver([1, 1, 1], "pris")(1), "#f59e0b");
  const g = farver([], "co2", true);
  assert.deepEqual([g(75), g(76), g(151)], ["#16a34a", "#f59e0b", "#dc2626"]);
});

test("dagen mod 30 dage", () => {
  assert.equal(dagNiveau(data(), "pris", 0, NU).niveau, "lav");
  assert.equal(dagNiveau(data({ snit30: { pris: null, co2: null } }), "pris", 0, NU), null);
  assert.match(tekst(vis("co2", { mere: true })), /høj CO₂-udledning, 20\s% over snittet/);
  assert.match(tekst(vis("elpris", { mere: true })), /billig, 23\s% under snittet/);
});

test("danske tal bruger komma, engelske punktum", () => {
  assert.match(tekst(vis("mix")), /70,5\s%/);
  assert.doesNotMatch(tekst(vis("mix")), /70\.5/);
  assert.match(tekst(tegn("mix", data(), { sprog: "en", nu: NU })), /70\.5%/);
});

test("affald nævnes som ikke vedvarende, og timen for mixet står der", () => {
  assert.match(tekst(vis("mix", { mere: true })), /opgjort for kl\. 19–20\. Affald tæller ikke/);
  // Uden forklaringen står timen stadig ved titlen, men noter og kilde er væk.
  assert.match(tekst(vis("mix")), /kl\. 19–20/);
  assert.doesNotMatch(tekst(vis("mix")), /Affald tæller|Spotpris|Kilde:/);
});

test("prisen siger, hvad den dækker", () => {
  assert.match(tekst(vis("elpris", { mere: true })), /Spotpris inkl\. moms, uden transport og afgift\./);
  assert.match(tekst(vis("elpris", { mere: true }, data({ pris: { moms: false, tillaeg: 0.5 } }))), /Spotpris uden moms og 0,50\skr\.\/kWh i fast tillæg\./);
});

test("valgt søjle viser tallet, og i morgen før kl. 13 forklares", () => {
  assert.match(tekst(vis("elpris", { valgt: "2026-12-22T20:00:00Z" })), /0,80\skr\.\/kWh kl\. 21\.00/);
  assert.match(tekst(vis("elpris", { dag: 1 }, data({ timer: timer(24) }))), /kommer kl\. ca\. 13/);
});

test("negativ pris tegnes uden at gå i stykker", () => {
  const t = timer(); t[25].pris = -0.2;
  assert.match(vis("elpris", { dag: 1 }, data({ timer: t })), /height:3\.0%/);
  assert.match(tekst(vis("mix", {}, data({ timer: t }))), /-0,20\skr\./);
});

test("tomme svar, fejl og gamle tal siges højt", () => {
  assert.match(tekst(vis("elpris", {}, null)), /Henter/);
  assert.match(tekst(vis("co2", {}, { fejl: "ikke_sat_op" })), /ikke sat op/);
  assert.match(tekst(vis("mix", {}, data({ mix: null }))), /ikke opgjort/);
  assert.match(tekst(vis("elpris", {}, data({ hentet: "2026-12-22T15:00:00Z" }))), /Tallene er fra kl\. 16\.00/);
});

test("overskriften kan ikke smugle HTML ind", () => {
  assert.doesNotMatch(vis("elpris", { titel: "<img src=x>" }), /<img/);
  assert.doesNotMatch(vis("elpris", { titel: "" }), /<h2/);
});

test("ingen emojis eller ikoner", () => {
  const kode = ["visning", "energimoduler"].map((f) => readFileSync(new URL(`../custom_components/energimoduler/frontend/${f}.js`, import.meta.url), "utf8")).join("");
  assert.doesNotMatch(kode, /\p{Extended_Pictographic}/u);
});

test("kortet er kort, indtil man beder om forklaringen", () => {
  const kort = tekst(vis("elpris"));
  assert.match(kort, /^ ?Elpris I dag I morgen 0,80\skr\.\/kWh nu/);
  assert.doesNotMatch(kort, /Tryk|Grøn|snittet|Spotpris|Kilde|time for time/);
  assert.match(kort, /Forklaring/);
  // Samme tal som i nøgletallene: den seneste måling, ikke timens snit.
  assert.match(tekst(vis("co2")), /131 g CO₂\/kWh nu/);
  assert.match(tekst(vis("elpris", { dag: 1 })), /0,78\skr\.\/kWh i snit/);
  assert.match(tekst(vis("co2", { mere: true })), /Grøn:.*Grønneste 3 timer.*Kilde: Energinet/);
});
