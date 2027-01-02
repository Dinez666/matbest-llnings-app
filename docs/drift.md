# Installation och drift

[Till README](../README.md)

[Docker och portar](#docker-och-portar) · [Uppdatera](#uppdatera) · [Databasen](#databasen) ·
[Behörigheter](#behörigheter) · [Säkerhet på nätverket](#säkerhet-på-nätverket)

Det här gäller Docker Compose. För Unraid och Home Assistant finns egna guider:
[Unraid](../unraid/README.md) och [Home Assistant](../homeassistant/DOCS.md).

## Docker och portar

Docker Compose behöver vara version 2.24 eller senare, se `docker compose version`.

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

**Trafik ut.** Appen behöver nå `primat.nu` eller `api.prej.app`, AI-leverantören och
`world.openfoodfacts.org` på port 443. På hemmanätet når den Mealie (ofta port
`9925`), Home Assistant (`8123`) och Ollama (`11434`), om ni använder dem. Ingen port behöver öppnas i
routern.

**Vanliga kommandon**, från mappen med `compose.yaml`:

| Vad | Kommando |
| --- | --- |
| Se om appen kör | `docker compose ps` |
| Läsa loggen | `docker compose logs --tail 50 matapp` |
| Starta om | `docker compose restart` |
| Stoppa, data finns kvar | `docker compose down` |
| **Radera allt** | `docker compose down -v`, och ta sedan bort `data/matapp.db` och `data/kopior` |

**Nycklar i `.env`** fungerar också, men det som är ifyllt i appen gäller först.

## Uppdatera

```sh
docker compose pull
docker compose up -d
```

Hämtade ni koden med `git clone` och bygger appen själva kör ni `./uppdatera.sh` i stället.
Skriptet kör `git pull` och `docker compose up -d --build`. I Windows kör du de
två kommandona själv. Databasen finns kvar och kopieras innan den nya versionen
startar.

**Byta från egen kod till den färdiga containern.** Kör `docker compose down` i den gamla
mappen, flytta mappen `data` och `.env`, om den finns, till den nya mappen och starta där.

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

**Krypterade nycklar.** Nycklarna till Primat, Prej, AI och Mealie är krypterade i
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

| | Administratör | Familjeadministratör | Familjemedlem |
| --- | --- | --- | --- |
| Se veckan, recepten och erbjudandena | ja | ja | ja |
| Bocka av, lägga till och byta varor på listan | ja | ja | ja |
| Spara favoritrecept och ge omdömen | ja | ja | ja |
| Planera, byta rätter och godkänna veckan | ja | ja | nej |
| Välja recept från Mealie | ja | ja | nej |
| Ändra familj, allergier, butik och språk | ja | ja | nej |
| Hantera konton | ja | ja, men inte administratörernas | nej |
| Ändra kopplingar, nycklar och AI, och köra uppstartsguiden | ja | nej | nej |

En familjeadministratör kan inte göra någon till administratör, inte heller sig själv.

Har ingen administratör kvar sitt lösenord, kör
`docker compose exec matapp python -m app.aterstall`.

## Säkerhet på nätverket

**Använd appen på hemmanätet.** Den skickar lösenord okrypterat om den inte
ligger bakom en proxy med https, så öppna inte porten mot internet.

**Bakom en proxy med https.** Skriv proxyns adress som `FORWARDED_ALLOW_IPS` i
`.env` och kör `docker compose up -d`. Adressen står på raderna i
`docker compose logs matapp` när ni öppnar appen genom proxyn, och ligger den i
Docker kan ni skriva hela nätet, till exempel `172.18.0.0/16`. Då märks
inloggningskakan som säker, kalenderlänken börjar med https och spärren mot
lösenordsgissning ser vem som försöker. Proxyn ska skicka vidare `Host`,
`X-Forwarded-For` och `X-Forwarded-Proto`.

**På hemskärmen.** Under Mer finns knappen Lägg till på hemskärmen. På iPhone
fungerar den på alla adresser. På Android öppnas appen i ett eget fönster bara
om adressen har https. Annars blir ikonen en genväg till webbläsaren.
