# Dataformatet

Alle moduler tegnes ud fra det samme lille stykke JSON. Visningen (`visning.js`) ved ikke, hvor tallene kommer fra, og den, der leverer dem, ved ikke, hvordan de vises. Derfor kan de samme moduler bruges flere steder.

Alle tidspunkter er UTC og timens begyndelse. Dagen er altid dansk.

```json
{
  "format": 1,
  "omraade": "DK1",
  "hentet": "2026-12-22T20:09:00Z",
  "pris": { "moms": true, "tillaeg": 0 },
  "timer": [
    { "tid": "2026-12-21T23:00:00Z", "pris": 0.83, "co2": 141, "co2Kilde": "maalt" }
  ],
  "co2Nu": 143,
  "mix": {
    "tid": "2026-12-22T20:00:00Z",
    "kilder": [{ "kilde": "vind", "andel": 35.8 }],
    "vedvarende": 79.4
  },
  "snit30": { "pris": 0.92, "co2": 105 },
  "kilde": { "navn": "Energinet, Energi Data Service", "url": "https://www.energidataservice.dk", "licens": "CC BY 4.0" }
}
```

| Felt | Betydning |
|---|---|
| `hentet` | Hvornår pris og CO₂ sidst blev hentet. Er det over 2 timer siden, siger modulet det. |
| `pris` | Hvad prisen dækker. `tillaeg` er kr./kWh, som brugeren selv har skrevet. |
| `timer` | I dag og i morgen. `pris` i kr./kWh og `co2` i g/kWh, eller `null`. |
| `co2Kilde` | `maalt` for timer, der er begyndt, `prognose` for resten. |
| `co2Nu` | Seneste måling, eller `null`, hvis den er over 1 time gammel. |
| `mix` | Produktionen i den nyeste time, Energinet har opgjort. `kilde` er `vind`, `sol`, `biomasse`, `vandkraft`, `affald` eller `fossil`. |
| `vedvarende` | Vind, sol, biomasse, biogas og vandkraft. Affald er ikke med. |
| `snit30` | Gennemsnit for de seneste 30 hele dage. |

Mangler der tal, sendes `{ "fejl": "ikke_sat_op" }` eller `{ "fejl": "ingen_data" }`.

## Bilen

De to bilkort får deres eget format fra ladeloggen (`ladelog.py` og `bil.py`):

```json
{
  "format": 1,
  "navn": "Tesla",
  "stedKendt": true,
  "fastpris": null,
  "pris": { "moms": true, "tillaeg": 0 },
  "siden": "2026-03-02T10:00:00Z",
  "maaned": { "maaned": "2026-12", "antal": 9, "kwh": 130.1, "kr": { "sum": 122.3, "kwh": 130.1 }, "co2Kg": { "sum": 12.5, "kwh": 130.1 } },
  "aar": { "aar": 2026, "hjemme": { "antal": 89, "kwh": 1728 }, "ude": { "antal": 11, "kwh": 390 }, "ukendt": { "antal": 0, "kwh": 0 } },
  "ladninger": [{ "start": "2026-12-22T23:21:00Z", "slut": "2026-12-22T23:40:00Z", "kwh": 3.4, "sted": "hjemme", "kr": 5.1, "co2Kg": 0.52, "igang": true }],
  "kilde": { "navn": "Energinet, Energi Data Service", "url": "https://www.energidataservice.dk", "licens": "CC BY 4.0" }
}
```

- `ladninger` er de seneste 20 med den nyeste først. `igang` findes kun på den, der ikke er skrevet i loggen endnu.
- `sted` er `hjemme`, `ude` eller `ukendt`. `stedKendt` er falsk, når bilen ikke har en sensor for stedet; så er alt `hjemme`.
- `kr` og `co2Kg` er `null`, når de ikke kan regnes helt ud. I `maaned` siger `kwh` ved siden af summen, hvor meget den dækker.
- Måned og år følger dansk tid og ladningens start.
- Fejl: `{ "fejl": "ingen_bil" }`.
