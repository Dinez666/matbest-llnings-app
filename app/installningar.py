"""Familjens val: vad som går att välja och hur svaren kontrolleras."""

import re

EQUIPMENT = {
    "spis": "Spis", "ugn": "Ugn", "mikro": "Mikro", "airfryer": "Airfryer", "fritos": "Fritös",
    "grill": "Grill", "slowcooker": "Slow cooker", "tryckkokare": "Tryckkokare", "riskokare": "Riskokare",
    "stavmixer": "Stavmixer", "matberedare": "Matberedare", "vaffeljarn": "Våffeljärn",
}
# De 14 allergener som ska framhävas enligt EU-förordning 1169/2011, bilaga II, och laktos.
ALLERGENS = {
    "gluten": "Gluten", "kraftdjur": "Kräftdjur", "agg": "Ägg", "fisk": "Fisk", "jordnotter": "Jordnötter",
    "soja": "Soja", "mjolk": "Mjölk", "laktos": "Laktos", "notter": "Nötter", "selleri": "Selleri", "senap": "Senap",
    "sesam": "Sesam", "sulfit": "Sulfit", "lupin": "Lupin", "blotdjur": "Blötdjur",
}
EU_ALLERGENS = [key for key in ALLERGENS if key != "laktos"]  # Det som märks ut på varor. Laktos räknas som mjölk.
# Det familjen kan skriva själv men som hör till ett val ovan. Annars söks bara efter ordet: "gluten" hittar inte vetemjöl.
SAME_AS = {
    r"gluten\w*|celiaki\w*|vete(allergi|protein)?": ["gluten"],
    r"laktos\w*": ["laktos"],
    r"(ko)?mjölk(protein\w*|allergi\w*|produkter)?|mejeri\w*|kasein": ["mjolk"],
    r"ägg(allergi\w*|vita)?": ["agg"],
    r"fisk(allergi\w*)?": ["fisk"],
    r"skaldjur\w*": ["kraftdjur", "blotdjur"],
    r"kräftdjur\w*": ["kraftdjur"],
    r"blötdjur\w*": ["blotdjur"],
    r"jordnöt(ter|sallergi\w*)?": ["jordnotter"],
    r"(träd)?nötter|nötallergi\w*": ["notter"],
    r"soja(protein|bönor|allergi\w*)?": ["soja"],
    r"selleri(allergi\w*)?": ["selleri"],
    r"senap(sallergi\w*)?": ["senap"],
    r"sesam(frön?|allergi\w*)?": ["sesam"],
    r"sulfit(er)?": ["sulfit"],
    r"lupin(er)?": ["lupin"],
}
MEALS = {"frukost": "Frukost", "lunch": "Lunch", "middag": "Middag"}

DEFAULTS = {
    "equipment": ["spis", "ugn"], "allergens": [], "other_allergies": [],
    "adults": 2, "children": 0, "meals": ["middag"], "days": 5,
}


def normalize(settings):
    """Flyttar det som är skrivet i fritext men finns som val, så att hela allergispärren gäller."""
    picked, other = set(settings["allergens"]), []
    for word in settings["other_allergies"]:
        keys = next((keys for pattern, keys in SAME_AS.items() if re.fullmatch(pattern, word.lower())), None)
        if keys:
            picked.update(keys)
        else:
            other.append(word)
    return {**settings, "allergens": [key for key in ALLERGENS if key in picked], "other_allergies": other}


def load(lager):
    """Familjens inställningar, eller None. Det som sparades av en äldre version tolkas som nu."""
    saved = lager.value("installningar")
    return normalize(saved) if saved else None


def avoided(settings):
    """Det familjen undviker, som text till AI:n."""
    words = [ALLERGENS[key] for key in settings["allergens"]] + settings["other_allergies"]
    text = ", ".join(words) or "inget"
    if "laktos" in settings["allergens"]:
        text += '. Laktosfria varor går bra, men skriv då laktosfri i varans namn, till exempel "laktosfri grädde"'
    return f"Familjen undviker helt: {text}."


def parse(form):
    """Tolkar formuläret. Returnerar (inställningar, felmeddelanden)."""
    errors = []

    def chosen(name, options):
        picked = set(form.getlist(name))
        return [key for key in options if key in picked]

    def number(name, label, low, high):
        try:
            value = int(form.get(name, ""))
        except (TypeError, ValueError):
            value = None
        if value is None or not low <= value <= high:
            errors.append(f"{label} ska vara ett tal mellan {low} och {high}.")
            return DEFAULTS[name]
        return value

    other = []
    for part in str(form.get("other_allergies", "")).replace("\n", ",").split(","):
        part = " ".join(part.split())
        if part and part.lower() not in (seen.lower() for seen in other):
            other.append(part)
    if len(other) > 20 or any(len(part) > 40 for part in other):
        errors.append("Ange högst 20 egna allergier, med högst 40 tecken i varje.")

    settings = {
        "equipment": chosen("equipment", EQUIPMENT),
        "allergens": chosen("allergens", ALLERGENS),
        "other_allergies": other,
        "adults": number("adults", "Antal vuxna", 1, 12),
        "children": number("children", "Antal barn", 0, 12),
        "meals": chosen("meals", MEALS),
        "days": number("days", "Antal dagar", 1, 7),
    }
    if not settings["equipment"]:
        errors.append("Välj minst en sak att laga mat med.")
    if not settings["meals"]:
        errors.append("Välj minst en måltid.")
    return normalize(settings), errors
