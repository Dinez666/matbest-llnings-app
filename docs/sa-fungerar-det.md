# Så fungerar det

[Till README](../README.md)

[Allergier](#allergier) · [Veckan och inköpslistan](#veckan-och-inköpslistan) ·
[Skafferiet](#skafferiet) · [Matlådor](#matlådor) · [Matkostnad](#matkostnad) · [Butik och priser](#butik-och-priser) · [Språk](#språk) · [AI och recept](#ai-och-recept)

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
- Andra ord ni skriver själva hittas även böjda, så mandel stoppar också mandlar.
  Svamp, citrus, baljväxter, stenfrukt, griskött och kokosnöt stoppar dessutom de
  vanligaste varorna av det slaget. I övrigt letar appen bara efter ordet ni skrev.
- **Sulfit** stoppar till exempel vin och torkad frukt. Skaldjur och kokosflingor
  kan vara konserverade med det, så dem frågar appen om.

## Veckan och inköpslistan

- Godkänner ni samma vecka igen ligger det som redan är köpt kvar som avbockat.
  Behövs det mer av varan hamnar bara resten på listan.
- Tar ni bort alla rätter försvinner veckan också från inköpslistan, kalendern
  och Mealie. Måltider som redan har varit ligger kvar i kalendern.
- Ni väljer dagarna i en kalender, upp till 14 åt gången och även med uppehåll
  emellan. Dagar som redan har godkänd mat är märkta med en prick.
- Planerar ni fler dagar ligger de godkända kvar under Redan planerat, men
  inköpslistan byts ut när de nya dagarna godkänns. Handla därför klart först.
- Klarar AI:n inte alla måltider sparas de som blev klara. Dagarna som blev utan
  planerar ni sedan för sig.
- Det ni själva har skrivit upp ligger kvar på inköpslistan tills det är köpt. Det
  avbockade försvinner när nästa vecka godkänns.
- För varje dag väljer ni om middagen ska ge matlådor till lunchen dagen efter.
  Räcker de till hela familjen planeras ingen annan lunch den dagen. Utan
  middagar läggs matlådorna på lunchen. Antalet går att ändra per rätt.

## Skafferiet

- Skafferiet ligger under Mer och har tre platser: skafferi, kyl och frys. Basvaror
  hamnar där när ni bockar av dem på inköpslistan.
- **Lagat** i laga-läget drar av det rätten använde direkt. Rätter som ingen har
  markerat dras av när nästa vecka godkänns. Lagat går att ångra.
- **Ät upp först** visar det som går ut inom en vecka. AI:n får det i första hand när
  ni planerar. Varor vars datum har gått ut räknas inte med.
- **Ungefärliga datum.** Lämnar ni datumet tomt för något i kylen eller frysen räknar
  appen ut ett. Trycker ni på Öppnad, Frys in eller Tina räknas det om. Dagarna är
  försiktiga tumregler efter vad varan heter, bland annat från
  [foodsafety.gov](https://www.foodsafety.gov/food-safety-charts/cold-food-storage-charts).
  Rå fisk och skaldjur får en dag i kylen, malet kött två och det som appen inte
  känner igen tre. Resten av en förpackning räknas som öppnad. Datumet på
  förpackningen går före, och inget av det säger om maten är säker.
- **Slängt** tar bort varan och visar den under Matkostnad. Priset räknas från det
  senaste köpet, om ni har bockat av varan på inköpslistan.
- **Vad kan vi laga nu?** Under Recept står det hur många varor som saknas till varje
  favorit, räknat på det som blir över när veckan är lagad. Dagens måltid visar vad som
  saknas enligt inköpslistan.
- **Alltid hemma** är en lägsta mängd. Har ni mindre än så hamnar varan på
  inköpslistan, även om inget recept behöver den.
- Är förpackningen större än receptet kräver frågar appen om ni vill spara resten.
- **Streckkoder** läses i mobilen, och bilden skickas inte vidare. Foto fungerar
  alltid, men direkt med kameran kräver webbläsaren
  [https](drift.md). Appen söker först i det ni har skrivit in tidigare och bland
  butikens varor, och sedan i Open Food Facts. Dit skickas bara siffrorna.
- Ni kan fylla i mängden själva. Räcker den inte köps bara det som saknas.
- Tryck på Slut om något har tagit slut.

## Matlådor

- Matlådor i frysen ligger under Mer och i Skafferiet. Varje låda har ett nummer, en
  rätt, antal portioner och datumet då den frystes in. Skriv numret på själva lådan.
- Appen föreslår det lägsta lediga numret. När lådan är uppäten blir numret ledigt.
- Efter 3 månader står lådan med på Veckan tills den är borta. Med
  [notiser](kopplingar.md#notiser-i-mobilen) får ni också en påminnelse i mobilen, en gång
  per låda och mellan klockan 9 och 21.
- Lådorna räknas inte in när AI:n planerar.

## Matkostnad

- Under Mer, Matkostnad, summeras det ni bockar av på inköpslistan, månad för månad.
  Priserna är ungefärliga. Varor som ni själva har skrivit upp saknar pris, men köp går
  att lägga in för hand.
- Priset per rätt är rättens del av förpackningarna som köps. Det ni redan har hemma
  räknas inte med.
- Inköpslistan säger till när priset på en vara har ändrats med minst 5 procent sedan ni
  köpte den sist. Tryck på raden för att se alla köp av varan.

## Butik och priser

<p>
  <img src="bilder/butik.png" width="32%" alt="Sökning efter butik på ort">
</p>

- Välj land och sök sedan butik på ort, postnummer eller namn. I Danmark väljer ni
  en kedja, eftersom priserna där gäller hela kedjan.
- De svenska priserna kommer från [Primat](https://primat.nu) och gäller butikernas e-handel.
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

**Danmark.** Priserna kommer från [Prej](https://prej.dk). Nyckeln är gratis för
privat bruk och ger 25 anrop per dygn, som börjar om vid midnatt UTC, alltså kl. 01
på vintern och 02 på sommaren.

- Ett anrop kan söka 20 varor eller förnya priset på 500. Därför söker appen många
  varor på en gång.
- Efter kl. 22 fylls prislistan på med vanliga danska varor och alla priser förnyas.
  Appen lämnar 8 anrop åt er.
- Danska varor har ingen länk att beställa från, och recept från Arla och Köket
  finns bara för svenska butiker.

## Språk

- Språket väljs under Mer och gäller hela familjen.
- Varorna heter alltid som i butiken, så att de går att hitta och kontrollera.
- Recepten skrivs på appens språk. På finska och isländska skrivs de på butikens
  språk, eftersom allergispärrarna bara läser svenska, danska, norska och engelska.
- Egna ord under allergier skriver ni på butikens språk. Appen påminner om det när
  ni byter land.

## AI och recept

<p>
  <img src="bilder/ai.png" width="32%" alt="Val av AI-leverantör, modell och månadstak">
</p>

- Det här skickas till AI:n: antal personer, allergier, köksutrustning, önskemål,
  favoriträtter, rätter ni inte gillade, det ni har hemma med mängd och bäst före-datum,
  och butikens priser. Väljer ni ett recept från Mealie skickas också det. Namn,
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
