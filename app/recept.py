"""Recept från receptsajter: hittar dem i sajternas egna adresslistor och läser det strukturerade receptet på sidan.

Bara sajter som släpper in appen är med. ICA stoppar automatiska besök, och Coops sidor saknar läsbara recept.
Recepten sparas för familjens eget bruk, med länk till originalet.
"""

import html
import json
import random
import re
import time
from datetime import datetime, timedelta, timezone
from urllib.parse import urlsplit
from xml.etree import ElementTree

import httpx

from .sprak import _

SITES = {
    "arla": {"name": "Arla", "host": "www.arla.se", "path": "/recept/",
             "list": "https://www.arla.se/sitemap.xml?type=Modules.Recipes.Business.SitemapUrlWriter.RecipeSitemapUrlWriter"},
    "koket": {"name": "Köket", "host": "www.koket.se", "path": "/", "list": "https://www.koket.se/sitemap.xml"},
}
AGENT = "familjens-matapp/1.0"
LIST_MAX_AGE = timedelta(days=30)
PAUSE = 1  # Sekunder mellan sidorna, för att inte belasta sajterna.
LARGEST_PAGE = 3_000_000
SAMPLE = 150
SWEET = re.compile(r"kaka|kakor|tarta|dessert|glass|godis|tryffel|kola|muffin|bull(?:e|ar)|drink|cocktail|martini|"
                   r"smoothie|juice|lemonad|marmelad|sylt|saft|glogg|choklad|cheesecake|mousse|fudge|marang|bakelse|"
                   r"kladd|cookie|brownie|semla|semlor|pepparkak|likor|te-|kaffe|banoff|rabarber|smulpaj|appelpaj|barpaj|tips|guide|tavling|vin-")
FOOD = {
    "middag": re.compile(r"gryta|soppa|pasta|spagett|spaghett|kyckling|lax|fisk|torsk|sej|rak|fars|biff|bollar|korv|"
                         r"gratang|paj|ris(?:otto|-)|wok|taco|lasagne|pizza|burg|curry|flask|kotlett|schnitzel|lada|"
                         r"kebab|nudl|linsgr|bon(?:gryta|or)|halloumi|tofu|pannkak|potatis|stroganoff|bowl|pytt|omelett"),
    "frukost": re.compile(r"grot|omelett|agg|yoghurt|granola|musli|macka|smorgas|frukost|pannkak|overnight|scones"),
}
FOOD["lunch"] = re.compile(FOOD["middag"].pattern + r"|sallad|macka|wrap|toast")
SKIP_CATEGORIES = re.compile(r"dessert|efterrätt|fika|dryck|bakning|bröd|godis", re.IGNORECASE)
MAIN_CATEGORIES = re.compile(r"huvudrätt|middag|lunch|frukost|brunch|vardag", re.IGNORECASE)


class ReceptFel(Exception):
    """Fel med en text som kan visas för användaren."""


def fold(text):
    """Som i sajternas adresser: små bokstäver utan prickar."""
    return text.lower().translate(str.maketrans("åäöéèü", "aaoeeu"))


def _text(value):
    value = html.unescape(re.sub(r"<[^>]+>", " ", html.unescape(str(value or ""))))
    return " ".join(value.split())


def _minutes(value):
    found = re.fullmatch(r"P(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:\d+S)?)?", str(value or ""))
    days, hours, minutes = (int(part or 0) for part in found.groups()) if found else (0, 0, 0)
    return days * 1440 + hours * 60 + minutes


def _steps(value):
    if isinstance(value, str):
        return [_text(line) for line in re.split(r"\n+", value) if _text(line)]
    steps = []
    for part in value or []:
        if isinstance(part, dict) and part.get("itemListElement"):
            steps += _steps(part["itemListElement"])
        else:
            text = _text(part.get("text") or part.get("name")) if isinstance(part, dict) else _text(part)
            steps += [text] if text else []
    return steps


def _objects(page):
    for block in re.findall(r"<script[^>]*application/ld(?:\+|&#x2B;)json[^>]*>(.*?)</script>", page, re.DOTALL):
        try:
            data = json.loads(block, strict=False)
        except ValueError:
            continue
        for item in data if isinstance(data, list) else [data]:
            if isinstance(item, dict):
                yield from item["@graph"] if isinstance(item.get("@graph"), list) else [item]


def parse(page):
    """Receptet i sidans schema.org-data, eller None om sidan inte är ett komplett recept."""
    for item in _objects(page):
        kind = item.get("@type") if isinstance(item, dict) else None
        if "Recipe" not in (kind if isinstance(kind, list) else [kind]):
            continue
        amount = re.search(r"\d+", str(item.get("recipeYield") or ""))
        lines = [_text(line) for line in item.get("recipeIngredient") or []]
        recipe = {
            "titel": _text(item.get("name"))[:120], "beskrivning": _text(item.get("description"))[:400],
            "minuter": _minutes(item.get("totalTime")) or _minutes(item.get("prepTime")) + _minutes(item.get("cookTime")),
            "portioner": int(amount.group()) if amount else 0,
            "rader": [line for line in lines if line and not line.endswith(":")],  # Inte rubriker som "Till såsen:".
            "steg": _steps(item.get("recipeInstructions")),
        }
        category = item.get("recipeCategory") or ""
        category = " ".join(category) if isinstance(category, list) else category
        if SKIP_CATEGORIES.search(category) and not MAIN_CATEGORIES.search(category):
            return None
        complete = recipe["titel"] and 1 <= len(recipe["rader"]) <= 35 and 1 <= len(recipe["steg"]) <= 30
        return recipe if complete and 1 <= recipe["portioner"] <= 20 else None
    return None


class Receptsajter:
    def __init__(self, lager, http=None, pause=PAUSE):
        self.lager, self.http, self.pause = lager, http or httpx.Client(timeout=30), pause

    def _get(self, url, host):
        """Följer bara omdirigeringar inom samma sajt."""
        for _attempt in range(4):
            parts = urlsplit(url)
            if parts.scheme != "https" or parts.netloc != host:
                return None
            try:
                response = self.http.get(url, headers={"User-Agent": AGENT}, follow_redirects=False)
            except httpx.HTTPError:
                return None
            if not response.is_redirect:
                return response.text if response.is_success else None
            url = str(response.url.join(response.headers.get("location", "")))
        return None

    def addresses(self, site):
        """Sista delen av alla receptadresser på sajten. Listan hämtas en gång i månaden."""
        info, key = SITES[site], f"receptlista:{site}"
        saved, when = self.lager.get(key)
        if saved and datetime.now(timezone.utc) - when < LIST_MAX_AGE:
            return saved
        prefix, found = f"https://{info['host']}{info['path']}", []
        try:
            for node in ElementTree.fromstring((self._get(info["list"], info["host"]) or "").encode()).iter():
                address = (node.text or "").strip()
                if node.tag.endswith("}loc") and address.startswith(prefix):
                    slug = address.removeprefix(prefix).strip("/")
                    if re.fullmatch(r"[a-z0-9-]+", slug):
                        found.append(slug)
        except ElementTree.ParseError:
            pass
        if found:
            self.lager.set(key, found)
        elif not saved:
            raise ReceptFel(_("Det gick inte att hämta recept från {site} just nu. Försök senare eller låt AI:n skapa recepten.",
                              site=info["name"]))
        return found or saved

    def candidates(self, sites, meals, words, seen):
        """Ett blandat urval adresser som ser ut som rätter till måltiderna. words lyfts fram, till exempel dagens erbjudanden."""
        chosen, lists, error = [], {}, None
        for site in sites:
            try:
                lists[site] = self.addresses(site)
            except ReceptFel as problem:  # Den andra sajten kan räcka.
                error = problem
        if not lists:
            raise error
        for site, slugs in lists.items():
            fitting = [slug for slug in slugs if (site, slug) not in seen and not SWEET.search(slug)
                       and any(FOOD[meal].search(slug) for meal in meals)]
            random.shuffle(fitting)
            size = SAMPLE // len(lists)
            wanted = [slug for slug in fitting if any(word in slug for word in words)][:size // 2]
            rest = [slug for slug in fitting if slug not in wanted]
            chosen += [(site, slug) for slug in [*wanted, *rest][:size]]
        random.shuffle(chosen)
        return chosen

    def read(self, site, slug):
        info = SITES[site]
        url = f"https://{info['host']}{info['path']}{slug}" + ("/" if site == "arla" else "")
        time.sleep(self.pause)
        page = self._get(url, info["host"])
        recipe = parse(page) if page and len(page) < LARGEST_PAGE else None
        return recipe and {**recipe, "kalla": {"sajt": info["name"], "url": url}}
