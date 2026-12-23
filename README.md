# Matbeställning

En matapp för familjen: veckans måltider, recept och inköpslista utifrån
butikens erbjudanden, köksutrustning och allergier.

<p>
  <img src="docs/bilder/veckan.png" width="240" alt="Veckan med en middag per dag">
  <img src="docs/bilder/recept.png" width="240" alt="Ett recept med ingredienser, matlådor och steg">
  <img src="docs/bilder/inkop.png" width="240" alt="Inköpslistan med priser och summa">
</p>

Bilderna visar appen i mobilen med påhittad exempeldata. Priser, butiker, konton och
recept är inte riktiga.

**Innehåll:** [Funktioner](#funktioner) · [Starta](#starta) ·
[Docker och portar](#docker-och-portar) · [Databasen](#databasen) ·
[Behörigheter](#behörigheter) ·
[Kopplingar](#kalender-home-assistant-och-mealie) · [Allergier](#allergier) ·
[Uppdatera](#uppdatera) · [Bra att veta](#bra-att-veta) · [Utveckla](#utveckla)

## Funktioner

### Anpassa efter familjen

<p>
  <img src="docs/bilder/familjen.png" width="240" alt="Familjens personer, måltider, dagar och köksutrustning">
  <img src="docs/bilder/butik.png" width="240" alt="Sökning efter butik på ort">
</p>

- Antal vuxna och barn, frukost, lunch och middag, och en till sju dagar.
- Köksutrustning, till exempel spis, ugn, airfryer, fritös och slow cooker.
- Allergier: de 14 som ska märkas ut enligt EU, laktos och egna i fritext.
- Butik: sök på ort, postnummer eller namn.

### Planera veckan

<p>
  <img src="docs/bilder/planera.png" width="240" alt="Formuläret där en ny vecka planeras">
  <img src="docs/bilder/omdome-och-kontroll.png" width="240" alt="Omdöme om maten och kontroll av ingredienser mot allergierna">
</p>

- Appen föreslår en rätt per måltid utifrån butikens erbjudanden. Skriv gärna
  önskemål, till exempel soppa en dag.
- Välj om AI:n ska skapa recepten eller om de ska hämtas från Arla och Köket.
- Byt ut eller ta bort de rätter ni inte vill ha.
- **Matlådor** läggs på varje middag, eller på lunchen om ni inte planerar
  middagar. De går att ändra per rätt.
- Ingredienser som appen är osäker på måste godkännas mot allergierna.

### Handla

<p>
  <img src="docs/bilder/extrapris.png" width="240" alt="Extrapris på en hållbar vara och en vara som delvis finns hemma">
  <img src="docs/bilder/bestall.png" width="240" alt="Sidan för att beställa på nätet">
</p>

- Godkänn veckan, så letar appen upp varorna i butiken och gör en inköpslista
  med antal förpackningar och pris.
- Bocka av tillsammans i affären. Alla ser samma lista.
- Byt till en annan vara, eller lägg till något eget.
- Är en hållbar vara på extrapris föreslår appen att ni köper för tre veckor.
- Beställ på nätet genom att öppna varorna hos butiken. Ni loggar själva in där,
  appen sparar inga butikslösenord.

### Hålla koll på det som finns hemma

<p>
  <img src="docs/bilder/skafferi.png" width="240" alt="Skafferiet med basvaror och mängder">
  <img src="docs/bilder/erbjudanden.png" width="240" alt="Butikens erbjudanden och prislistan">
</p>

- **Skafferiet** ligger under Mer. Basvaror som finns där köps inte in. Tryck på
  Slut om något har tagit slut.
- Basvaror hamnar där när ni bockar av dem, och mängden räknas ner när nästa vecka
  godkänns. Ni kan fylla i mängden själva. Räcker den inte köps bara det som saknas.
- **Rea** visar butikens erbjudanden på mat, sorterade efter avdelning.

### Spara det som var gott

<p>
  <img src="docs/bilder/favoriter.png" width="240" alt="Favoritrecept och rätter som inte föreslås igen">
  <img src="docs/bilder/veckan-morkt.png" width="240" alt="Veckan i mörkt läge">
</p>

- Efter måltiden frågar appen hur maten var. Det som var gott sparas som favorit,
  och det som inte var gott föreslås inte igen.
- Utseendet följer mobilens ljusa eller mörka läge.

### Koppla ihop med annat

<p>
  <img src="docs/bilder/ai.png" width="240" alt="Val av AI-leverantör, modell och månadstak">
  <img src="docs/bilder/kopplingar.png" width="240" alt="Kalenderlänk och koppling till Home Assistant">
</p>

- Välj AI: Claude, OpenAI, Gemini eller en egen modell i Ollama. Sätt ett tak för
  hur mycket som får användas per månad.
- Visa maten i kalendern och i Home Assistant, och skicka recepten till Mealie.
- Egna konton för alla i familjen, som administratör eller familjemedlem.

### Butiker

Willys, Coop, Hemköp, ICA och City Gross. En del butiker har bara
erbjudanden i prisdatan. Då hittas färre varor.

Bakgrund och vägval finns i [planen](docs/plan.md). Varför appen inte loggar in
hos butikerna står i [Beställning och säkerhet](docs/bestallning.md).

## Starta

Du behöver Docker, en gratis nyckel från [Primat](https://primat.nu/konto) och
en AI: Claude, OpenAI, Gemini eller en egen modell i
[Ollama](https://ollama.com). AI-leverantörerna tar betalt per användning, och
ett abonnemang på deras chattapp räcker inte.

```sh
git clone https://github.com/Dinez666/matbest-llnings-app.git
cd matbest-llnings-app
docker compose up -d --build
```

Docker Compose behöver vara version 2.24 eller senare, se `docker compose version`.

Öppna sedan `http://<datorns-ip>:1356` i mobilen, på samma nätverk.

Den som öppnar appen först skapar det första kontot, som blir administratör.
Gör det direkt. Sedan startar en guide med sex steg: nycklar, AI, familjen,
butik, kopplingar (kalender, Home Assistant och Mealie) och användare. Alla steg
går att hoppa över, och guiden kan köras igen under Mer.

Nycklar som redan ligger i `.env` fungerar också, men det som är ifyllt i appen
gäller först.

**På Unraid** finns en färdig mall, med en guide som säger vad som ska fyllas i:
[Matbeställning på Unraid](unraid/README.md).

## Docker och portar

| Vad | Värde |
| --- | --- |
| Port på datorn | `1356`, går att ändra |
| Port i containern | `8000`, ändras inte |
| Tjänstens namn | `matapp` |
| Data | Mappen `data` bredvid `compose.yaml`: `matapp.db` och `kopior` |
| Omstart | Startar själv igen efter omstart av datorn, om Docker gör det |
| Hälsokontroll | `http://<datorns-ip>:1356/halsa` svarar `{"status":"ok"}` |

**Byta port.** Är 1356 upptagen, skapa filen `.env` i mappen med till exempel
`PORT=1357` och kör `docker compose up -d`. Kalenderlänken får då också den nya
porten, så byt den i Home Assistant.

**Trafik ut.** Appen behöver nå `primat.nu`, AI-leverantören och
`world.openfoodfacts.org` på port 443. På hemmanätet når den Mealie (ofta port
`9925`) och Ollama (`11434`), om ni använder dem. Ingen port behöver öppnas i
routern.

**Vanliga kommandon**, från mappen `matbest-llnings-app`:

| Vad | Kommando |
| --- | --- |
| Se om appen kör | `docker compose ps` |
| Läsa loggen | `docker compose logs --tail 50 matapp` |
| Starta om | `docker compose restart` |
| Stoppa, data finns kvar | `docker compose down` |
| **Radera allt** | `docker compose down -v`, och ta sedan bort `data/matapp.db` och `data/kopior` |

## Databasen

Allt som sparas ligger i `data/matapp.db` på datorn, utanför containern. Det
finns kvar när appen uppdateras eller byggs om.

**Annan plats.** Kör `docker compose down`, flytta filerna i `data` till den nya
mappen, skriv till exempel `DATAMAPP=/srv/matapp` i `.env` och kör
`docker compose up -d`. Använd en mapp på datorns egen disk, inte på en
nätverksdisk.

**Säkerhetskopior.** Appen sparar en kopia i `data/kopior` varje gång den
startar, alltså även vid varje uppdatering, och en varje natt efter kl. 3. De tre
senaste behålls, och dessutom den första från var och en av de senaste 14 dagarna.
Kopiera dem gärna till en annan disk.

**Krypterade nycklar.** Nycklarna till Primat, AI och Mealie är krypterade i
databasen och i kopiorna. Krypteringsnyckeln är filen `data/hemlig.nyckel`, som
inte följer med i `kopior`. Spara den gärna separat. Utan den fungerar allt annat,
men nycklarna får fyllas i på nytt. Den som kommer åt hela mappen `data` kan läsa
nycklarna, så dela den inte. Det ni skriver i `.env` krypteras inte.

**Återställa** en kopia, även på en ny dator:

```sh
docker compose down
cp data/kopior/matapp-2026-12-22-2147.db data/matapp.db
docker compose up -d
```

Skapades mappen `data` av Docker ägs filerna av en systemanvändare. Skriv då
`sudo` före `cp`.

**Från en äldre version.** Databasen låg tidigare i Docker-volymen `matdata`.
Den kopieras till `data` vid första starten, och originalet ligger kvar tills ni
kör `docker compose down -v`.

## Behörigheter

| | Administratör | Familjemedlem |
| --- | --- | --- |
| Se veckan, recepten och erbjudandena | ja | ja |
| Bocka av, lägga till och byta varor på listan | ja | ja |
| Spara favoritrecept och ge omdömen | ja | ja |
| Planera, byta rätter och godkänna veckan | ja | nej |
| Ändra familj, allergier, butik och AI | ja | nej |
| Hantera konton | ja | nej |

Har ingen administratör kvar sitt lösenord, kör
`docker compose exec matapp python -m app.aterstall`.

**Använd appen på hemmanätet.** Den skickar lösenord okrypterat om den inte
ligger bakom en proxy med https, så öppna inte porten mot internet.

**Bakom en proxy med https.** Skriv proxyns adress som `FORWARDED_ALLOW_IPS` i
`.env` och kör `docker compose up -d`. Adressen står på raderna i
`docker compose logs matapp` när ni öppnar appen genom proxyn, och ligger den i
Docker kan ni skriva hela nätet, till exempel `172.18.0.0/16`. Då märks
inloggningskakan som säker, kalenderlänken börjar med https och spärren mot
lösenordsgissning ser vem som försöker. Proxyn ska skicka vidare `Host`,
`X-Forwarded-For` och `X-Forwarded-Proto`.

## Kalender, Home Assistant och Mealie

Allt finns under Mer, Kopplingar. Bara godkända veckor skickas vidare.

**Kalender.** Kopiera kalenderlänken till ett program som kan prenumerera på en
ics-adress. Länken är hemlig, fungerar bara på hemmanätet och går att byta ut.
Google Kalender hämtar från internet och når den därför inte.

**Home Assistant.** Lägg till integrationen
[Remote Calendar](https://www.home-assistant.io/integrations/remote_calendar/)
med kalenderlänken och namnet Mat. Visa den med ett kalenderkort. Den hämtas en
gång per dygn. Den här automationen hämtar varje timme:

```yaml
alias: Uppdatera matkalendern
triggers:
  - trigger: time_pattern
    minutes: 5
actions:
  - action: homeassistant.update_entity
    target:
      entity_id: calendar.mat
```

En sensor för dagens middag i `configuration.yaml`, med sensorlänken från
Kopplingar:

```yaml
rest:
  - resource: http://<datorns-ip>:1356/kalender/<nyckel>.json
    scan_interval: 900
    sensor:
      - name: Middag i dag
        value_template: "{{ value_json.idag.middag | default('Inget planerat') }}"
      - name: Middag i morgon
        value_template: "{{ value_json.imorgon.middag | default('Inget planerat') }}"
```

**Mealie.** Fyll i adressen och en nyckel från Mealie under Kopplingar. När en
vecka godkänns läggs recepten och måltiderna in i Mealie, och varje
kalenderinlägg länkar till receptet där. Utan Mealie står hela receptet i
kalenderinlägget. Appen byter bara ut
måltider som den själv har lagt in. Mealies egen integration i Home Assistant
visar också måltiderna, så välj den eller kalenderlänken för att slippa dubbletter.

## Allergier

Appen har tre spärrar: AI:n får veta allergierna, koden kontrollerar varje
ingrediens i förslagen och allt som inte är en ren råvara måste godkännas av en
administratör. Valda varor slås dessutom upp i
[Open Food Facts](https://world.openfoodfacts.org), som kan ge en varning men
aldrig ett klartecken. **Inget av detta ersätter etiketten. Läs den alltid.**

- Inköpslistan märks efter allergierna som gäller just nu, även när de ändras
  efter att listan skapades.
- Står det att allergener inte är kontrollerade saknas varan i Open Food Facts,
  eller så har ingen skrivit in innehållet där.
- **Laktos** stoppar mjölkvaror som inte är laktosfria. **Mjölk** stoppar alla.
- Skriver ni till exempel gluten eller skaldjur i fritext bockas rätt val i.

## Uppdatera

```sh
./uppdatera.sh
```

Skriptet kör `git pull` och `docker compose up -d --build`. I Windows kör du de
två kommandona själv. Databasen finns kvar och kopieras innan den nya versionen
startar.

## Bra att veta

- Godkänner ni samma vecka igen ligger det som redan är köpt kvar som avbockat.
  Behövs det mer av varan hamnar bara resten på listan.
- Tar ni bort alla rätter försvinner veckan också från inköpslistan, kalendern
  och Mealie. Måltider som redan har varit ligger kvar i kalendern.
- Gratisnivån hos Primat ger 2 000 rader per dygn. En stor butik kan ha
  omkring 800 erbjudanden, så appen sparar dem och hämtar på nytt först när en
  fjärdedel har gått ut, eller efter en vecka. En ny vara på prislistan
  använder upp till 10 rader. Sedan sparas namn och förpackning i två månader,
  och bara priset hämtas, på artikelnumret, för en rad per vara. Ett pris som är
  äldre än två veckor förnyas innan det används.
- När ni har mat planerad hämtar appen priser på vanliga varor i förväg, efter
  kl. 22. Kvoten nollställs vid midnatt UTC, så den använder det som är över och
  lämnar 300 rader. Datorn behöver vara på då. Annars finns knappen Hämta priser
  nu under Rea, där det också står när prislistan är fullt uppdaterad.
- AI:n får inga namn. Den får köksutrustning, allergier, antal personer,
  önskemål, favoriträtter, rätter ni inte gillade och butikens erbjudanden.
- Recept från Arla och Köket hämtas från sidornas egna receptdata, en sida i
  taget, och sparas bara i er app med länk till originalet. AI:n väljer bland
  rubrikerna och räknar om mängderna, så en AI behövs ändå. Appen stoppar recept
  som nämner en allergi. ICA släpper inte in automatiska besök, och Coops sidor
  saknar läsbara recept, så de är inte med.
- Månadstaket för AI, 500 000 token från början, ändras under Mer, AI. Sätt
  gärna en gräns även hos leverantören.
- Till AI:n skickas antal personer, allergier, kök, önskemål, rätter, basvaror
  hemma och butikens priser. Namn, lösenord och nycklar skickas inte med i
  frågan. AI-nyckeln går bara till den egna leverantören, för att öppna
  anslutningen, och en lokal AI via Ollama behöver ingen nyckel.
- Lösenord och inloggningar sparas bara som hash. Nycklarna sparas krypterade i
  mappen `data`, aldrig i Git.

## Utveckla

```sh
python -m venv .venv && . .venv/bin/activate
pip install -r requirements-dev.txt
python -m pytest
ruff check .
```

GitHub kör samma sak vid varje ändring, letar efter kända sårbarheter i
beroendena och ser att containern går att bygga och starta. Går allt igenom i
`main` läggs containern upp på `ghcr.io/dinez666/matbest-llnings-app`, där Unraid
hämtar den.

| Var | Vad |
| --- | --- |
| `app/main.py` | Startar appen, kräver inloggning och visar felsidor |
| `app/sidor/` | Sidorna, en fil per område |
| `app/veckan.py` | Veckans plan, från förslag till inköpslista |
| `app/tjanster.py` | Det som sidorna delar, till exempel databasen och AI:n |
| `app/allergier.py` | Allergispärrarna |
| `app/templates/`, `app/static/` | Mallar, utseende och skript |
| `unraid/` | Mallen för Unraid och guiden till den |

Det appen använder direkt står i `requirements.in`. Alla versioner, även av det
som följer med på köpet, är låsta i `requirements.txt`. Ändra i den första och
uppdatera den andra:

```sh
pip install uv
uv pip compile --universal --python-version 3.13 --no-header requirements.in -o requirements.txt
```

`steg1/` innehåller testet som visade att Primats data räcker.

## Licens

Koden har [MIT-licensen](LICENSE). Prisdata från
[primat.nu](https://primat.nu) och recepten från Arla och Köket omfattas inte.
Ikonerna är
[Material Symbols](https://github.com/google/material-design-icons) av Google,
Apache License 2.0.
