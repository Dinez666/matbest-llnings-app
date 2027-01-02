# Matbeställning i Home Assistant

Appen körs i Home Assistant i stället för i Docker eller Unraid. Den öppnas på en
egen adress, `http://<home-assistants-ip>:1356`, och har egna konton. Den syns inte i
Home Assistants sidomeny.

Det kräver Home Assistant OS, på en vanlig dator, Raspberry Pi 4 eller 5, Home Assistant
Green eller något annat med 64-bitars system. Home Assistant Container har inga appar,
så använd [Docker](https://github.com/Dinez666/matbest-llnings-app#kom-igång) där.

## Installera

1. Öppna Inställningar, Appar och appbutiken i Home Assistant.
2. Välj Repositories i menyn med tre punkter och lägg till
   `https://github.com/Dinez666/matbest-llnings-app`.
3. Öppna Matbeställning i listan och tryck på Installera. Ladda om sidan om den inte
   syns.
4. Tryck på Starta och slå på Watchdog, så startas appen om ifall den stannar.
5. Ska ni flytta hit det ni redan har, läs nästa avsnitt innan ni går vidare. Annars
   tryck på Öppna webbgränssnittet och skapa ett konto direkt, för den som öppnar appen
   först blir administratör.

## Flytta hit det ni redan har

Konton, recept, skafferi, listor och nycklar följer med. Det går så länge inget konto
är skapat i den nya appen.

1. Starta den nya appen en gång, så att mappen för importen skapas. Skapa inget konto.
2. Stoppa den gamla appen, i Unraid eller med `docker compose down`. Då är allt sparat i
   databasen.
3. Hämta två filer från den gamla appens datamapp: `matapp.db` och `hemlig.nyckel`.
   Mappen är `/mnt/user/appdata/matbestallning` i Unraid och `data` i Docker Compose.
4. Lägg filerna i den nya appens mapp, som slutar på `_matbestallning` och ligger i
   `app_configs`. Den når ni från datorn med Home Assistants app Samba share.
5. Starta om den nya appen. Under Logg står det `Databasen är importerad`.
6. Logga in med samma namn och lösenord som förut. Ta sedan bort de två filerna ur
   mappen, för de innehåller era nycklar.

Saknas `hemlig.nyckel` följer allt annat med, men nycklarna under Nycklar och
Kopplingar får fyllas i på nytt. En säkerhetskopia ur mappen `kopior` går också bra i
stället för `matapp.db`. Byt inte namn på den.

**Det här behöver ni ändra efter flytten**, eftersom appen har fått en ny adress:

- kalenderlänken och sensorn i Home Assistant
- ikonen på telefonernas hemskärm
- adressen till Ollama, om den är `http://host.docker.internal:11434`. Skriv datorns
  IP-adress i stället.

Låt den gamla appen vara stoppad. Körs båda har ni två listor som inte hänger ihop.

## Inställningar

Familjen, butiken, nycklarna och AI:n ställs in i appen, under Mer. I Home Assistant
finns bara två saker:

- **Porten**, under Nätverk. Ändra den om 1356 är upptagen.
- **Proxyns adress**. Lämna tomt på hemmanätet. Ligger appen bakom en proxy med https,
  skriv proxyns adress. Är proxyn också en app i Home Assistant är det
  `172.30.33.0/24`.

Som adress till Home Assistant, under Mer, Kopplingar, kan ni skriva
`http://homeassistant:8123`.

**Öppna inte porten mot internet.** Appen skickar lösenord okrypterat om den inte
ligger bakom en proxy med https.

## Säkerhetskopior

Appen följer med i Home Assistants säkerhetskopior, om ni väljer att ta med den. Den
stoppas en kort stund medan kopian görs. Kopian innehåller även nycklarna, så ha
kryptering påslagen. Avinstallerar ni appen försvinner allt den har sparat.

## Uppdatera

Home Assistant säger till när det finns en ny version. Nämns en version som inte går
att hämta, vänta några minuter, för den läggs upp strax efter.
