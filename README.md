# Matbeställning

En app som planerar familjens mat. Den föreslår veckans måltider utifrån
erbjudandena i er butik, köket ni har och era allergier, och gör recept och en
inköpslista med priser. Den fungerar med butiker i Sverige och Danmark, körs
hemma hos er i Docker eller Home Assistant och öppnas i mobilen.

[Butiker och länder](#butiker-och-länder) · [Kom igång](#kom-igång) · [Funktioner](#funktioner) ·
[Inställningar](#inställningar) · [Uppdatera](#uppdatera) · [Läs mer](#läs-mer)

<p>
  <img src="docs/bilder/veckan.png" width="32%" alt="Veckan med en middag per dag">
  <img src="docs/bilder/recept.png" width="32%" alt="Ett recept med ingredienser, matlådor och steg">
  <img src="docs/bilder/inkop.png" width="32%" alt="Inköpslistan med priser och summa">
</p>

*Bilderna visar påhittad exempeldata. Tryck på en bild för att se den större.*

## Så använder ni den

1. **Ställ in** familjen, köket, allergierna och butiken. Det görs en gång.
2. **Planera.** Välj dagar i kalendern. Appen föreslår en rätt per måltid. Byt de ni inte vill ha.
3. **Godkänn.** Appen letar upp varorna i butiken och gör inköpslistan.
4. **Handla.** Bocka av tillsammans i affären, eller öppna varorna hos butiken och
   beställ på nätet.

## Butiker och länder

| Land | Hela sortimentet | Bara erbjudanden eller litet urval |
| --- | --- | --- |
| Sverige | Willys, Coop, Hemköp, ICA och City Gross | En del enskilda butiker, det står i så fall i butikslistan |
| Danmark | Netto, Rema 1000, BilkaToGo, Meny, Spar, Min Købmand och Nemlig | 365discount, SuperBrugsen, Kvickly, Brugsen och Lidl |

Norge, Finland och Island har ännu inga butiker i appen, men den går att använda på
norska, finska och isländska.

Det här skiljer länderna åt:

| | Sverige | Danmark |
| --- | --- | --- |
| Gratis nyckel för priser | [Primat](https://primat.nu/konto) | [Prej](https://prej.dk/api), för privat bruk |
| Gratis | 2 000 rader per dygn | 200 anrop i veckan, som vart och ett hämtar många varor |
| Ni väljer | En butik, på ort, postnummer eller namn | En kedja, eftersom priserna gäller hela kedjan |
| Medlemspriser | ja | nej |
| Länk till varan hos butiken | ja | nej |
| Recept från Arla och Köket | ja | nej, AI:n eller Mealie i stället |

Landet väljs under Mer, Butik. Byter ni land får ni skriva egna ord under allergier på
den nya butikens språk. Mer om priserna står i
[Så fungerar det](docs/sa-fungerar-det.md#butik-och-priser).

**Språk:** svenska, danska, norska, finska, isländska och engelska. Varorna heter alltid
som i butiken. Recepten skrivs på appens språk, men på finska och isländska skrivs de på
butikens språk.

## Kom igång

Du behöver:

- Docker eller Home Assistant OS, på en dator, en server eller en Raspberry Pi med 64-bitars system
- en gratis nyckel som ger butiker och priser: från [Primat](https://primat.nu/konto)
  för svenska butiker eller [Prej](https://prej.dk/api) för danska
- en AI: Claude, OpenAI, Gemini eller en egen modell i [Ollama](https://ollama.com).
  Leverantörerna tar normalt betalt per användning, och ett abonnemang på deras
  chattapp räcker inte.

Det finns två sätt att installera. Appen är densamma.

### Med Docker

Installera [Docker](https://docs.docker.com/get-started/get-docker/) och kör:

```sh
mkdir matbestallning
cd matbestallning
curl -O https://raw.githubusercontent.com/Dinez666/matbest-llnings-app/main/docker/compose.yaml
docker compose up -d
```

Allt ni sparar hamnar i mappen `data` där. Kör ni Unraid finns
[en färdig mall](unraid/README.md) i stället.

### I Home Assistant

Kör ni Home Assistant OS, till exempel på Home Assistant Green eller en Raspberry Pi,
installerar ni appen från appbutiken. Lägg till den här adressen under Repositories:

```text
https://github.com/Dinez666/matbest-llnings-app
```

[Guiden](homeassistant/DOCS.md) visar alla steg, och hur ni flyttar dit det ni redan har.

### Första gången

Öppna `http://<datorns-ip>:1356` på samma nätverk och skapa ett konto direkt. Det
första kontot blir administratör. Sedan hjälper en guide er med nycklar, familj
och butik.

**Använd appen bara på hemmanätet.** Öppna den inte mot internet, för den skickar
lösenord okrypterat om den inte ligger bakom en proxy med https.

**Läs alltid etiketten vid allergi.** Appen varnar för allergener, men kan missa
något.

## Funktioner

**Planera**

- Frukost, lunch och middag, upp till 14 dagar åt gången och även med uppehåll emellan
- Recept från AI:n, eller från Arla och Köket i Sverige
- Önskemål som ni skriver själva, och byte av en enstaka rätt
- Kontroll av varje ingrediens mot allergierna. Det appen är osäker på får ni godkänna.
- Bara rätter som går att laga med det ni har i köket
- Matlådor till lunchen dagen efter, de dagar ni vill och så många ni vill
- Rätter som använder det i kylen som snart går ut
- Egna recept från Mealie, direkt in i veckan

<p>
  <img src="docs/bilder/familjen.png" width="32%" alt="Familjens personer, måltider, dagar och köksutrustning">
  <img src="docs/bilder/planera.png" width="32%" alt="Formuläret där en ny vecka planeras">
  <img src="docs/bilder/omdome-och-kontroll.png" width="32%" alt="Omdöme om maten och kontroll av ingredienser mot allergierna">
</p>

**Handla**

- Gemensam lista med antal förpackningar och ungefärlig summa, med kampanjpris där det finns
- Byte av vara, och egna varor på listan
- Varning för allergener i de valda varorna, från Open Food Facts
- Förslag på att köpa extra när hållbara varor är på extrapris
- Sparade listor, till exempel Frukost eller Städ, som läggs till med ett tryck
- Varor som alltid ska finnas hemma köps när de håller på att ta slut
- Ungefärlig kostnad per rätt och per månad, och hur priset på en vara har ändrats
- Länk till varje vara hos butiken, i Sverige. Appen
  [loggar aldrig in där åt er](docs/bestallning.md).

<p>
  <img src="docs/bilder/extrapris.png" width="32%" alt="Extrapris på en hållbar vara och en vara som delvis finns hemma">
  <img src="docs/bilder/bestall.png" width="32%" alt="Sidan för att beställa på nätet">
  <img src="docs/bilder/erbjudanden.png" width="32%" alt="Butikens erbjudanden och prislistan">
</p>

**Laga**

- Laga-läge med stor text, där ni bockar av ingredienser och steg
- **Lagat** drar av det ni använde från skafferiet, kylen och frysen, och går att ångra
- En matlåda som blir över läggs i frysen direkt från laga-läget
- Favoriterna visar vad som går att laga nu med det ni har hemma

<p>
  <img src="docs/bilder/laga.png" width="32%" alt="Laga-läget där ingredienser och steg bockas av">
  <img src="docs/bilder/mealie-recept.png" width="32%" alt="Ett eget recept från Mealie som läggs in i veckan">
  <img src="docs/bilder/kostnad.png" width="32%" alt="Matkostnaden per månad och alla köp">
</p>

**Minnas**

- Skafferi, kyl och frys med mängder och bäst före-datum, så att ni inte köper dubbelt
- Numrerade matlådor i frysen, med en notis när en låda har legat i 3 månader
- Ungefärliga datum som räknas om när något öppnas, fryses in eller tinas
- **Ät upp först** visar det som snart går ut
- Det som blir över av en förpackning kan sparas i skafferiet
- Det som slängs, och ungefär vad det kostade
- Streckkoder som läses från ett foto, eller direkt med kameran om appen har https
- Omdömen: det som var gott sparas som favorit, det andra föreslås inte igen

**Anpassa**

- Egna konton för familjen, som administratör, familjeadministratör eller familjemedlem
- Maten i kalendern, i Home Assistant och i Mealie
- En ikon på telefonens hemskärm, så att matplaneringen öppnas som en app
- Notiser i mobilen genom Home Assistant
- Inköpslistan i Home Assistant, eller kopierad till Google Keep, Anteckningar och andra appar
- Månadstak för AI:n, och ljust eller mörkt läge

<p>
  <img src="docs/bilder/skafferi.png" width="32%" alt="Skafferiet med det som ska ätas upp först">
  <img src="docs/bilder/matlador.png" width="32%" alt="Numrerade matlådor i frysen, där en har legat för länge">
  <img src="docs/bilder/favoriter.png" width="32%" alt="Favoritrecept och rätter som inte föreslås igen">
  <img src="docs/bilder/veckan-morkt.png" width="32%" alt="Veckan i mörkt läge">
</p>

## Inställningar

Allt ligger under **Mer**. Första gången går en guide igenom det viktigaste i tur och
ordning, och den går att köra igen.

| Under Mer | Det här ställer ni in | Vem |
| --- | --- | --- |
| Familjen | Vuxna och barn, måltider, hur många dagar ni brukar planera, köksutrustning, allergier och annat ni undviker | Alla utom familjemedlem |
| Butik | Land och butik. I Danmark en kedja | Alla utom familjemedlem |
| AI | Claude, OpenAI, Gemini eller Ollama, modell och månadstak. Anslutningen går att prova | Administratör |
| Nycklar | Primat, Prej, AI-nycklar och adressen till Ollama. Nycklarna sparas krypterade | Administratör |
| Kopplingar | Kalenderlänk och måltidernas tider, inköpslistan i Home Assistant, notiser i mobilen och Mealie | Administratör |
| Användare | Konton, lösenord och behörigheter | Alla utom familjemedlem |
| Appen på telefonen | Lägg till på hemskärmen | Alla |
| Språk | Appens språk, för hela familjen | Alla utom familjemedlem |
| Byt lösenord | Ditt eget lösenord | Alla |

**Behörigheter.** En administratör får göra allt. En familjeadministratör får göra allt
utom att ändra kopplingar, nycklar och AI, och kan inte ändra administratörernas konton. En
familjemedlem ser veckan, handlar, lagar och ger omdömen.
[Hela listan](docs/drift.md#behörigheter).

**På hemskärmen.** På iPhone visar knappen hur ni gör. På Android installeras appen
direkt om adressen har https, annars blir ikonen en genväg till webbläsaren.

Med Docker ställs port, datamapp och proxy in i filen `.env`, se
[Installation och drift](docs/drift.md#docker-och-portar). I Home Assistant finns porten
och proxyn på appens sida.

## Uppdatera

**Med Docker**, från mappen `matbestallning`:

```sh
docker compose pull
docker compose up -d
```

Hämtade ni koden med `git clone` kör ni `./uppdatera.sh` i den mappen i stället.

**I Home Assistant** visas uppdateringen under Inställningar.

Allt ni har sparat finns kvar.

## Läs mer

- [Installation och drift](docs/drift.md): portar, säkerhetskopior, återställning, behörigheter och https
- [Kopplingar](docs/kopplingar.md): kalender, Home Assistant och Mealie
- [Så fungerar det](docs/sa-fungerar-det.md): allergier, priser och vad som skickas till AI:n
- [Beställning och säkerhet](docs/bestallning.md): varför appen inte loggar in hos butikerna
- [Unraid](unraid/README.md): installera med mall
- [Home Assistant](homeassistant/DOCS.md): installera som tillägg, och flytta dit
- [Utveckla](docs/utveckla.md): tester och hur koden är uppdelad

## Licens

Koden har [MIT-licensen](LICENSE). Prisdata från
[primat.nu](https://primat.nu) och [Prej](https://prej.dk) och recepten från Arla
och Köket omfattas inte.
Ikonerna är
[Material Symbols](https://github.com/google/material-design-icons) av Google,
Apache License 2.0. Streckkoderna läses med
[ZXing](https://github.com/zxing-js/library), Apache License 2.0.
