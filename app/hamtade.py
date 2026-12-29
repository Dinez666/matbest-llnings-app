"""Veckans rätter från receptsajter: AI:n väljer bland riktiga recept och översätter ingredienserna till inköpslistan."""

import re

from pydantic import ValidationError

from . import allergier, planering, recept
from .ai import AiFel, OgiltigtSvar
from .installningar import EQUIPMENT, EU_ALLERGENS, MEALS, avoided
from .sprak import _

ATTEMPTS = 3
CHOICES = 3  # Förslag per måltid, så att det finns reserver när ett recept inte passar.

CHOOSE = """Du planerar mat för en svensk familj. Du får en numrerad lista med rubriker på recept från svenska receptsajter.
Rubrikerna saknar å, ä och ö. Välj recept till varje måltid.
- Välj bara fullständiga måltider, inte tillbehör, såser, bakverk eller artiklar.
- Välj inget som sannolikt innehåller det familjen undviker eller kräver utrustning som saknas.
- Variera protein och tillagning mellan måltiderna, och utgå gärna från erbjudandena.
- Ge det bästa valet först och sedan reserver. Använd varje nummer högst en gång."""

INTERPRET = """Du översätter ingredienslistor från svenska recept till varor i en matbutik. Ändra inte rätten.
Varje ingrediensrad har ett nummer. Alla rader ska finnas med i svaret. En rad med flera varor blir flera ingredienser med samma nummer.
- rad: radens nummer.
- vara: varans allmänna namn i butiken, utan märke och mängd, till exempel "gul lök" eller "krossade tomater". Välj den första varan om raden säger "eller".
- mangd och enhet: hur mycket som går åt, omräknat till det antal portioner som efterfrågas, i den enhet varan säljs i. Fasta varor, även grönsaker, i g. Vätskor i ml. Ägg och liknande i st. Aldrig 0, inte heller efter smak.
- mangdtext: samma omräknade mängd som man skriver den i ett recept, till exempel "3 dl".
- allergener: de allergener i listan som varan innehåller eller brukar innehålla. Tom lista om inga.
- basvara: true för sådant de flesta har hemma, som salt, peppar, olja, socker och torkade kryddor. Annars false.
Fält för varje recept:
- minuter: total tid. Uppskatta om den saknas.
- utrustning: den utrustning i listan som stegen kräver. Ta bara med det som verkligen behövs."""  # noqa: E501


def _choose_schema(slots, count):
    return planering.object_schema(val={"type": "array", "items": planering.object_schema(
        plats={"type": "string", "enum": slots}, nummer={"type": "array", "items": {"type": "integer"}})})


def _interpret_schema(slots):
    text, array = {"type": "string"}, lambda items: {"type": "array", "items": items}
    return planering.object_schema(recept=array(planering.object_schema(
        plats={"type": "string", "enum": slots}, minuter={"type": "integer"},
        utrustning=array({"type": "string", "enum": list(EQUIPMENT)}),
        ingredienser=array(planering.object_schema(
            rad={"type": "integer"}, vara=text, mangd={"type": "number"},
            enhet={"type": "string", "enum": list(planering.UNITS)}, mangdtext=text,
            allergener=array({"type": "string", "enum": EU_ALLERGENS}), basvara={"type": "boolean"})))))


def _family(settings):
    return [avoided(settings),
            "Köksutrustning: " + ", ".join(EQUIPMENT[key] for key in settings["equipment"]) + "."]


def _ask(ai, system, prompt, schema, field):
    try:
        answer = ai.ask(system, prompt, schema)[field]
        return [item for item in answer if isinstance(item, dict)]
    except (KeyError, TypeError, OgiltigtSvar):
        return []


def _choose(ai, settings, slots, candidates, offers, avoid, wish, disliked):
    lines = [f"{n}. {slug.replace('-', ' ')}" for n, (_site, slug) in enumerate(candidates, 1)]
    parts = [f"Välj {CHOICES} recept till var och en av: "
             + ", ".join(f"{s} ({MEALS[s.split('-')[1]].lower()})" for s in slots) + ".", *_family(settings),
             *planering.family_notes(settings, slots)]
    if wish:
        parts.append(f"Familjens önskemål för veckan: {wish}")
    if avoid:
        parts.append("Välj inte dessa rätter igen: " + "; ".join(avoid) + ".")
    if disliked:
        parts.append("Familjen tyckte inte om de här. Välj dem inte, och inte heller snarlika: "
                     + "; ".join(disliked[:planering.DISLIKED_IN_PROMPT]) + ".")
    parts += ["Butikens erbjudanden:\n" + "\n".join(offers), "Recept:\n" + "\n".join(lines)]
    chosen = {}
    for item in _ask(ai, CHOOSE, "\n\n".join(parts), _choose_schema(slots, len(candidates)), "val"):
        if item.get("plats") in slots and isinstance(item.get("nummer"), list):
            chosen[item["plats"]] = [candidates[n - 1] for n in item["nummer"]
                                     if isinstance(n, int) and 0 < n <= len(candidates)]
    return chosen


def _unsafe(recipe, settings, disliked, used):
    """Stoppar ett recept på originalets egen text, innan AI:n har tolkat något."""
    title = recipe["titel"]
    if title.lower() in used or any(planering.same_dish(title, bad) for bad in disliked):
        return True
    return bool(allergier.contains(" \n".join([title, *recipe["rader"]]), settings["allergens"], settings["other_allergies"]))


def _interpret(ai, settings, recipes):
    parts = []
    for slot, recipe in recipes.items():
        lines = "\n".join(f"{n}. {line}" for n, line in enumerate(recipe["rader"], 1))
        parts.append(f"Recept {slot}: {recipe['titel']}. Skrivet för {recipe['portioner']} portioner, "
                     f"räkna om till {planering.portions(settings, slot)}."
                     f" Tid: {recipe['minuter'] or 'okänd'}.\nIngredienser:\n{lines}\nSteg:\n" + "\n".join(recipe["steg"]))
    answers = {item.get("plats"): item for item in
               _ask(ai, INTERPRET, "\n\n".join(parts), _interpret_schema(list(recipes)), "recept")}
    return {slot: _dish(slot, recipe, answers[slot], settings) for slot, recipe in recipes.items() if slot in answers}


def _dish(slot, recipe, answer, settings):
    """Rätten i appens format, eller None om AI:n har tappat en rad ur originalet."""
    items, every_line = answer.get("ingredienser"), set(range(1, len(recipe["rader"]) + 1))
    if not isinstance(items, list) or {i.get("rad") for i in items if isinstance(i, dict)} != every_line:
        return None
    try:
        dish = planering.Ratt.model_validate({
            "plats": slot, "titel": recipe["titel"], "beskrivning": recipe["beskrivning"], "steg": recipe["steg"],
            "minuter": recipe["minuter"] or answer.get("minuter"), "utrustning": answer.get("utrustning"),
            "ingredienser": items}).model_dump()
    except ValidationError:
        return None
    return {**dish, "portioner": planering.portions(settings, slot), "matlador": planering.lunchboxes(settings, slot),
            "kalla": {**recipe["kalla"], "portioner": recipe["portioner"], "rader": recipe["rader"]}}


def one(ai, settings, slot, recipe):
    """Ett recept som familjen själv har valt, i appens format. Kastar ReceptFel om det inte passar."""
    if allergier.contains(" \n".join([recipe["titel"], *recipe["rader"]]), settings["allergens"], settings["other_allergies"]):
        raise recept.ReceptFel(_("Receptet innehåller något som familjen undviker."))
    for _attempt in range(ATTEMPTS):
        dish = _interpret(ai, settings, {slot: recipe}).get(slot)
        if dish:
            breaks = planering.rule_breaks(dish, settings)
            if breaks:
                raise recept.ReceptFel(_("Receptet passar inte: {problem}.", problem=breaks[0]))
            return dish
    raise recept.ReceptFel(_("AI:n kunde inte läsa receptet. Kontrollera ingredienserna i Mealie och försök igen."))


def _words(rows, wish):
    """Ord att leta efter i recepten: huvudorden i erbjudanden på råvaror, familjens önskemål och det som ska ätas upp."""
    raw = [r["name"] for r in rows if re.match(r"kött|fisk|frukt|vegetar", (r.get("category") or "").lower())]
    words = re.findall(r"[a-z]{4,}", recept.fold(" ".join([*raw, wish])))
    return {w for w in words if any(pattern.search(w) for pattern in recept.FOOD.values()) or w in recept.fold(wish)}


def suggest(ai, sites, source, settings, slots, rows, avoid, wish="", progress=lambda text: None, disliked=()):
    """Rätter per plats från sajterna. En plats saknas i svaret om inget recept klarade reglerna."""
    done = {}
    try:
        _fill(done, ai, sites, source, settings, slots, rows, avoid, wish, progress, disliked)
    except AiFel:
        if not done:  # Det som redan är klart ska inte gå förlorat.
            raise
    return done


def _fill(done, ai, sites, source, settings, slots, rows, avoid, wish, progress, disliked):
    """Lägger rätterna i done, efter plats."""
    offers = planering.offer_lines(rows, 60)
    seen, words = set(), _words(rows, " ".join([wish, *settings.get("at_upp", ())]))
    for _attempt in range(ATTEMPTS):
        missing = [slot for slot in slots if slot not in done]
        if not missing:
            break
        progress(_("Letar recept, {done} av {total} klara", done=len(done), total=len(slots)))
        candidates = source.candidates(sites, {slot.split("-")[1] for slot in missing}, words, seen)
        if not candidates:
            break
        used = {title.lower() for title in avoid} | {dish["titel"].lower() for dish in done.values()}
        chosen = _choose(ai, settings, missing, candidates, offers, [*avoid, *(d["titel"] for d in done.values())], wish,
                         disliked)
        recipes = {}
        for slot, options in chosen.items():
            for option in options:
                if option in seen:
                    continue
                seen.add(option)
                progress(_("Hämtar recept, {done} av {total} klara", done=len(done) + len(recipes), total=len(slots)))
                recipe = source.read(*option)
                if recipe and not _unsafe(recipe, settings, disliked, used):
                    recipes[slot] = recipe
                    used.add(recipe["titel"].lower())
                    break
        for start in range(0, len(recipes), planering.BATCH):
            progress(_("Läser recepten, {done} av {total} klara", done=len(done), total=len(slots)))
            batch = dict(list(recipes.items())[start:start + planering.BATCH])
            for slot, dish in _interpret(ai, settings, batch).items():
                if dish and not planering.rule_breaks(dish, settings):
                    done[slot] = dish
