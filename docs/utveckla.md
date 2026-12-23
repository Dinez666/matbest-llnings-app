# Utveckla

[Till README](../README.md)

```sh
python -m venv .venv && . .venv/bin/activate
pip install -r requirements-dev.txt
python -m pytest
ruff check .
```

GitHub kör samma sak vid varje ändring, letar efter kända sårbarheter i
beroendena och ser att containern går att bygga och starta. Går allt igenom i
`main` läggs containern upp på `ghcr.io/dinez666/matbest-llnings-app`, där Unraid
hämtar den.

| Var | Vad |
| --- | --- |
| `app/main.py` | Startar appen, kräver inloggning och visar felsidor |
| `app/sidor/` | Sidorna, en fil per område |
| `app/veckan.py` | Veckans plan, från förslag till inköpslista |
| `app/tjanster.py` | Det som sidorna delar, till exempel databasen och AI:n |
| `app/allergier.py` | Allergispärrarna |
| `app/templates/`, `app/static/` | Mallar, utseende och skript |
| `unraid/` | Mallen för Unraid och guiden till den |

Det appen använder direkt står i `requirements.in`. Alla versioner, även av det
som följer med på köpet, är låsta i `requirements.txt`. Ändra i den första och
uppdatera den andra:

```sh
pip install uv
uv pip compile --universal --python-version 3.13 --no-header requirements.in -o requirements.txt
```

`steg1/` innehåller testet som visade att Primats data räcker.

Hur appen planerades från början står i [planen](plan.md).
