import assert from "node:assert/strict";
import test from "node:test";
import { afsnit, csv, csvNoegletal, csvRaekker } from "../lokal/flaade-rapport.js";

const bil = (o) => ({ ejer: "firma", kwh: 0, diesel: 0, benzin: 0, km: null, co2: 0, antal: 1, venter: 0, ukendt: 0, foreloebig: 0, ...o });
const D = {
  periode: "2025", slut: true, lavet: "2026-12-22T20:10:00Z", sprunget: 0,
  energi: { iAlt: 1500, elGroen: 400, elAnden: 100, elUkendt: 0, diesel: 1000, benzin: 0 },
  scope: { 1: 270, 2: 50, 3: 0 }, marked: { co2: 174, faktor: 348.07, aar: 2025 }, el: { firma: 500, privat: 0, dansk: 500 }, liter: {},
  antal: { ladninger: 10, tankninger: 2 }, faktor: { diesel: 2.699, benzin: 2.451 }, braendvaerdi: { diesel: 9.964, benzin: 9.125 },
  ialt: { kwh: 500, diesel: 100, benzin: 0, km: 2000, co2: 320, venter: 0, ukendt: 0, foreloebig: 0 },
  maaneder: [{ maaned: "2025-01", kwh: 500, liter: 0, 1: 0, 2: 50, 3: 0, mangler: 0 }, { maaned: "2025-02", kwh: 0, liter: 100, 1: 270, 2: 0, 3: 0, mangler: 0 }],
  biler: [bil({ plade: "AB12345", diesel: 100, km: 2000, co2: 270 }), bil({ plade: "EL11111", kwh: 500, co2: 50 })],
};
const alt = (d, sprog) => JSON.stringify(afsnit(d, sprog));

test("rapporten har scope, måneder og biler på begge sprog", () => {
  const r = afsnit(D, "da");
  assert.deepEqual(r.afsnit.map((a) => a.titel), ["Energiforbrug, firmabiler", "Udledning efter scope", "Måned for måned", "Biler", "Metode og kilder"]);
  assert.deepEqual(r.afsnit[1].raekker[2].celler, ["Scope 1 og 2 i alt", [0.32, 2], "t CO₂e"]);
  assert.deepEqual(r.afsnit[3].raekker[0].celler, ["AB12345", "Firma", null, [100, 0], [2000, 0], [270, 0], [135, 0]]);
  assert.deepEqual(r.advarsler, ["Der er kun tal for 2 af årets 12 måneder."]);
  assert.ok(!alt(D, "da").includes("Scope 3"));
  assert.ok(!/[æøå]/i.test(alt(D, "en")));
});

test("det, der mangler, bliver sagt", () => {
  const d = { ...D, slut: false, scope: { ...D.scope, 3: 5 }, ialt: { ...D.ialt, venter: 1, ukendt: 1, foreloebig: 3 }, biler: [bil({ plade: "EL11111", ejer: "privat", kwh: 5, km: 10, antal: 2, ukendt: 1, co2: 5 }), bil({ plade: "EL2", kwh: 5, venter: 1 })] };
  const r = afsnit(d, "da");
  assert.equal(r.advarsler.length, 3);
  assert.match(r.advarsler[1], /^\* 2 ladninger har ingen CO₂/);
  // En bil med huller får stjerne og intet tal pr. km.
  assert.deepEqual(r.afsnit[3].raekker.map((x) => [x.celler[0], ...x.celler.slice(-2)]), [["EL11111*", [5, 0], null], ["EL2*", null, null]]);
  assert.ok(r.afsnit[1].raekker.some((x) => x.celler[0].startsWith("Scope 3")));
});

test("CSV passer til regnearket på begge sprog", () => {
  assert.equal(csv([["a;b", 1.5, null, 'x"y']], "da"), '\ufeff"a;b";1,5;;"x""y"\r\n');
  assert.equal(csv([["a", 1.5]], "en"), "\ufeffa,1.5\r\n");
  assert.equal(csv([["=1+1", "@x", "-2", -2]], "da"), "\ufeff'=1+1;'@x;'-2;-2\r\n");
  assert.match(csvNoegletal(D, "Firma A/S", "da"), /^\ufeffFlådens energi og CO₂;Firma A\/S\r\nPeriode;2025\r\n/);
  const r = csvRaekker([
    { plade: "EL1", ejer: "privat", type: "el", start: "2026-07-01T10:00:00Z", slut: "2026-07-01T11:00:00Z", maengde: 10, co2: 1, omraade: "DK1", stand: null, beloeb: null, sted: "Vej 1, 8000", tilstand: "ok" },
    { plade: "EL1", ejer: "firma", type: "km", start: "2026-07-01T10:00:00Z", slut: "", maengde: 10, co2: 0, omraade: null, stand: null, beloeb: null, sted: "", tilstand: "ok" },
  ], "da").split("\r\n");
  assert.equal(r[1], '2026-07-01 12:00;2026-07-01 13:00;EL1;Medarbejder;El;10;kWh;0,1;1;3;DK1;;;"Vej 1, 8000";');
  assert.equal(r[2], "2026-07-01 12:00;;EL1;Firma;Kørsel;10;km;;;;;;;;");
});
