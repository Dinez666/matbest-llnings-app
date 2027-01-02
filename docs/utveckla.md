# Utveckla

[Till README](../README.md)

```sh
python -m venv .venv && . .venv/bin/activate
pip install -r requirements-dev.txt
python -m pytest
ruff check .
```

Bygg och starta appen från koden med `docker compose up -d --build`.

GitHub kör samma sak vid varje ändring, letar efter kända sårbarheter i
beroendena och ser att containern går att bygga och starta på både amd64 och arm64. Går allt igenom i
`main` läggs containern upp på `ghcr.io/dinez666/matbestallning-app`, där Unraid
och Home Assistant hämtar den.

**Ny version för Home Assistant.** Unraid hämtar alltid det senaste, men Home
Assistant ser bara en uppdatering när `version` i `homeassistant/config.yaml` är höjd.
Höj den i samma ändring som något i appen ändras, och skriv vad som är nytt i
`homeassistant/CHANGELOG.md`. En version som redan är upplagd skrivs aldrig över.

| Var | Vad |
| --- | --- |
| `app/main.py` | Startar appen, kräver inloggning och visar felsidor |
| `app/sidor/` | Sidorna, en fil per område |
| `app/veckan.py` | Veckans plan, från förslag till inköpslista |
| `app/tjanster.py` | Det som sidorna delar, till exempel databasen och AI:n |
| `app/allergier.py`, `app/allergiord.py` | Allergispärrarna, och orden på danska, norska och engelska |
| `app/primat.py`, `app/prej.py` | Priskällorna för svenska och danska butiker |
| `app/lander.py` | Länderna och vilken priskälla de har |
| `app/sprak.py`, `app/oversattningar/` | Språken. Den svenska texten är nyckeln, och testerna säger till om en översättning saknas |
| `app/templates/`, `app/static/` | Mallar, utseende och skript |
| `docker/` | Den färdiga containern med Docker Compose, som i README |
| `unraid/` | Mallen för Unraid och guiden till den |
| `homeassistant/`, `repository.yaml` | Tillägget för Home Assistant och guiden till det |

Det appen använder direkt står i `requirements.in`. Alla versioner, även av det
som följer med på köpet, är låsta i `requirements.txt`. Ändra i den första och
uppdatera den andra:

```sh
pip install uv
uv pip compile --universal --python-version 3.13 --no-header requirements.in -o requirements.txt
```

`steg1/` innehåller testet som visade att Primats data räcker.

Hur appen planerades från början står i [planen](plan.md).
