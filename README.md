# Matbeställning

En app som planerar familjens mat. Den föreslår veckans måltider utifrån
erbjudandena i er butik, köket ni har och era allergier, och gör recept och en
inköpslista med priser. Appen körs i Docker hemma hos er och öppnas i mobilen.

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

Butiker i Sverige: Willys, Coop, Hemköp, ICA och City Gross.
Butiker i Danmark: Netto, Rema 1000, BilkaToGo, Meny, Spar, Min Købmand och Nemlig.
365discount, SuperBrugsen, Kvickly, Brugsen och Lidl har bara erbjudanden.

Språk: svenska, danska, norska, finska, isländska och engelska.

## Kom igång

Du behöver:

- [Docker](https://docs.docker.com/get-started/get-docker/) på en dator eller server hemma
- en gratis nyckel som ger butiker och priser: från [Primat](https://primat.nu/konto)
  för svenska butiker eller [Prej](https://prej.dk/api) för danska
- en AI: Claude, OpenAI, Gemini eller en egen modell i [Ollama](https://ollama.com).
  Leverantörerna tar normalt betalt per användning, och ett abonnemang på deras
  chattapp räcker inte.

```sh
git clone https://github.com/Dinez666/matbest-llnings-app.git
cd matbest-llnings-app
docker compose up -d --build
```

Öppna `http://<datorns-ip>:1356` på samma nätverk och skapa ett konto direkt. Det
första kontot blir administratör. Sedan hjälper en guide er med nycklar, familj
och butik.

Kör ni Unraid finns [en färdig mall](unraid/README.md).

**Använd appen bara på hemmanätet.** Öppna den inte mot internet, för den skickar
lösenord okrypterat om den inte ligger bakom en proxy med https.

**Läs alltid etiketten vid allergi.** Appen varnar för allergener, men kan missa
något.

## Funktioner

**Planera**

- Frukost, lunch och middag, på de dagar ni väljer i kalendern
- Recept från AI:n, eller från Arla och Köket
- Bara rätter som går att laga med det ni har i köket
- Matlådor till lunchen dagen efter, de dagar ni vill
- Rätter som använder det i kylen som snart går ut
- Egna recept från Mealie, direkt in i veckan

<p>
  <img src="docs/bilder/familjen.png" width="32%" alt="Familjens personer, måltider, dagar och köksutrustning">
  <img src="docs/bilder/planera.png" width="32%" alt="Formuläret där en ny vecka planeras">
  <img src="docs/bilder/omdome-och-kontroll.png" width="32%" alt="Omdöme om maten och kontroll av ingredienser mot allergierna">
</p>

**Handla**

- Gemensam lista med antal förpackningar och ungefärlig summa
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
- **Lagat** drar av det ni använde från skafferiet, kylen och frysen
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
- Det som slängs, och ungefär vad det kostade
- Streckkoder som läses med mobilkameran när ni lägger in varor
- Omdömen: det som var gott sparas som favorit, det andra föreslås inte igen

**Anpassa**

- Egna konton för familjen, som administratör, familjeadministratör eller familjemedlem
- Maten i kalendern, i Home Assistant och i Mealie
- Inköpslistan i Home Assistant, eller kopierad till Google Keep, Anteckningar och andra appar
- Månadstak för AI:n, och ljust eller mörkt läge

<p>
  <img src="docs/bilder/skafferi.png" width="32%" alt="Skafferiet med det som ska ätas upp först">
  <img src="docs/bilder/matlador.png" width="32%" alt="Numrerade matlådor i frysen, där en har legat för länge">
  <img src="docs/bilder/favoriter.png" width="32%" alt="Favoritrecept och rätter som inte föreslås igen">
  <img src="docs/bilder/veckan-morkt.png" width="32%" alt="Veckan i mörkt läge">
</p>

## Uppdatera

```sh
./uppdatera.sh
```

I Windows kör du `git pull` och `docker compose up -d --build` i stället. Allt ni
har sparat finns kvar.

## Läs mer

- [Installation och drift](docs/drift.md): portar, säkerhetskopior, återställning, behörigheter och https
- [Kopplingar](docs/kopplingar.md): kalender, Home Assistant och Mealie
- [Så fungerar det](docs/sa-fungerar-det.md): allergier, priser och vad som skickas till AI:n
- [Beställning och säkerhet](docs/bestallning.md): varför appen inte loggar in hos butikerna
- [Unraid](unraid/README.md): installera med mall
- [Utveckla](docs/utveckla.md): tester och hur koden är uppdelad

## Licens

Koden har [MIT-licensen](LICENSE). Prisdata från
[primat.nu](https://primat.nu) och [Prej](https://prej.dk) och recepten från Arla
och Köket omfattas inte.
Ikonerna är
[Material Symbols](https://github.com/google/material-design-icons) av Google,
Apache License 2.0. Streckkoderna läses med
[ZXing](https://github.com/zxing-js/library), Apache License 2.0.
