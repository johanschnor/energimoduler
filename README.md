# Energimoduler

Små moduler til Home Assistant, der viser elprisen, CO₂ og hvor strømmen kommer fra i Danmark. Tallene hentes direkte fra Energinet. Du skal ikke bruge en konto eller en nøgle, og intet sendes til andre.

[English below](#english)

![De tre moduler i Home Assistant](docs/billeder/moduler.png)

| Modul | Viser |
|---|---|
| **Elpris** | Prisen time for time i dag og i morgen, og de billigste 3 timer i træk |
| **CO₂** | CO₂ fra strømmen time for time i dag og i morgen, og de grønneste 3 timer i træk |
| **Elnettet lige nu** | Produktionsmix og fire nøgletal |

Tryk på en søjle for at se tallet for timen. Under **Forklaring** står farverne, de bedste timer, hvad prisen dækker, og kilden.

## Installation

Kræver Home Assistant 2026.1 eller nyere.

1. Åbn HACS, vælg menuen øverst til højre og **Brugerdefinerede repositories**.
2. Indsæt `https://github.com/johanschnor/energimoduler`, vælg typen **Integration**, og tilføj.
3. Find **Energimoduler** i HACS, og hent den. Genstart Home Assistant.
4. Gå til **Indstillinger**, **Enheder og tjenester**, **Tilføj integration**, og vælg **Energimoduler**.
5. Vælg dit område: DK1 er vest for Storebælt, DK2 er øst for.
6. Åbn dit dashboard, vælg **Rediger**, **Tilføj kort**, og søg efter **Energimoduler**.

Uden HACS: kopiér mappen `custom_components/energimoduler` til `config/custom_components/`, og fortsæt fra trin 4 efter en genstart.

## Kortene

Kortene kan sættes op i brugerfladen eller i YAML:

```yaml
type: custom:energimoduler-elpris   # eller -co2 eller -mix
omraade: DK2        # valgfrit: ellers bruges det område, du har sat op først
titel: Strøm i dag  # valgfrit
```

`energimoduler-mix` har desuden `mix: false` og `noegletal: false`, hvis du kun vil se det ene.

Farverne følger dit tema.

## Hvad er med i prisen?

Som standard vises spotprisen med moms, uden transport og elafgift. Under **Konfigurer** kan du slå momsen fra eller skrive et fast tillæg pr. kWh. Tarifferne, der skifter i løbet af dagen, er ikke med endnu. Den billigste time kan derfor være en anden, når transporten regnes med.

## Sensorer

Hvert område får fem sensorer, du kan bruge i automatiseringer: elpris, CO₂, vedvarende, billigste time og grønneste time. De to sidste er tidspunkter fra nu og frem.

## Om tallene

- CO₂ er Energinets målinger for timer, der er begyndt, og Energinets prognose for resten.
- Produktionsmixet er 1-2 timer gammelt eller mere. Kortet skriver, hvilken time det gælder.
- Affald tæller ikke som vedvarende, fordi en del af det er plast og andet fossilt.
- Kilde: [Energinet, Energi Data Service](https://www.energidataservice.dk), CC BY 4.0.

Projektet er ikke lavet af eller for Energinet.

## Udvikling

Tallene og visningen er adskilt af [et fast dataformat](docs/dataformat.md). Kør testene med `python -m pytest` og `node --test tests/*.test.mjs`.

---

## English

Small Home Assistant modules showing the Danish power price, CO₂ and where the power comes from. The figures come straight from Energinet. No account or key is needed, and nothing is sent to anyone else.

Requires Home Assistant 2026.1 or later.

1. In HACS, open the menu at the top right and choose **Custom repositories**.
2. Add `https://github.com/johanschnor/energimoduler` with the type **Integration**.
3. Download **Energimoduler** and restart Home Assistant.
4. Go to **Settings**, **Devices & services**, **Add integration** and choose **Energimoduler**.
5. Choose your area: DK1 is west of the Great Belt, DK2 is east of it.
6. Edit your dashboard, choose **Add card** and search for **Energimoduler**.

The price is the spot price including VAT, without transport and tax. You can turn VAT off or add a fixed amount per kWh under **Configure**. The cards follow your Home Assistant language: Danish, or English for all other languages.

Source: [Energinet, Energi Data Service](https://www.energidataservice.dk), CC BY 4.0. This project is not affiliated with Energinet. Code: MIT.
