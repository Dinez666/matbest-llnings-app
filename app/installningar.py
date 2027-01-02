"""Familjens val: vad som går att välja och hur svaren kontrolleras."""

import re

from . import allergier, lander
from .sprak import _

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
# Det som kan stå efter ordet, som i komjölksproteinallergi och äggfritt, läggs till i PATTERNS.
SAME_AS = {
    r"gluteeni\w*|glúten\w*|gluten\w*|celiaki\w*|cøliaki\w*|c[eo]liac\w*|keliakia|vete|hvede|hvete|wheat|vehnä|hveiti|"
    r"spannmål\w*": ["gluten"],
    r"la[ck]tos\w*|laktoosi\w*|mjölksocker|mælkesukker|melkesukker": ["laktos"],
    r"(ko)?mjölk|mejeri\w*|[kc]asein\w*|vassle\w*|(ko)?mælk|(ku)?melk|maito\w*|mjólk\w*|(cow'?s )?milk|whey|dairy": ["mjolk"],
    r"(höns)?ägg(vit(a|or)|ul(a|or))?|æg|eggs?|kananmuna\w*|muna": ["agg"],
    r"fisk|fish|kala|fiskur": ["fisk"],
    r"skaldjur\w*|skaldyr\w*|skalldyr\w*|shellfish|äyriäiset|skelfiskur": ["kraftdjur", "blotdjur"],
    r"kräftdjur\w*|krebsdyr|krepsdyr|crustaceans?|krabbadýr": ["kraftdjur"],
    r"blötdjur\w*|mollusk\w*|bløddyr|molluscs?|nilviäiset|lindýr": ["blotdjur"],
    r"jordnöt(ter)?|jordnød(der)?|peanøtt\w*|peanuts?|maapähkinä\w*|jarðhnet\w*": ["jordnotter"],
    # Nöt för sig självt kan vara nötkött.
    r"(träd)?nötter|trädnöt|nødder|nøtter|n(öt|ødde?|øtte?)(?=[ -]?(allerg|fri))|(tree )?nuts?|pähkinä\w*|hnetur": ["notter"],
    r"soja(bön(a|or)|bønner)?|soya|soy|soijaa?": ["soja"],
    r"(rot|blek|stjälk|knold|blad)?selleri|celery|celeriac|sellerí": ["selleri"],
    r"senap(sfrön?)?|sennep|mustard|sinappi|sinnep": ["senap"],
    r"sesam(frön?|frø)?|sesame|seesami\w*": ["sesam"],
    r"sulfit(er|ter)?|sulph?ites?|sulfiit\w*|súlfít|svaveldioxid|svovldioxid|svoveldioksid": ["sulfit"],
    r"lupin(er)?|lupiini|lúpína": ["lupin"],
}
# Flera saker i samma fält. Snedstreck räknas bara mellan två ord.
BETWEEN = re.compile(r"[,;()\n]|(?<=\w)\s*[/&+]\s*(?=\w)|\s(?:och|samt|eller|og|eða|ja|and|or)\s", re.IGNORECASE)
# Det som står runt ordet: allergisk mot kiwi, kiwiallergi och kiwifritt betyder alla kiwi.
SENSITIVE = r"allerg\w*|intoleran\w*|(?:över)?känslig\w*|overfølsom\w*"
BEFORE = re.compile(rf"^(?:.*\b(?:{SENSITIVE}) (?:mot|för|over ?for|to)|tåle?r? (?:inte|ej|ikke)|inte|ej|inga?|ingen|inget|utan|"
                    r"ikke|uden|uten|no|without) ", re.IGNORECASE)
AFTER = rf"(?:[ -]?(?:{SENSITIVE}|fri(?:a|tt|t|e)?|free))"
PATTERNS = [(re.compile(rf"(?:{words})(?:[es]?(?:[ -]?(?:protein|produ[kc]t)\w*|{AFTER}))*"), keys)
            for words, keys in SAME_AS.items()]
MEALS = {"frukost": "Frukost", "lunch": "Lunch", "middag": "Middag"}

DEFAULTS = {
    "equipment": ["spis", "ugn"], "allergens": [], "other_allergies": [],
    "adults": 2, "children": 0, "meals": ["middag"], "days": 5, "land": "se",
}


def _split(text):
    """Orden i fritexten, utan det som står runt dem."""
    parts = (" ".join(part.split()).strip(" .:!?") for part in BETWEEN.split(text))
    return [BEFORE.sub("", part) for part in parts if part]


def _own_word(word):
    """Kiwiallergi blir kiwi, och morotsallergi blir morot. Annars hittas ordet aldrig i ett recept."""
    plain = re.sub(rf"{AFTER}+$", "", word, flags=re.IGNORECASE)
    if plain == word or len(plain) < 2:
        return word
    joined = plain.endswith("s") and not allergier.is_familiar(plain) and allergier.is_familiar(plain[:-1])
    return plain[:-1] if joined else plain


def normalize(settings):
    """Flyttar det som är skrivet i fritext men finns som val, så att hela allergispärren gäller."""
    picked, other = set(settings["allergens"]), []
    for word in (part for text in settings["other_allergies"] for part in _split(text)):
        keys = next((keys for pattern, keys in PATTERNS if pattern.fullmatch(word.lower())), None)
        if keys:
            picked.update(keys)
        elif _own_word(word).lower() not in map(str.lower, other):
            other.append(_own_word(word))
    return {**settings, "allergens": [key for key in ALLERGENS if key in picked], "other_allergies": other}


def load(lager):
    """Familjens inställningar, eller None. Det som sparades av en äldre version tolkas som nu. land följer av butiken."""
    saved = lager.value("installningar")
    return {**normalize(saved), "land": lander.of((lager.value("butik") or {}).get("key"))} if saved else None


def avoided(settings):
    """Det familjen undviker, som text till AI:n."""
    words = [ALLERGENS[key] for key in settings["allergens"]] + settings["other_allergies"]
    text = ", ".join(words) or "inget"
    if "laktos" in settings["allergens"]:
        example = lander.LANDER[settings.get("land", "se")].lactose_free
        text += f'. Laktosfria varor går bra, men skriv då {example.split()[0]} i varans namn, till exempel "{example}"'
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
            errors.append(_("{label} ska vara ett tal mellan {low} och {high}.", label=_(label), low=low, high=high))
            return DEFAULTS[name]
        return value

    other = _split(str(form.get("other_allergies", "")))
    if len(other) > 20 or any(len(part) > 40 for part in other):
        errors.append(_("Ange högst 20 egna allergier, med högst 40 tecken i varje."))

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
        errors.append(_("Välj minst en sak att laga mat med."))
    if not settings["meals"]:
        errors.append(_("Välj minst en måltid."))
    return normalize(settings), errors
