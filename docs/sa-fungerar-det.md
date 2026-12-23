# Så fungerar det

[Till README](../README.md)

[Allergier](#allergier) · [Veckan och inköpslistan](#veckan-och-inköpslistan) ·
[Skafferiet](#skafferiet) · [Butik och priser](#butik-och-priser) · [AI och recept](#ai-och-recept)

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

## Veckan och inköpslistan

- Godkänner ni samma vecka igen ligger det som redan är köpt kvar som avbockat.
  Behövs det mer av varan hamnar bara resten på listan.
- Tar ni bort alla rätter försvinner veckan också från inköpslistan, kalendern
  och Mealie. Måltider som redan har varit ligger kvar i kalendern.
- Ni väljer dagarna i en kalender, upp till 14 åt gången och även med uppehåll
  emellan. Dagar som redan har godkänd mat är märkta med en prick.
- Planerar ni fler dagar ligger de godkända kvar under Redan planerat, men
  inköpslistan byts ut när de nya dagarna godkänns. Handla därför klart först.
- För varje dag väljer ni om middagen ska ge matlådor till lunchen dagen efter.
  Räcker de till hela familjen planeras ingen annan lunch den dagen. Utan
  middagar läggs matlådorna på lunchen. Antalet går att ändra per rätt.

## Skafferiet

- Skafferiet ligger under Mer. Basvaror hamnar där när ni bockar av dem, och
  mängden räknas ner när nästa vecka godkänns.
- Ni kan fylla i mängden själva. Räcker den inte köps bara det som saknas.
- Tryck på Slut om något har tagit slut.

## Butik och priser

<p>
  <img src="bilder/butik.png" width="32%" alt="Sökning efter butik på ort">
</p>

- Sök butik på ort, postnummer eller namn.
- Priserna kommer från [Primat](https://primat.nu) och gäller butikernas e-handel.
  En del butiker har bara erbjudanden i prisdatan. Då hittas färre varor.
- Gratisnivån ger 2 000 rader per dygn. En stor butik kan ha omkring 800
  erbjudanden, så appen sparar dem och hämtar på nytt först när en fjärdedel har
  gått ut, eller efter en vecka.
- En ny vara på prislistan använder upp till 10 rader. Sedan sparas namn och
  förpackning i två månader, och bara priset hämtas, för en rad per vara. Ett pris
  som är äldre än två veckor förnyas innan det används.
- När ni har mat planerad hämtar appen priser på vanliga varor i förväg, efter
  kl. 22, med det som är över av dagens kvot. Den lämnar 300 rader. Datorn behöver
  vara på då. Annars finns knappen Hämta priser nu under Rea, där det också står
  när prislistan är fullt uppdaterad.

## AI och recept

<p>
  <img src="bilder/ai.png" width="32%" alt="Val av AI-leverantör, modell och månadstak">
</p>

- Det här skickas till AI:n: antal personer, allergier, köksutrustning, önskemål,
  favoriträtter, rätter ni inte gillade, basvaror hemma och butikens priser. Namn,
  lösenord och nycklar skickas inte med i frågan.
- AI-nyckeln går bara till den egna leverantören, för att öppna anslutningen. En
  lokal AI via Ollama behöver ingen nyckel.
- Månadstaket för AI, 500 000 token från början, ändras under Mer, AI. Sätt gärna
  en gräns även hos leverantören.
- Recept från Arla och Köket hämtas från sidornas egna receptdata, en sida i
  taget, och sparas bara i er app med länk till originalet. AI:n väljer bland
  rubrikerna och räknar om mängderna, så en AI behövs ändå.
- ICA släpper inte in automatiska besök, och Coops sidor saknar läsbara recept, så
  de är inte med som receptkällor.
