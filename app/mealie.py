"""Skickar godkända recept och veckoplanen till Mealie (https://mealie.io)."""

import hashlib
import json
import re
from datetime import date, timedelta
from urllib.parse import quote

import httpx

from .kalender import plan_dates
from .sprak import _

ENTRY_TYPES = {"frukost": "breakfast", "lunch": "lunch", "middag": "dinner"}


class MealieFel(Exception):
    """Fel med en text som kan visas för användaren."""


def recipe_json(dish):
    """Receptet enligt schema.org, som Mealie läser."""
    source = dish.get("kalla")
    origin = " " + _("Från {site}: {url}", site=source["sajt"], url=source["url"]) if source else ""
    return {
        "@context": "https://schema.org", "@type": "Recipe", "name": dish["titel"],
        "description": dish["beskrivning"] + origin,
        "recipeYield": _("{count} portioner", count=dish["portioner"]),
        "totalTime": f"PT{dish['minuter']}M",
        "recipeIngredient": [f"{i['mangdtext']} {i['vara']}" for i in dish["ingredienser"]],
        "recipeInstructions": [{"@type": "HowToStep", "text": step} for step in dish["steg"]],
    }


class Mealie:
    def __init__(self, lager, url="", token="", transport=None):
        self.lager = lager
        self._default = {"url": url.strip().rstrip("/"), "token": token.strip()}
        self.http = httpx.Client(timeout=60, transport=transport)

    def _config(self):
        """Det som är ifyllt i appen gäller före .env."""
        return self.lager.value("mealie", self._default)

    @property
    def url(self):
        return self._config()["url"]

    def configure(self, url, token):
        """Sparar adress och nyckel. Tom nyckel behåller den gamla, men bara för samma adress."""
        url, token, old = url.strip().rstrip("/"), token.strip(), self._config()
        if not re.fullmatch(r"https?://[\w.-]+(:\d{1,5})?(/[\w./-]*)?", url):
            raise MealieFel(_("Skriv hela adressen, till exempel http://192.168.1.10:9925."))
        if not token and url != old["url"]:
            raise MealieFel(_("Fyll i nyckeln också när adressen är ny."))
        token = token or old["token"]
        if not token or not re.fullmatch(r"[\x21-\x7e]+", token):
            raise MealieFel(_("Nyckeln saknas eller innehåller otillåtna tecken."))
        if url != old["url"]:
            # Recept och måltider har andra id:n i en annan Mealie.
            self.lager.set("mealie-recept", {})
            self.lager.set("mealie-plan", {})
        self.lager.set("mealie", {"url": url, "token": token})

    def disconnect(self):
        self.lager.set("mealie", {"url": "", "token": ""})

    @property
    def ready(self):
        return all(self._config().values())

    def _call(self, method, path, missing_ok=False, **options):
        config = self._config()
        try:
            response = self.http.request(method, f"{config['url']}/api{path}",
                                         headers={"Authorization": f"Bearer {config['token']}"}, **options)
        except (httpx.HTTPError, httpx.InvalidURL):
            raise MealieFel(_("Det gick inte att nå Mealie. Kontrollera adressen under Kopplingar.")) from None
        if response.status_code == 404 and missing_ok:
            return None
        if response.status_code in (401, 403):
            raise MealieFel(_("Mealie godkänner inte nyckeln, eller så saknar kontot behörighet. "
                            "Kontrollera nyckeln under Kopplingar."))
        if not response.is_success:
            raise MealieFel(_("Mealie svarade med fel {code}.", code=response.status_code))
        try:
            return response.json()
        except ValueError:
            raise MealieFel(_("Svaret kom inte från Mealie. Kontrollera adressen under Kopplingar.")) from None

    def check(self):
        """Namnet på kontot som nyckeln hör till."""
        user = self._call("GET", "/users/self")
        return user.get("fullName") or user.get("username") or _("okänt konto")

    def _recipe(self, dish):
        """Receptets id och adressnamn i Mealie. Samma recept skickas bara en gång."""
        body = json.dumps(recipe_json(dish), ensure_ascii=False)
        key = hashlib.sha256(body.encode()).hexdigest()[:16]
        known = self.lager.value("mealie-recept", {})
        slug = known.get(key)
        recipe = self._call("GET", f"/recipes/{quote(slug)}", missing_ok=True) if slug else None
        if not recipe:
            slug = self._call("POST", "/recipes/create/html-or-json", json={"data": body, "includeTags": False})
            self.lager.set("mealie-recept", {**known, key: slug})
            recipe = self._call("GET", f"/recipes/{quote(slug)}")
        return recipe["id"], recipe.get("slug") or slug

    def withdraw(self, dates):
        """Tar bort måltiderna som appen har lagt in de dagarna. Returnerar det som är kvar."""
        sent = self.lager.value("mealie-plan", {})
        for entry_id, when in list(sent.items()):
            if when in dates:
                self._call("DELETE", f"/households/mealplans/{entry_id}", missing_ok=True)
                del sent[entry_id]
                self.lager.set("mealie-plan", sent)
        return sent

    def send(self, plan, progress=lambda text: None):
        """Lägger in planen och returnerar receptens adresser per plats.

        Bara måltider som appen själv har lagt in byts ut.
        """
        group = self._call("GET", "/users/self").get("groupSlug") or "home"
        start = date.fromisoformat(plan["start"])
        dates = plan_dates(plan)
        recipes, links = [], {}
        for number, dish in enumerate(plan["ratter"], 1):
            progress(_("Skickar recept till Mealie, {number} av {total}", number=number, total=len(plan["ratter"])))
            recipe_id, slug = self._recipe(dish)
            recipes.append((dish["plats"], recipe_id))
            links[dish["plats"]] = f"{self.url}/g/{quote(group)}/r/{quote(slug)}"
        sent = self.withdraw(dates)
        for slot, recipe_id in recipes:
            day, meal = slot.split("-")
            when = (start + timedelta(days=int(day) - 1)).isoformat()
            entry = self._call("POST", "/households/mealplans",
                               json={"date": when, "entryType": ENTRY_TYPES[meal], "recipeId": recipe_id})
            sent[str(entry["id"])] = when
            self.lager.set("mealie-plan", sent)
        return links
