# Kalender, Home Assistant, inköpslista och Mealie

[Till README](../README.md)

Allt finns under Mer, Kopplingar. Bara godkända veckor skickas vidare.

<p>
  <img src="bilder/kopplingar.png" width="32%" alt="Sidan Kopplingar med kalenderlänk">
</p>

## Kalender

Kopiera kalenderlänken till ett program som kan prenumerera på en
ics-adress. Länken är hemlig, fungerar bara på hemmanätet och går att byta ut.
Google Kalender hämtar från internet och når den därför inte.

## Home Assistant

Lägg till integrationen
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

## Kopiera inköpslistan till en annan app

**Kopiera listan** på inköpslistan kopierar det som är kvar att köpa, en vara per
rad. Klistra in den i till exempel Google Keep eller Apples Anteckningar och slå på
kryssrutor i anteckningen, så blir varje rad en egen ruta. Rutorna går inte att
skicka med i själva kopian. Ändras listan får ni kopiera den på nytt.

## Inköpslistan i Home Assistant

Ingen butik har en öppen väg in till listan i sin egen app, så inköpslistan
skickas till Home Assistant i stället. Det fungerar för alla butiker.

1. Fyll i adressen till Home Assistant under Kopplingar, till exempel
   `http://192.168.1.10:8123`, och listans namn, till exempel `todo.inkopslista`.
2. Skapa en tom automation i Home Assistant, välj Redigera i YAML och klistra in
   texten som appen visar.
3. Tryck på **Skicka till Home Assistant** på inköpslistan.

Det som är kvar att köpa läggs på listan, med antal och vara från butiken. Skickar
ni igen läggs inga dubbletter till, och det som inte längre behövs tas bort. Varor som ni
själva har skrivit in i Home Assistant rörs inte. Listan skickas bara när någon
trycker på knappen, och det som bockas av i Home Assistant syns inte i matappen.
Skickar ni igen läggs därför även det som är avbockat bara där till på nytt.

Kommer inga varor fram, kontrollera att automationen är påslagen och att texten är
den som appen visar nu. Home Assistant svarar likadant även när automationen saknas,
så appen kan inte se felet.

Appen använder en webhook och ingen nyckel till Home Assistant, eftersom en nyckel
ger tillgång till hela hemmet. Koden i automationen kan bara ändra den här listan,
och bara från hemmanätet.

## Notiser i mobilen

Appen kan säga till i mobilen när en matlåda har legat i frysen i 3 månader. Notisen
skickas genom [Home Assistants app](https://companion.home-assistant.io), som behöver
vara installerad och inloggad i mobilen.

1. Fyll i adressen till Home Assistant och mobilens namn under Kopplingar, till exempel
   `notify.mobile_app_min_mobil`. Namnet står under Utvecklarverktyg, Åtgärder. Skriv ett
   komma mellan om ni är flera.
2. Skapa en tom automation i Home Assistant, välj Redigera i YAML och klistra in
   texten som appen visar.
3. Tryck på **Skicka en testnotis**.

Kommer ingen notis, kontrollera att automationen är påslagen och att namnet stämmer. Home
Assistant svarar likadant även när automationen saknas, så appen kan inte se felet.

## Mealie

Fyll i adressen och en nyckel från Mealie under Kopplingar. När en
vecka godkänns läggs recepten och måltiderna in i Mealie, och varje
kalenderinlägg länkar till receptet där. Utan Mealie står hela receptet i
kalenderinlägget. Matlådor syns som lunch i kalendern
och Home Assistant, men läggs inte in i Mealie. Appen byter bara ut måltider som den själv har lagt in. Mealies egen integration i Home Assistant
visar också måltiderna, så välj den eller kalenderlänken för att slippa dubbletter.

**Egna recept.** Skriv in dem i Mealie och tryck på **Välj recept från Mealie** under
Recept. Välj dag och måltid, så räknar AI:n om mängderna till er familj. Godkänn sedan
veckan för att få varorna på inköpslistan. Receptet behöver ha både ingredienser och
steg, och allergispärrarna gäller även här. Ni kan också byta ut en rätt i veckan mot
ett recept från Mealie. Receptet kopieras inte, utan måltiden pekar på originalet.
