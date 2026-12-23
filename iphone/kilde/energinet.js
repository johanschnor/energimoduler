// Energinet, for det valgte område.
const BASE = "https://api.energidataservice.dk/dataset";
const valgt = String(args.widgetParameter || "").toUpperCase().match(/DK[12]/);
const omraade = valgt ? valgt[0] : OMRAADE;

async function kald(datasaet, fra, til, mere = "") {
  const t = (ms) => new Date(ms).toISOString().slice(0, 16);
  const filter = encodeURIComponent(JSON.stringify({ PriceArea: [omraade] }));
  const r = new Request(`${BASE}/${datasaet}?start=${t(fra)}${til ? `&end=${t(til)}` : ""}&timezone=UTC&filter=${filter}${mere || "&limit=10000"}`);
  r.timeoutInterval = 12;
  const tekst = await r.loadString();
  if (r.response.statusCode === 429) {
    const s = Number((/try again in\s+(\d+)/i.exec(tekst) || [])[1]) || 60;
    gem("pause", { til: Date.now() + Math.min(s, 3600) * 1000 });
  }
  if (r.response.statusCode !== 200) throw new Error(`${datasaet}: ${r.response.statusCode}`);
  return JSON.parse(tekst).records || [];
}
