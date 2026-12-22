// Laver de tre færdige scripts ud fra iphone/kilde.js: node scripts/iphone.mjs
// Scriptable kan ikke dele kode mellem scripts, så hvert script er en hel fil.
import { readFileSync, writeFileSync } from "node:fs";

const mappe = new URL("../iphone/", import.meta.url);
export const MODULER = { elpris: "Elpris", co2: "CO₂", mix: "Elnettet lige nu" };
export const byg = (modul) => readFileSync(new URL("kilde.js", mappe), "utf8").replace("@TITEL@", MODULER[modul]).replace("@MODUL@", modul);
export const fil = (modul) => new URL(`energimoduler-${modul}.js`, mappe);

if (process.argv[1] === new URL(import.meta.url).pathname) for (const m of Object.keys(MODULER)) writeFileSync(fil(m), byg(m));
