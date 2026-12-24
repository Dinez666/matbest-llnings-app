# Beställning och säkerhet

Undersökt 2026-12-22.

## Hur beställningen fungerar

Sidan Beställ på nätet visar veckans varor med antal och en länk till varje
vara hos butiken. Du loggar in hos butiken i din egen webbläsare, lägger varorna
i varukorgen, bockar av och betalar där. Appen ser aldrig inloggning, adress,
varukorg eller betalning.

## Vad butikerna tillåter

| Butik | Officiell koppling för andra appar | Lösning i appen |
| --- | --- | --- |
| Willys, Hemköp | Ingen hittad | Länk per vara |
| Coop | Ingen hittad | Länk per vara |
| ICA, City Gross | Ingen hittad | Länk per vara |
| Mathem | [Ja, MCP med inloggning hos Mathem](https://www.mathem.se/mcp) | Inte inbyggd, se nedan |

- [Coops villkor](https://www.coop.se/handla/kopvillkor/) säger att
  inloggningsuppgifterna ska hållas hemliga och att kunden ansvarar för alla
  beställningar som görs med dem.
- [Hemköps villkor](https://www.hemkop.se/artikel/anvandarvillkor) säger att
  kunden ansvarar för att ingen annan använder uppgifterna.
- Willys villkor gick inte att läsa vid genomgången, och ICA:s och City Gross
  villkor är inte granskade.
- Willys och Hemköp undantar kundvagn och kassa från automatiska besök i sina
  `robots.txt`.
- Det finns inofficiella program på GitHub som loggar in på Willys med kundens
  lösenord. De bygger på interna adresser som kan sluta fungera när som helst.

**Mathem** har en riktig koppling som kan fylla varukorgen utan att appen får
lösenordet. Betalningen görs alltid hos Mathem. Men
[utvecklarvillkoren](https://www.mathem.se/se-en/legal/mcp-developer-terms/)
förbjuder appar som konkurrerar genom att skicka användare till andra
matbutiker, och kräver https. Den här appen länkar till andra butiker, så
kopplingen behöver Mathems skriftliga godkännande först.

## Risker om appen hade loggat in hos butiken

| Risk | Följd |
| --- | --- |
| Lösenordet måste sparas så att appen kan läsa det | Den som kommer åt datorn eller en säkerhetskopia får butikskontot |
| Kontot innehåller adress, köphistorik och ibland sparat kort | En läcka i matappen blir en läcka av mer än matlistan |
| Kunden ansvarar för allt som görs med inloggningen | Fel eller intrång i appen blir familjens kostnad |
| Robotinloggning kan se ut som ett intrång | Kontot kan spärras |
| Fel vara eller antal beställs automatiskt | Onödiga köp, eller en vara som någon är allergisk mot |
| Butiken ändrar sin webbplats | Beställningen slutar fungera, i värsta fall halvvägs |

Därför sparar appen inga butiksinloggningar.

## Appens eget skydd

- Lösenord sparas som scrypt-hash och sessioner som hash. Kakan går inte att läsa
  från skript.
- Fem felaktiga försök med samma namn, eller tjugo från samma adress, spärrar
  inloggningen i fem minuter. Högst två lösenord kontrolleras samtidigt, så att
  många försök inte fyller datorns minne.
- Nycklarna till Primat, Prej, AI och Mealie är krypterade i databasen och i
  säkerhetskopiorna. Den hemliga kalenderlänken skrivs inte ut i loggen.
- Behörigheten kontrolleras på servern för varje sida, och ett test går igenom
  alla adresser.
- Formulär från andra webbplatser stoppas, och en Content Security Policy
  tillåter bara appens egna skript.
- Länkar till varor visas bara om de går till butikernas egna webbplatser.
- GitHub letar efter kända sårbarheter i beroendena med `pip-audit` vid varje
  ändring. Inga hittades 2026-12-23.

## Risker som finns kvar

- **Ingen kryptering på hemmanätet.** Appen använder http, så någon på samma wifi
  kan i teorin läsa lösenordet. Använd ett lösenord som inte används någon
  annanstans. Öppna inte porten mot internet. Vill ni nå appen utifrån, använd
  en VPN eller en
  [proxy med https](drift.md#säkerhet-på-nätverket).
- **Databasen är inte krypterad**, bara nycklarna i den, och
  krypteringsnyckeln ligger i samma mapp. Den som kommer åt hela mappen `data`
  kan därför läsa allt. Sätt en utgiftsgräns hos AI-leverantören.
- **Kalenderlänken** kräver ingen inloggning, eftersom kalenderprogram inte kan
  logga in. Den visar bara maten och går att byta ut under Kopplingar.
- **Mealies nyckel** sparas krypterad i appens databas och visas aldrig igen. Den ger samma behörighet som kontot den skapades på. Skapa den
  gärna på ett eget konto utan administratörsrätt.
- **Allergier.** Namn och streckkod räcker inte för att lova att en vara är säker,
  och butiken kan skicka en ersättningsvara. Läs alltid etiketten.
- **AI:ns svar kan vara fel.** De kontrolleras mot allergierna och köket, men
  tillagningstider och mängder bör läsas med sunt förnuft.
