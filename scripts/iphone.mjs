// Laver de færdige scripts ud fra iphone/kilde: node scripts/iphone.mjs
// Scriptable kan ikke dele kode mellem scripts, så hvert script er en hel fil.
import { readFileSync, writeFileSync } from "node:fs";

const mappe = new URL("../iphone/", import.meta.url);
const OMRAADE = `const OMRAADE = "DK1"; // DK1 er vest for Storebælt, DK2 er øst for. Kan også skrives under Parameter på widgetten.\n`;
const PRIS = `const MOMS = true; // false: prisen vises uden moms\nconst TILLAEG = 0; // fast beløb i kr. pr. kWh, fx 0.95 til transport og afgift\n`;
const DAGE = "const DAGE = 90; // 7 til 90\n";
const NET = ["Tal: Energinet, Energi Data Service, CC BY 4.0. Hentes direkte, uden konto.", ["faelles", "energinet"]];
const HJEM = ["Tal: din egen Home Assistant eller den lokale udgave af Energimoduler.", ["faelles", "hjem"]];

/** [titel, hvor tallene kommer fra, valg øverst i scriptet, egen fil] */
const SCRIPTS = {
  elpris: ["Elpris", NET, OMRAADE + PRIS, "net"],
  co2: ["CO₂", NET, OMRAADE + PRIS, "net"],
  mix: ["Elnettet lige nu", NET, OMRAADE + PRIS, "net"],
  "elpris-90": ["Elpris de seneste 90 dage", NET, OMRAADE + PRIS + DAGE, "udvikling"],
  "co2-90": ["CO₂ de seneste 90 dage", NET, OMRAADE + DAGE, "udvikling"],
  ladninger: ["Mine ladninger", HJEM],
  "hjemme-ude": ["Hjemme eller ude", HJEM],
  oekonomi: ["Bilens økonomi", HJEM],
  aftryk: ["Bil og husstand, CO₂", HJEM],
  forbrug: ["Bil og husstand, kWh", HJEM],
};
export const MODULER = Object.fromEntries(Object.entries(SCRIPTS).map(([m, [titel]]) => [m, titel]));
const del = (navn) => readFileSync(new URL(`kilde/${navn}.js`, mappe), "utf8");

export function byg(modul) {
  const [titel, [tal, filer], valg, egen] = SCRIPTS[modul];
  return `// Energimoduler: ${titel} som widget på iPhone og iPad. Kræver appen Scriptable.
// https://github.com/johanschnor/energimoduler · MIT
// ${tal}
${valg ? `\n// --- Dine valg ---\n${valg}// -----------------\n` : ""}
const MODUL = "${modul}";

${[...filer, ...(egen ? [egen] : [])].map(del).join("\n")}`;
}
export const fil = (modul) => new URL(`energimoduler-${modul}.js`, mappe);

if (process.argv[1] === new URL(import.meta.url).pathname) for (const m of Object.keys(MODULER)) writeFileSync(fil(m), byg(m));
