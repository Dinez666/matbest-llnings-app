# Kalender, Home Assistant och Mealie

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

## Mealie

Fyll i adressen och en nyckel från Mealie under Kopplingar. När en
vecka godkänns läggs recepten och måltiderna in i Mealie, och varje
kalenderinlägg länkar till receptet där. Utan Mealie står hela receptet i
kalenderinlägget. Matlådor syns som lunch i kalendern
och Home Assistant, men läggs inte in i Mealie. Appen byter bara ut måltider som den själv har lagt in. Mealies egen integration i Home Assistant
visar också måltiderna, så välj den eller kalenderlänken för att slippa dubbletter.
