"""Veckoplanen: frågan till AI:n, kontrollen av svaret och familjens val."""

import json
import re
from datetime import date, timedelta

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from . import allergier, butiker, sprak
from .ai import AiFel, OgiltigtSvar
from .installningar import ALLERGENS, EQUIPMENT, EU_ALLERGENS, MEALS, avoided
from .lander import LANDER
from .sprak import _

BATCH = 7  # Rätter per anrop. Mindre anrop ger färre avbrutna svar.
ATTEMPTS = 3
OFFER_LIMIT = {"ollama": 80}
DEFAULT_OFFER_LIMIT = 250
PRICE_LIMIT = 150
MAX_BOXES = 12  # Matlådor per rätt.
MAX_DAYS = 14  # Dagar per plan. Fler ger många anrop till AI:n och priser som hinner bli gamla.
DAYS = ("Måndag", "Tisdag", "Onsdag", "Torsdag", "Fredag", "Lördag", "Söndag")
UNITS = ("g", "ml", "st")
FILLER = {"med", "och", "i", "på", "till", "en", "ett", "klassisk", "enkel", "krämig", "snabb", "hemlagad"}
DISLIKED_IN_PROMPT = 100

SYSTEM = """Du planerar mat för en {family} familj och svarar på {language}.{split}
Skriv vardagliga, fullständiga recept som går att laga utan andra källor.

Regler:
- Allergierna är absoluta. Använd aldrig en ingrediens som innehåller eller brukar innehålla det familjen undviker, inte heller som valfritt tillbehör, och nämn den inte i stegen.
- Använd bara den köksutrustning som räknas upp. Vanliga redskap som kniv, skål och kastrull behöver inte nämnas.
- Utgå från erbjudandena när det ger bra mat, men välj inte en vara bara för att den är nedsatt.
- Variera protein, tillbehör och tillagning. Låt gärna samma färskvara räcka till två rätter så att mindre slängs.
- Mängderna gäller alla portioner tillsammans.

Fält för varje ingrediens:
- vara: varans allmänna namn i en {shop} matbutik, utan märke och mängd, till exempel {examples}. Skriv samma vara likadant, och i samma enhet, i alla rätter.
- mangd och enhet: hur mycket som går åt, i den enhet varan säljs i. Fasta varor, även grönsaker, i g. Vätskor i ml. Ägg och liknande i st. Aldrig 0, inte heller efter smak.
- mangdtext: mängden som den står i receptet, till exempel "3 dl" eller "2 gula lökar".
- allergener: de allergener i listan som varan innehåller eller brukar innehålla. Tom lista om inga.
- basvara: true för sådant de flesta har hemma, som salt, peppar, olja, socker och torkade kryddor. Annars false."""  # noqa: E501
LANGUAGE_NAMES = {"sv": "svenska", "da": "danska", "nb": "norska", "en": "engelska"}


def recipe_language(land):
    """Appens språk om allergispärren kan läsa det, annars butikens. Se allergiord.py."""
    chosen = sprak.current()
    return chosen if chosen in LANGUAGE_NAMES else LANDER[land].language


def system(land):
    """Instruktionen till AI:n. Varorna skrivs alltid på butikens språk, så att de går att söka efter och kontrollera."""
    country, language = LANDER[land], recipe_language(land)
    split = ""
    if language != country.language:
        shop = LANGUAGE_NAMES[country.language]
        split = f" Fälten vara och mangdtext skriver du däremot på {shop}, eftersom butikens varor heter så."
    if language in ("da", "nb"):  # "Smør formen" ser annars ut som att rätten innehåller smör.
        split += ' Skriv "pensl" och inte "smør" när du menar att smörja en form.'
    first, second, third = (f'"{word}"' for word in country.examples)
    return SYSTEM.format(family=country.family, language=LANGUAGE_NAMES[language], split=split, shop=country.shop,
                         examples=f"{first}, {second} eller {third}")


class Ingrediens(BaseModel):
    model_config = ConfigDict(extra="ignore")
    vara: str = Field(min_length=1, max_length=60)
    mangd: float = Field(gt=0, le=20_000)
    enhet: str = Field(pattern=f"^({'|'.join(UNITS)})$")
    mangdtext: str = Field(min_length=1, max_length=60)
    allergener: list[str]
    basvara: bool

    @field_validator("mangd", mode="before")
    @classmethod
    def _some(cls, value):
        """Salt efter smak får ofta mängden 0. Det ska inte fälla hela rätten."""
        return value or 1


class Ratt(BaseModel):
    model_config = ConfigDict(extra="ignore")
    plats: str
    titel: str = Field(min_length=1, max_length=120)
    beskrivning: str = Field(max_length=400)
    minuter: int = Field(gt=0, le=1440)
    utrustning: list[str]
    ingredienser: list[Ingrediens] = Field(min_length=1, max_length=40)
    steg: list[str] = Field(min_length=1, max_length=30)

    @field_validator("beskrivning", mode="before")
    @classmethod
    def _short(cls, value):
        return value[:400] if isinstance(value, str) else value


def object_schema(**properties):
    return {"type": "object", "properties": properties, "required": list(properties), "additionalProperties": False}


def schema(slots, equipment):
    text, array = {"type": "string"}, lambda items: {"type": "array", "items": items}
    return object_schema(ratter=array(object_schema(
        plats={"type": "string", "enum": slots}, titel=text, beskrivning=text, minuter={"type": "integer"},
        utrustning=array({"type": "string", "enum": equipment}),
        ingredienser=array(object_schema(
            vara=text, mangd={"type": "number"}, enhet={"type": "string", "enum": list(UNITS)}, mangdtext=text,
            allergener=array({"type": "string", "enum": EU_ALLERGENS}), basvara={"type": "boolean"})),
        steg=array(text))))


def slots_for(settings, days, boxed=(), boxes=0):
    """Platserna att fylla, och hur många matlådor som läggs på var och en.

    days och boxed är dagarnas nummer i planen. Räcker matlådorna till hela familjen planeras ingen lunch dagen efter.
    """
    slots, matlador, covered = [], {}, None
    for day in days:
        for meal in MEALS:
            if meal not in settings["meals"] or (meal == "lunch" and day == covered):
                continue
            slot = f"{day}-{meal}"
            slots.append(slot)
            if boxes and day in boxed and meal == box_meal(settings):
                matlador[slot] = boxes
                if boxes >= settings["adults"] + settings["children"]:
                    covered = day + 1
    return slots, matlador


def day_label(when):
    return f"{_(DAYS[when.weekday()])} {when.day}/{when.month}"


def slot_label(plan, slot):
    day, meal = slot.split("-")
    return day_label(date.fromisoformat(plan["start"]) + timedelta(days=int(day) - 1)), _(MEALS[meal])


def box_meal(settings):
    """Måltiden som matlådorna läggs på: middagen, eller lunchen om ingen middag planeras."""
    return next((meal for meal in ("middag", "lunch") if settings and meal in settings["meals"]), None)


def lunchboxes(settings, slot):
    return settings.get("matlador", {}).get(slot, 0)


def portions(settings, slot):
    return settings["adults"] + settings["children"] + lunchboxes(settings, slot)


FRACTIONS = {"½": 0.5, "¼": 0.25, "¾": 0.75, "⅓": 1 / 3, "⅔": 2 / 3}
AMOUNT = re.compile(r"\d+ ?[½¼¾⅓⅔]|[½¼¾⅓⅔]|\d+ \d/\d|\d/\d|\d+(?:[.,]\d+)?")


def _number(text):
    total = 0.0
    for part in re.findall(r"[½¼¾⅓⅔]|\d/\d|\d+(?:[.,]\d+)?", text):
        top, _slash, bottom = part.partition("/")
        total += FRACTIONS.get(part) or float(top.replace(",", ".")) / float(bottom or 1)
    return total


def scale_text(text, factor):
    """Räknar om mängden i "3 dl" eller "1-2 lökar". Bara den första mängden, så att "2 burkar à 400 g" blir rätt."""
    first = AMOUNT.search(text)
    if not first:
        return text
    end = first.end()
    span = re.match(rf"\s*[-–]\s*(?:{AMOUNT.pattern})", text[end:])
    end += span.end() if span else 0

    def scaled(match):
        value = _number(match[0]) * factor
        return f"{round(value, 2 if value < 1 else 1 if value < 20 else 0):g}".replace(".", ",")

    rest = text[end:]
    if re.match(r"\s*(?:g|hg|kg|ml|cl|dl|l|msk|tsk|spsk|ss|ts|tbsp|tsp|cups?)\b", rest):
        rest = re.sub(r"\s*\([^)]*\d[^)]*\)", "", rest)  # "400 g (1 burk)" skulle annars bli fel.
    return text[:first.start()] + AMOUNT.sub(scaled, text[first.start():end]) + rest


def with_portions(dish, family, boxes):
    """Rätten omräknad till familjen och matlådorna. Utgår alltid från det ursprungliga receptet."""
    base = dish.get("bas") or {"portioner": dish["portioner"], "ingredienser": dish["ingredienser"]}
    count = family + boxes
    factor = count / base["portioner"]
    items = [{**i, "mangd": round(i["mangd"] * factor, 2), "mangdtext": scale_text(i["mangdtext"], factor)}
             for i in base["ingredienser"]] if factor != 1 else base["ingredienser"]
    return {**dish, "ingredienser": items, "portioner": count, "matlador": boxes, "bas": base}


def family_notes(settings, slots):
    """Det AI:n behöver veta om matlådor och skafferiet."""
    notes = []
    boxed = [slot for slot in slots if lunchboxes(settings, slot)]
    if boxed:
        notes.append("De här rätterna ska också räcka till matlådor, så välj mat som går bra att värma: "
                     + ", ".join(boxed) + ".")
    if settings.get("at_upp"):
        notes.append("Det här finns i kylen eller går snart ut. Använd det i första hand, och senast den dag som anges: "
                     + ", ".join(settings["at_upp"]) + ". Räcker mängden inte till en rätt får resten köpas.")
    if settings.get("frys"):
        notes.append("Det här finns i frysen och får gärna användas: " + ", ".join(settings["frys"]) + ".")
    if settings.get("hemma"):
        notes.append("Basvaror som redan finns hemma och gärna får användas: " + ", ".join(settings["hemma"]) + ".")
    return notes


def offer_lines(rows, limit):
    """Erbjudanden på råvaror först, i den ordning som sidan visar dem."""
    lines = []
    for category, offers in butiker.group_offers(rows).items():
        if re.search(r"godis|glass|snacks|dryck|slik|drikke", category.lower()):
            continue
        for row in offers:
            brand = f" ({row['brand']})" if row.get("brand") else ""
            lines.append(f"- {row['name']}{brand}, {row['offer_price']:g} kr [{category}]")
    return lines[:limit]


def _title_words(title):
    return {allergier._stem(w) for w in re.findall(r"[^\W\d_]+", title.lower())} - FILLER


def same_dish(first, second):
    """Om två titlar är samma rätt med lite andra ord, till exempel "Klassisk köttfärssås" och "Köttfärssås"."""
    a, b = _title_words(first), _title_words(second)
    if not a or not b:
        return first.lower() == second.lower()
    return len(a & b) / len(a | b) >= 0.6


def build_prompt(settings, slots, offers, avoid_titles, favorites, wish, problems, disliked=(), price_lines=()):
    meals = ", ".join(f"{slot} (dag {slot.split('-')[0]}, {MEALS[slot.split('-')[1]].lower()})" for slot in slots)
    parts = [
        f"Föreslå en rätt för var och en av dessa platser: {meals}.",
        f"Familjen är {settings['adults']} vuxna och {settings['children']} barn. Portioner per rätt: "
        + ", ".join(f"{slot}: {portions(settings, slot)}" for slot in slots) + ".",
        "Köksutrustning: " + ", ".join(f"{EQUIPMENT[key]} ({key})" for key in settings["equipment"]) + ".",
        avoided(settings),
        *family_notes(settings, slots),
    ]
    if wish:
        parts.append(f"Familjens önskemål för veckan: {wish}")
    if favorites:
        parts.append("Rätter familjen gillar, som inspiration: " + "; ".join(favorites) + ".")
    if avoid_titles:
        parts.append("Föreslå inte dessa rätter igen: " + "; ".join(avoid_titles) + ".")
    if disliked:
        parts.append("Familjen tyckte inte om de här rätterna. Föreslå dem aldrig, och inte heller snarlika rätter: "
                     + "; ".join(disliked[:DISLIKED_IN_PROMPT]) + ".")
    if problems:
        parts.append("Ett tidigare förslag underkändes. Undvik detta:\n" + "\n".join(f"- {p}" for p in problems))
    if price_lines:
        parts.append("Ordinarie priser på vanliga varor i butiken, för att hålla kostnaden rimlig:\n"
                     + "\n".join(price_lines))
    parts.append("Butikens erbjudanden just nu:\n" + ("\n".join(offers) if offers else "(inga)"))
    return "\n\n".join(parts)


def rule_breaks(dish, settings):
    """Varför en rätt inte får användas. Tom lista om allt är bra."""
    allergens, other = settings["allergens"], settings["other_allergies"]
    problems = []

    def labels(hits):
        return ", ".join(_(ALLERGENS.get(hit, hit)).lower() for hit in hits)

    for item in dish["ingredienser"]:
        verdict, hits = allergier.judge(item["vara"], allergens, other, item["allergener"])
        # Mängdtexten kan nämna en annan vara, till exempel "2 dl grädde".
        hits = hits or allergier.contains(item["mangdtext"], allergier.relevant(item["vara"], allergens), other)
        if hits:
            problems.append(f"{dish['titel']}: {item['vara']} ({labels(hits)})")
    if not problems:
        hits = allergier.mentioned(" ".join([dish["titel"], dish["beskrivning"], *dish["steg"]]),
                                   [item["vara"] for item in dish["ingredienser"]], allergens, other)
        if hits:
            problems.append(_("{title}: texten nämner {allergens}", title=dish["titel"], allergens=labels(hits)))
    missing = [_(EQUIPMENT.get(key, key)) for key in dish["utrustning"] if key not in settings["equipment"]]
    if missing:
        problems.append(_("{title}: kräver {equipment}, som inte finns", title=dish["titel"],
                          equipment=", ".join(missing).lower()))
    return problems


def needs_approval(dish, settings, approved):
    """Ingredienser som en människa måste godkänna innan rätten får handlas."""
    return [item["vara"] for item in dish["ingredienser"]
            if item["vara"].lower() not in approved
            and allergier.judge(item["vara"], settings["allergens"], settings["other_allergies"])[0] == "okänd"]


def suggest(ai, settings, slots, rows, avoid_titles, favorites, wish="", progress=lambda text: None,
            disliked=(), price_lines=()):
    """En godkänd rätt per plats. Kastar AiFel om AI:n inte klarar alla, med rätterna som blev klara i dishes."""
    done = {}
    try:
        _fill(done, ai, settings, slots, rows, avoid_titles, favorites, wish, progress, disliked, price_lines)
    except AiFel as error:
        error.dishes = [done[slot] for slot in slots if slot in done]
        raise
    return [done[slot] for slot in slots]


def _fill(done, ai, settings, slots, rows, avoid_titles, favorites, wish, progress, disliked, price_lines):
    """Lägger rätterna i done, efter plats."""
    offers = offer_lines(rows, OFFER_LIMIT.get(ai.config()["provider"], DEFAULT_OFFER_LIMIT))
    for start in range(0, len(slots), BATCH):
        missing, problems, details = slots[start:start + BATCH], [], []
        for attempt in range(ATTEMPTS):
            progress(_("Föreslår rätter, {done} av {total} klara", done=len(done), total=len(slots)))
            titles = avoid_titles + [dish["titel"] for dish in done.values()]
            wrong = list(dict.fromkeys([*problems, *details]))
            prompt = build_prompt(settings, missing, offers, titles, favorites, wish, wrong, disliked, price_lines)
            try:
                answer = ai.ask(system(settings.get("land", "se")), prompt, schema(missing, settings["equipment"]))
                dishes = answer["ratter"]
                if not isinstance(dishes, list):
                    raise TypeError
            except (KeyError, TypeError):
                problems, details = [_("Svaret följde inte formatet.")], []
                continue
            except OgiltigtSvar as error:
                problems, details = [str(error)], []
                continue
            problems, details = [], []
            used = {title.lower() for title in titles}
            for raw in dishes:
                try:
                    dish = Ratt.model_validate(raw).model_dump()
                except ValidationError as error:
                    problems.append(_("En rätt följde inte formatet."))
                    # AI:n får veta vad som var fel. Annars gör den lätt om samma sak.
                    details += [f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in error.errors()[:3]]
                    continue
                if dish["plats"] not in missing or dish["plats"] in done:
                    continue
                breaks = rule_breaks(dish, settings)
                # En upprepning är hellre än ingen plan alls, så på sista försöket godtas den.
                if dish["titel"].lower() in used and attempt < ATTEMPTS - 1:
                    breaks.append(_("{title}: finns redan i planen eller föreslogs nyligen", title=dish["titel"]))
                if any(same_dish(dish["titel"], title) for title in disliked):
                    breaks.append(_("{title}: familjen tyckte inte om den", title=dish["titel"]))
                if breaks:
                    problems += breaks
                    continue
                used.add(dish["titel"].lower())
                done[dish["plats"]] = {**dish, "portioner": portions(settings, dish["plats"]),
                                       "matlador": lunchboxes(settings, dish["plats"])}
            missing = [slot for slot in missing if slot not in done]
            if not missing:
                break
        else:
            reason = " " + _("Senaste problemet: {problem}.", problem=problems[0].rstrip(".")) if problems else ""
            raise OgiltigtSvar(_("AI:n hittade inte rätter som klarar alla regler på {count} försök.", count=ATTEMPTS) + reason)


def fingerprint(settings):
    """Ändras när allergierna ändras, så att gamla godkännanden inte följer med."""
    return json.dumps([sorted(settings["allergens"]), sorted(w.lower() for w in settings["other_allergies"])])
