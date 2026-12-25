# Energimoduler

Små moduler til Home Assistant, iPhone og din egen browser, der viser elprisen, CO₂ og hvor strømmen kommer fra i Danmark, og hvad din elbil og dit hjem bruger. Tallene om elnettet hentes direkte fra Energinet, og tallene om bil og hjem kommer fra dine egne sensorer. Du skal ikke bruge en konto eller en nøgle, og intet sendes til andre.

[English below](#english)

![Elpris, CO₂ og Elnettet i Home Assistant](docs/billeder/moduler.png)

| Modul | Viser |
|---|---|
| **Elpris** | Prisen time for time i dag og i morgen, og de billigste 3 timer i træk |
| **CO₂** | CO₂ fra strømmen time for time i dag og i morgen, og de grønneste 3 timer i træk |
| **Elnettet lige nu** | Produktionsmix og fire nøgletal |
| **Mine ladninger** | Månedens ladninger med kWh, pris og CO₂, og de seneste ladninger |
| **Hjemme eller ude** | Hvor stor en del af årets ladninger der var hjemme |
| **Bilens økonomi** | Hvad bilen koster om måneden, om året og pr. km, ud fra dine egne tal |
| **Husstandens elforbrug** | Elmålerens forbrug måned for måned med pris og CO₂, og bilens del af det |
| **Bil og husstand** | CO₂ fra bil og husstand måned for måned, og de måneder, der fylder mest |
| **Hvor grøn er min kommune?** | Hvor meget af kommunens strøm der kom fra dens egen vedvarende energi de seneste 30 dage |
| **Danmarks elforbrug** | Hvem der bruger strømmen, i den seneste uge, Energinet har opgjort |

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
type: custom:energimoduler-elpris   # eller -co2 og -mix
omraade: DK2        # valgfrit: ellers bruges det område, du har sat op først
titel: Strøm i dag  # valgfrit
```

`energimoduler-mix` har desuden `mix: false` og `noegletal: false`, hvis du kun vil se det ene.

De andre kort hedder `-ladninger`, `-hjemme-ude`, `-oekonomi`, `-husstand`, `-aftryk`, `-kommune` og `-danmark`. De bruger ikke `omraade`. De tre om bilen kan have `bil: Navnet`, hvis du har flere biler, og `energimoduler-kommune` skal have kommunens nummer, fx `kommune: "751"`. Vælg den nemmest i kortets indstillinger.

Farverne følger dit tema.

## Din elbil

![Mine ladninger og Hjemme eller ude i Home Assistant](docs/billeder/bil.png)

Modulerne om bilen bruger sensorer, du allerede har i Home Assistant, fra bilen eller ladeboksen. De fører selv en log over ladningerne. Loggen begynder den dag, du tilføjer bilen, og gemmes kun i din Home Assistant.

1. Gå til **Indstillinger**, **Enheder og tjenester**, **Energimoduler**, og vælg **Tilføj bil**.
2. Vælg sensoren med **ladet energi** i kWh. Den må gerne begynde forfra ved hver ladning eller tælle det hele sammen, men ikke begynde forfra hver dag.
3. Vælg eventuelt en sensor for, om bilen **lader nu**, og en for, **hvor bilen er**. Uden den sidste tæller alle ladninger som hjemme, og så giver kortet Hjemme eller ude ikke mening.
4. Skriv eventuelt din egen **faste pris** pr. kWh. Ellers regnes prisen time for time med elprisen.

**Har du en ladeboks fra Clever**, kan du bruge den uofficielle integration [clever-home-assistant](https://github.com/ham-der-udvikleren/clever-home-assistant). Er den sat op, er dens sensorer valgt på forhånd. Den er ikke en del af dette projekt.

Sådan føres loggen:

- En pause på under en time deler ikke ladningen i to. Begynder tælleren forfra ved hver ladning, må pausen være op til et døgn, så smart ladning om natten tæller som én.
- Ladninger ude har ingen pris, fordi ladestanderen bestemmer den. CO₂ regnes altid med tallene for bilens prisområde.
- Fjerner du bilen eller området i Home Assistant, slettes loggen.

## Bilens økonomi

Vælg **Tilføj bilens økonomi** samme sted, som du tilføjer bilen, og skriv de tal, du kender. Alt andet end navnet er valgfrit, og du kan rette tallene bagefter.

- Intet anslås. Et tomt felt tæller ikke med.
- Værditabet er din egen procent af bilens værdi ved ejerårets start. Ved leasing ligger det i ydelsen.
- Vælger du en bil med ladelog, og lader du **Strøm** stå tom, bruges det, ladningerne kostede i den seneste hele måned. Ladninger ude har ingen pris i loggen, så skriv dem under **Ladning ude**.

## Husstanden

![Husstandens elforbrug, Bil og husstand, Hvor grøn er min kommune? og Danmarks elforbrug](docs/billeder/husstand.png)

Vælg **Tilføj elmåler**, og peg på den sensor, der tæller husets forbrug i kWh. Har du solceller, er det den strøm, du køber fra nettet.

- Har Home Assistant fulgt måleren længe, vises de sidste 12 måneders forbrug med det samme. Pris og CO₂ tælles fra den dag, du tilføjer den.
- Har du også tilføjet bilen, vises dens del for sig. Det regnes med, at den lader gennem den samme elmåler, når den er hjemme.
- **Bil og husstand** virker også, hvis du kun har det ene.

## Kommunen og Danmark

De to kort kræver ingen opsætning ud over at vælge kommune. Energinet opgør tallene 9-15 dage efter, så perioden står altid på kortet. Kommunens tal regnes time for time: Overskud fra en blæsende time tæller ikke med i de andre timer.

## Hvad er med i prisen?

Som standard vises spotprisen med moms, uden transport og elafgift. Under **Konfigurer** kan du slå momsen fra eller skrive et fast tillæg pr. kWh. Tarifferne, der skifter i løbet af dagen, er ikke med endnu. Den billigste time kan derfor være en anden, når transporten regnes med.

## Sensorer

Hvert område får fem sensorer, du kan bruge i automatiseringer: elpris, CO₂, vedvarende, billigste time og grønneste time. De to sidste er tidspunkter fra nu og frem.

## Widgets på iPhone og iPad

![Elpris, CO₂ og Elnettet som widgets](docs/billeder/widgets.png)

Widgets til hjemmeskærmen og låseskærmen med den gratis app [Scriptable](https://scriptable.app).

| Script | Viser | Kræver |
|---|---|---|
| [Elpris](https://raw.githubusercontent.com/johanschnor/energimoduler/main/iphone/energimoduler-elpris.js), [CO₂](https://raw.githubusercontent.com/johanschnor/energimoduler/main/iphone/energimoduler-co2.js), [Elnettet](https://raw.githubusercontent.com/johanschnor/energimoduler/main/iphone/energimoduler-mix.js) | I dag og i morgen, time for time, og produktionsmixet | Intet |
| [Elpris, 90 dage](https://raw.githubusercontent.com/johanschnor/energimoduler/main/iphone/energimoduler-elpris-90.js), [CO₂, 90 dage](https://raw.githubusercontent.com/johanschnor/energimoduler/main/iphone/energimoduler-co2-90.js) | Dagens gennemsnit som linje, og fra laveste til højeste time som bånd | Intet |
| [Mine ladninger](https://raw.githubusercontent.com/johanschnor/energimoduler/main/iphone/energimoduler-ladninger.js), [Hjemme eller ude](https://raw.githubusercontent.com/johanschnor/energimoduler/main/iphone/energimoduler-hjemme-ude.js), [Bilens økonomi](https://raw.githubusercontent.com/johanschnor/energimoduler/main/iphone/energimoduler-oekonomi.js) | Det samme som kortene om bilen | Home Assistant eller den lokale udgave |
| [Samlet CO₂](https://raw.githubusercontent.com/johanschnor/energimoduler/main/iphone/energimoduler-aftryk.js), [Samlet kWh](https://raw.githubusercontent.com/johanschnor/energimoduler/main/iphone/energimoduler-forbrug.js) | Bil og husstand måned for måned | Home Assistant eller den lokale udgave |

![Widgets med 90 dage, ladninger og økonomi, med opdigtede tal for bilen](docs/billeder/widgets-flere.png)

1. Hent Scriptable i App Store.
2. Åbn et af scripts i tabellen på din iPhone, og kopiér hele teksten.
3. Åbn Scriptable, tryk på plus, sæt teksten ind, og giv scriptet et navn.
4. Hold fingeren på hjemmeskærmen, vælg **Rediger** og **Tilføj widget**, find **Scriptable**, og vælg en størrelse.
5. Hold fingeren på widgetten, vælg **Rediger widget**, og vælg scriptet under **Script**.

Bor du øst for Storebælt, så skriv `DK2` under **Parameter**. Moms og et fast tillæg pr. kWh vælges øverst i scriptet. Et tryk på widgetten viser farverne, de bedste timer og kilden. iOS bestemmer selv, hvornår widgetten opdateres, typisk hvert kvarter eller sjældnere.

**90 dage:** Kør scriptet én gang i Scriptable, før du laver widgetten. Energinet begrænser, hvor hurtigt man må hente, så CO₂ kan kræve, at du kører det igen efter et par minutter. Derefter hentes kun de nye dage.

**Bil og husstand:** Kræver Energimoduler 0.5.0 eller nyere med bil eller elmåler sat op. Kør scriptet i Scriptable, og skriv adressen på din Home Assistant og en adgangsnøgle. Nøglen laver du i Home Assistant under din profil, **Sikkerhed**, **Langtidsholdbare adgangstokens**. Den giver adgang til hele din Home Assistant og gemmes kun i telefonens nøglering. Du skriver den én gang, og alle scripts deler den. Bruger du den lokale udgave, så start den med `--netvaerk`, skriv dens adresse, og lad nøglen være tom.

En adresse som `homeassistant.local:8123` virker kun på dit eget wi-fi. Ude vises de sidst hentede tal med dato. Har du adgang udefra med `https`, så brug den adresse. Har du flere biler, så skriv bilens navn under **Parameter**.

## Uden Home Assistant

![Modulerne i en browser, med opdigtede tal for bil og hus](docs/billeder/lokal.png)

Et lille program viser de samme kort i browseren på din egen computer eller en Raspberry Pi. Det kræver kun [Python](https://www.python.org/downloads/) 3.9 eller nyere.

1. Hent og pak [ZIP-filen](https://github.com/johanschnor/energimoduler/archive/refs/heads/main.zip) ud.
2. Åbn en terminal i mappen, og kør `python3 lokal/start.py`. På Windows: `py -m pip install tzdata` den første gang, og derefter `py lokal/start.py`.
3. Siden åbner på `http://localhost:8787`. Vælg område, kommune og bilens tal under **Indstillinger**.

Lige efter starten kan nogle kort mangle tal i et minut, fordi Energinet begrænser, hvor hurtigt man må hente.

- **På telefonen eller en skærm i hjemmet:** kør `python3 lokal/start.py --netvaerk`, og åbn den adresse, der bliver skrevet. Der er ingen adgangskode, så alle på dit netværk kan se og rette tallene. Åbn ikke porten ud mod internettet.
- **Start sammen med en Raspberry Pi:** kør `crontab -e`, og tilføj `@reboot python3 /sti/til/energimoduler-main/lokal/start.py --netvaerk --uden-browser`.
- **Dine tal** gemmes i mappen `.energimoduler` i din hjemmemappe. Slet den for at begynde forfra.

### Flåde

![Flådens side med opdigtede biler](docs/billeder/flaade.png)

Vil du kun have flåden, så hent [den lille ZIP](https://johanschnor.github.io/energimoduler/energimoduler-flaade.zip), pak den ud, og dobbeltklik på `Start-Mac.command` eller `Start-Windows.bat`. Python skal være installeret.

Tryk på **Flåde** på siden, og vælg en CSV-fil fra tankkortet, ladeoperatøren eller kørebogen. Du får kWh, liter, km og CO₂ pr. bil for hvert år og hver måned, udviklingen over 12 måneder, scope 1, 2 og 3, og hvor meget af strømmen der var grøn, da bilerne ladede.

- **Tankninger** skal have dato, nummerplade, brændstof og liter. **Ladninger** skal have dato, nummerplade og kWh, og gerne sluttid og adresse. **Kørsel** skal have dato, nummerplade og km eller km-stand. Km-stand kan også stå i de andre filer. Rækkefølgen er ligegyldig, og hedder kolonnerne noget andet, vælger du dem selv på siden.
- Ladninger regnes med elnettets CO₂ i de timer, bilen ladede. Postnummeret i adressen afgør, om det er vest eller øst for Storebælt.
- Under **Ejer og km** vælger du firmabil eller medarbejderens egen, og du kan selv skrive årets km. Firmabiler er scope 1 og 2, medarbejdernes egne biler scope 3.
- **Home Assistant** henter ladningerne selv, når en bil er sat op i Energimoduler 0.6.0 eller nyere. Skriv adressen på din Home Assistant og en langtidsholdbar adgangsnøgle fra din profil, og giv hver bil en nummerplade. Nye ladninger hentes hver halve time og kommer med, når ladningen er helt slut, senest et døgn efter. Står en ladning også i en CSV-fil, gælder filen. Km hentes ikke. Nøglen giver adgang til hele din Home Assistant og ligger ukrypteret i `.energimoduler/flaade.db`, så brug helst en bruger uden administratorrettigheder. Du afbryder ved at fjerne Home Assistant på listen over filer.
- **Rapport** laver et klimaregnskab for et år eller en måned med energi i MWh, scope 1, 2 og 3, måneder, biler, metode og kilder. Den kan printes, gemmes som PDF eller hentes som CSV, også med alle rækker bag tallene.
- Første gang kan tallene for elnettet tage et par minutter, fordi Energinet beder om pauser.
- Den samme række i to filer tælles kun én gang.
- Siden kan kun åbnes på den computer, programmet kører på, også med `--netvaerk`. Nummerplader og ladetider kan være personoplysninger og ligger ukrypteret i `.energimoduler/flaade.db`, så brug kun en computer, som kun de rette har adgang til.

### Elmåler og bil uden Home Assistant

Elpris, CO₂, Elnettet, Bilens økonomi, kommunen og Danmark virker med det samme. Kortene om ladninger og husstanden kræver, at noget sender tællerens stand i kWh, for eksempel et script hvert femte minut:

```
curl -H "Content-Type: application/json" -d '{"maaler":"hus","kwh":20001.4}' http://localhost:8787/api/maaling
curl -H "Content-Type: application/json" -d '{"maaler":"bil","kwh":4120.6,"lader":true,"hjemme":true}' http://localhost:8787/api/maaling
```

`lader` og `hjemme` er valgfrie. Har du ikke sådan et script, er Home Assistant den nemme vej.

## Om tallene

- CO₂ er Energinets målinger for timer, der er begyndt, og Energinets prognose for resten.
- Produktionsmixet er 1-2 timer gammelt eller mere. Kortet skriver, hvilken time det gælder.
- Affald tæller ikke som vedvarende, fordi en del af det er plast og andet fossilt.
- Kilde: [Energinet, Energi Data Service](https://www.energidataservice.dk), CC BY 4.0.

Projektet er ikke lavet af eller for Energinet.

## Udvikling

Tallene og visningen er adskilt af [et fast dataformat](docs/dataformat.md). Kør testene med `python -m pytest` og `node --test tests/*.test.mjs`. Widgetterne rettes i `iphone/kilde`, og `node scripts/iphone.mjs` laver de færdige scripts. Udgaven uden Home Assistant ligger i `lokal` og testes med `python3 tests/lokal_uden_ha.py` og `python3 tests/lokal_flaade.py`. `python3 scripts/flaade_zip.py ud.zip` pakker den lille udgave kun til flåden, og `python3 tests/flaade_zip.py` prøver den.

---

## English

Small modules for Home Assistant, iPhone and your own browser showing the Danish power price, CO₂ and where the power comes from, and what your electric car and home use. The grid figures come straight from Energinet. No account or key is needed, and nothing is sent to anyone else.

Requires Home Assistant 2026.1 or later.

1. In HACS, open the menu at the top right and choose **Custom repositories**.
2. Add `https://github.com/johanschnor/energimoduler` with the type **Integration**.
3. Download **Energimoduler** and restart Home Assistant.
4. Go to **Settings**, **Devices & services**, **Add integration** and choose **Energimoduler**.
5. Choose your area: DK1 is west of the Great Belt, DK2 is east of it.
6. Edit your dashboard, choose **Add card** and search for **Energimoduler**.

The price is the spot price including VAT, without transport and tax. You can turn VAT off or add a fixed amount per kWh under **Configure**. The cards follow your Home Assistant language: Danish, or English for all other languages.

### Your electric car

Choose **Add car** on the Energimoduler page under **Devices & services**, and pick the sensors you already have from the car or the charger: energy charged (kWh, per charge or total, not daily), and optionally whether it is charging and whether it is at home. The integration keeps a charging log from that day, stored only in your Home Assistant, and shows it in **My charges** and **Home or away**. If you have the unofficial [Clever integration](https://github.com/ham-der-udvikleren/clever-home-assistant), its sensors are already selected.

### Car costs, your home, your municipality and Denmark

In the same place you can choose **Add car costs** (your own figures; empty fields are not counted) and **Add electricity meter** (the sensor for the power the house buys, in kWh). If Home Assistant already has statistics for the meter, the last 12 months of use are shown right away. Cost and CO₂ are counted from the day you add it. **How green is my municipality?** and **Denmark's power use** need no setup beyond choosing the municipality. Energinet settles those figures 9-15 days later, so the card always shows the period.

### Widgets on iPhone and iPad

The modules also work as widgets with the free app [Scriptable](https://scriptable.app). Copy one of the scripts in [`iphone`](iphone) (not the folder `kilde`), paste it into a new script in Scriptable, add a Scriptable widget to your Home Screen and choose the script under **Edit Widget**. Write `DK2` under **Parameter** if you live east of the Great Belt.

- `elpris`, `co2` and `mix` show the grid today and tomorrow, and `elpris-90` and `co2-90` the latest 90 days. They need nothing else. Run the 90-day scripts once in Scriptable first; CO₂ may need a second run after a few minutes, because Energinet limits how fast you may fetch.
- `ladninger` (charges), `hjemme-ude` (home or away), `oekonomi` (car costs), `aftryk` (total CO₂) and `forbrug` (total kWh) get your own figures from Home Assistant with Energimoduler 0.5.0 or later, or from the local edition. Run the script in Scriptable and enter the address and a long-lived access token from your Home Assistant profile. The token gives access to your whole Home Assistant and is stored only in the phone's keychain. For the local edition, start it with `--netvaerk` and leave the token empty.

### Without Home Assistant

A small program shows the same cards in the browser on your own computer or a Raspberry Pi. It only needs [Python](https://www.python.org/downloads/) 3.9 or later. Download and unpack the [ZIP file](https://github.com/johanschnor/energimoduler/archive/refs/heads/main.zip), open a terminal in the folder and run `python3 lokal/start.py`. On Windows, run `py -m pip install tzdata` the first time and then `py lokal/start.py`. The page opens at `http://localhost:8787`.

Add `--netvaerk` to open the page from phones and screens on your own network. There is no password, so anyone on the network can see and change the figures. Do not open the port to the internet. Your figures are stored in the folder `.energimoduler` in your home folder. The cards about charges and your home need a script that sends the meter reading; the commands are in the Danish section above and under **Settings** on the page.

**Fleet:** for the fleet only, download [the small ZIP](https://johanschnor.github.io/energimoduler/energimoduler-flaade.zip), unpack it and double-click `Start-Mac.command` or `Start-Windows.bat` (Python must be installed). Otherwise click **Fleet** on the page and choose a CSV file with refuelling (date, number plate, fuel, litres) or charging (date, number plate, kWh, preferably end time and address) or driving (date, number plate, km or odometer). You get kWh, litres, km and CO₂ per car for each year and month, a 12-month trend, scope 1, 2 and 3, and how much of the power was green when the cars charged. Set company or employee-owned under **Owner and km**. **Report** makes a yearly or monthly climate account to print, save as PDF or download as CSV. Charging uses the grid's CO₂ in the hours the car charged. **Home Assistant** on the same page fetches charges every half hour from cars set up in Energimoduler 0.6.0 or later. Enter the address and a long-lived access token, preferably from a user without administrator rights, and give each car a number plate. A charge also found in a CSV file is counted once, from the file. The page can only be opened on the computer running the program, and the data and the token stay there, unencrypted, in `.energimoduler/flaade.db`.

Source: [Energinet, Energi Data Service](https://www.energidataservice.dk), CC BY 4.0. This project is not affiliated with Energinet. Code: MIT.
