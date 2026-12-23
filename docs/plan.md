# Plan för familjens matapp

22 december 2026

## Förslaget i korthet

Vi bygger en egen liten webbapp i en Docker-container som familjen öppnar i mobilen. Den hämtar veckans erbjudanden i er butik, låter valfri AI föreslå måltider och räknar själv ut inköpslistan.

- **Butiksdata:** Vi börjar med [Primat](https://primat.nu/api), en färdig pristjänst som täcker Willys, Coop och Hemköp. Då slipper vi läsa av tre webbplatser som kan ändras när som helst.
- **AI:** Ni väljer mellan Claude, OpenAI, Gemini och en lokal modell via Ollama. AI:n föreslår rätter, medan vanlig kod sköter priser, mängder och allergispärrar.
- **Första versionen:** En butik, en vecka, recept och inköpslista. Allt annat kommer efter att den fungerar hemma hos er.

## Så använder familjen appen

Inställningarna görs en gång. Sedan räcker det med ett tryck i veckan.

| Ni väljer | Alternativ | Vad det styr |
| --- | --- | --- |
| Köksutrustning | Spis, ugn, fritös, airfryer, mikro, grill med mera | Bara recept som går att laga med det ni har |
| Butik | Skriv ort eller postnummer och välj butik i en lista: Willys, Coop eller Hemköp. Går att byta när som helst | Vilka varor, priser och erbjudanden som används |
| Allergier | De 14 allergener som måste märkas ut i EU, plus egna | Vad som aldrig får vara med |
| Familj | Antal vuxna och barn | Portioner och mängder |
| Måltider | Frukost, lunch, middag | Vilka mål som planeras |
| Dagar | 1–7 dagar i veckan | Hur många måltider som behövs |

Varje vecka:

1. Tryck på **Planera veckan**.
2. Titta igenom förslagen och byt ut rätter ni inte vill ha.
3. Godkänn, så skapas inköpslistan med varor, antal förpackningar och ungefärlig summa.
4. Bocka av i butiken på mobilen och öppna recepten när ni lagar maten.

Recepten skrivs av AI:n utifrån erbjudandena. De ni gillar sparas som favoriter och kan komma tillbaka.

## Butikerna: så får vi priser och erbjudanden

Vi hittade inget officiellt, öppet API hos någon av de tre kedjorna. Därför föreslår vi Primat som huvudkälla och kedjornas egna webbplatser som reserv.

| Källa | Täcker | Kostnad | Fördel | Nackdel |
| --- | --- | --- | --- | --- |
| [Primat](https://primat.nu/data) (förslag) | Alla tre | Gratis upp till 2 000 rader per dygn, därefter 249 kr/mån exkl. moms | Dokumenterat API med pris per butik, medlemspris och streckkod | Ung tjänst som kan ändras, saknar uppgifter om allergener |
| Kedjornas webbplatser direkt | Alla tre | Gratis | Oberoende av en mellanhand | Odokumenterat, kan sluta fungera utan förvarning |
| [Matpriskollen, inofficiellt](https://lobehub.com/mcp/kyngvesson-matpriskollen-mcp) | Alla tre | Gratis | Enkelt sätt att få veckans erbjudanden | Inget publikt API, bara erbjudanden |

Gratisnivån kräver att appen visar texten “Prisdata från primat.nu” med länk. Priserna gäller kedjornas e-handel, så hyllpriset i butiken kan skilja sig.

Om vi behöver reserven följer vi webbplatsernas regler för automatiska besök. [Willys](https://www.willys.se/robots.txt) ber om minst 10 sekunder mellan anropen och besök bara 04:00–08:45 UTC. [Hemköp](https://www.hemkop.se/robots.txt) ber också om 10 sekunder. Både Willys och [Coop](https://www.coop.se/robots.txt) undantar sina söksidor. Hämtningen får då ske på morgonen och sparas lokalt.

## Teknik och AI-koppling

Allt körs i en enda container, och familjens uppgifter ligger i en databasfil hemma hos er.

*Diagram: AI föreslår, men koden kontrollerar och räknar (Från inställningar till inköpslista · 5 steg)*

Era inställningar · Utrustning, allergier · Familj, mål och dagar · Vald butik\
1\. Hämta erbjudanden · Sparas lokalt i appen\
2\. Föreslå måltider · Rätter och recept i fast format\
3\. Kontrollera reglerna · Allergier, utrustning, portioner\
4\. Välj varor i butiken · Förpackningar och pris\
5\. Inköpslista och recept · I mobilen, med avbockning\
Prisdata (Primat) · Veckans kampanjer\
Valfri AI · Moln eller lokal\
Prisdata (Primat) · Butikens sortiment\
regelbrott: ny rätt

Om ett förslag bryter mot en regel går det tillbaka till AI:n för en ny rätt. Priser och summor kommer alltid från butiksdatan, aldrig från AI:n.

| Del | Val | Varför |
| --- | --- | --- |
| Server | Python med FastAPI | Enkelt att underhålla, bra stöd för AI-bibliotek |
| Databas | SQLite i en mapp på datorn | Ingen extra databasserver, säkerhetskopia är att kopiera en fil |
| Gränssnitt | Mobilanpassad webbsida som kan läggas på hemskärmen | Fungerar på alla telefoner utan appbutik |
| AI-koppling | [LiteLLM](https://docs.litellm.ai/docs/completion/json_mode) | Var tänkt från början. Ersattes av egen kod i appen, eftersom fyra leverantörer inte krävde ett extra bibliotek |

Gränser för AI-valet:

- Fyra leverantörer stöds från start: Claude, OpenAI, Gemini och Ollama. Fler kan läggas till om modellen klarar att svara i fast format.
- API-nyckeln ligger i en inställningsfil på servern och visas aldrig i webbläsaren.
- Appen har ett månadstak för AI-användning och stannar när taket är nått.
- AI:n får utrustning, allergier, portioner och erbjudanden, men inga namn. Med Ollama lämnar inget av det hemmet.

Ett alternativ är att bygga vidare på [Mealie](https://github.com/mealie-recipes/mealie), som redan har recept, veckoplan och inköpslista. Vi föreslår en egen app, eftersom kopplingen till butik, pris och utrustning är själva kärnan här.

## Allergier

AI:n får aldrig ensam avgöra om något är säkert. Appen har tre spärrar, och etiketten på förpackningen gäller alltid sist.

1. AI:n får allergierna som krav när den föreslår rätter.
2. Koden kontrollerar varje ingrediens mot en egen lista, till exempel att vetemjöl innehåller gluten. Okända ingredienser stoppas tills någon i familjen godkänt dem.
3. Varor i inköpslistan slås upp via streckkod i [Open Food Facts](https://openfoodfacts.github.io/openfoodfacts-server/api). Saknas uppgifter visas **Kontrollera etiketten**, aldrig “säker”.

Open Food Facts fylls på av frivilliga och garanterar inte att uppgifterna stämmer. Den kan därför varna, men inte frikänna en vara.

## Byggordning

Varje steg ger något ni kan prova innan nästa börjar.

1. **Testa butiksdata.** Hämta erbjudanden och sök 30 vanliga varor på en Willys-butik. Klart när vi vet att gratisnivån räcker och att varorna hittas.
2. **Grundapp.** Docker, inställningar och databas. Klart när ni kan spara familjens val från mobilen.
3. **Veckoplan med AI.** Förslag, byt rätt, recept och allergispärrar. Klart när en hel vecka klarar kontrollerna med minst två olika AI-leverantörer.
4. **Inköpslista.** Rätt vara, antal förpackningar, summa och avbockning. Klart när ni har handlat en riktig vecka med den.
5. **Finputs.** Favoriter, “har redan hemma”, jämförelse mellan de tre butikerna och eventuellt inköpslistan till Home Assistant.

### Resultat av steg 1

Primat räcker för att börja. Testet kördes den 22 december 2026 mot en stor Willys-butik.

- Butiken har fullt sortiment och 761 aktuella erbjudanden, varav en del är hygien, städ och djurmat som appen ska sortera bort.
- Alla 30 sökta varor gav träffar. Alla 150 träffar hade pris, förpackningsstorlek och streckkod.
- Testet använde 911 av gratisnivåns 2 000 rader per dygn. Erbjudandena behöver därför sparas lokalt och inte hämtas vid varje planering.
- Första sökträffen är ofta fel vara: “ost” gav ostkaka och “korv” gav korvbröd. Appen måste välja vara efter kategori och ingrediens, inte bara ta första träffen.
- Ett postnummer kan räknas från en större grannort, och då saknas den närmaste butiken i listan. Butiksvalet på hemsidan ska därför också kunna söka på butikens namn.

Att lägga varor direkt i butikens kundvagn ingår inte. Appen länkar i stället till varje vara hos butiken, så att ni själva loggar in, lägger i varukorgen och betalar där. Willys och Hemköp undantar kundvagn och kassa från automatiska besök.

## Risker och frågor till er

| Risk | Vad vi gör |
| --- | --- |
| Gratisnivån räcker inte | Steg 1 mäter åtgången. Appen sparar svaren lokalt så att samma sak inte hämtas två gånger. |
| Primat ändras eller läggs ner | Butikskällan byggs som en utbytbar del, med kedjornas webbplatser som reserv. |
| Fel vara väljs till en ingrediens | Ni kan byta vara i listan, och appen minns valet. |
| Svag lokal AI-modell ger dåliga förslag | Svar som inte klarar kontrollen görs om, och efter tre försök visas ett tydligt fel. |

Det här behöver vi veta. Förslaget inom parentes gäller om ni inte säger något annat.

- [ ] Vilka fler butiker vill ni jämföra med? (Bara Willys till att börja med)
- [ ] Var ska appen köras? (En dator eller server hemma, nåbar bara på hemmanätet)
- [ ] Vilken AI vill ni börja med? (Claude, med egen API-nyckel)
- [ ] Finns det allvarliga allergier i familjen? (Då är okända ingredienser alltid stoppade)
