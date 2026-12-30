"""Från recept till inköpslista: summera ingredienser och välj varor i butiken."""

import hashlib
import json
import math
import re
from urllib.parse import urlsplit

from . import allergier, butiker, sprak
from .installningar import ALLERGENS
from .skafferi import ENOUGH, compare, identify
from .sprak import _

NEUTRAL = {"klass", "sverige", "svensk", "svenskt", "svenska", "eko", "ekologisk", "ekologiska", "import", "ca", "st",
           "pack", "p", "i", "och", "med", "av", "g", "kg", "ml", "l", "cl", "krav",
           "og", "dansk", "danske", "danmark", "øko", "økologisk", "økologiske", "stk", "pk", "kl", "ps"}
IRREGULAR = {"morötter": "morot", "rödbetor": "rödbeta", "nötter": "nöt", "gulerødder": "gulerod", "kartofler": "kartoffel",
             "nødder": "nød", "hk": "hakket"}
SHOP_SITES = {"www.willys.se", "www.coop.se", "www.hemkop.se", "handlaprivatkund.ica.se", "www.citygross.se"}
STOCK_WEEKS = 3
NOTICEABLE = 0.05  # Så stor del måste priset ha ändrats för att listan ska säga till.
# Ingredienser som butiken skriver på ett annat sätt.
SHOP_NAMES = {"mjölk": "mellanmjölk", "laktosfri mjölk": "laktosfri mjölkdryck", "smör": "smör normalsaltat",
              "köttfärs": "nötfärs", "bananer": "banan",
              "mælk": "letmælk", "hakket kød": "hakket oksekød", "olie": "rapsolie"}
# Varianter som bara ska väljas när receptet ber om dem.
VARIANTS = ("glutenfri", "laktosfri", "kokos", "jordnöt", "mandel", "havre", "soja", "växtbaser", "vegansk", "fryst",
            "pasta", "raps", "risotto", "sötpotatis", "granola", "chili",
            "laktosefri", "jordnød", "plantebaser", "frost", "frosne", "frossen", "sød kartof", "søde kartof")
TO_BASE = {"g": ("g", 1), "kg": ("g", 1000), "hg": ("g", 100), "ml": ("ml", 1), "cl": ("ml", 10), "dl": ("ml", 100),
           "l": ("ml", 1000), "st": ("st", 1)}


def _tokens(text):
    return [allergier._stem(IRREGULAR.get(w, w)) for w in re.findall(r"[^\W\d_]+", text.lower()) if w not in NEUTRAL]


def match_score(term, name):
    """Hur väl varan motsvarar ingrediensen, eller None om den är något annat.

    I svenska sammansättningar står huvudordet sist: vispgrädde är grädde, men korvbröd är inte korv.
    """
    wanted, words = _tokens(term), _tokens(name)
    if not wanted or not words:
        return None
    score, used = 0.0, set()
    for want in wanted:
        exact = next((i for i, w in enumerate(words) if w == want), None)
        ending = next((i for i, w in enumerate(words) if len(want) >= 3 and (w.endswith(want) or w == want + "filé")), None)
        index = exact if exact is not None else ending
        if index is None:
            return None
        score += 3 if exact is not None else 2
        used.add(index)
    score -= sum(1 for v in VARIANTS if v in name.lower() and v not in term.lower())
    return score / len(wanted) - 0.5 * (len(set(words)) - len(used))


def shop_link(row):
    """Varans sida hos butiken. Adressen kommer utifrån, så bara butikernas egna webbplatser släpps igenom."""
    link = (row.get("urls") or {}).get("source") or ""
    parts = urlsplit(link)
    return link if parts.scheme == "https" and parts.netloc in SHOP_SITES else None


def unit_price(prices, count):
    """Lägsta styckpris när man köper så många. Medlemspriser räknas med."""
    options = [prices.get("regular"), prices.get("member")]
    for name in ("multiprice", "member_multiprice"):
        multi = prices.get(name) or {}
        if multi.get("price") and count >= (multi.get("quantity") or math.inf):
            options.append(multi["price"])
    options = [price for price in options if price]
    return min(options) if options else None


def stock_up(row, need, unit, count, weekly):
    """Hur många som räcker i några veckor när en hållbar vara är på kampanj, om det är fler än veckan kräver."""
    base = TO_BASE.get((row.get("unit") or "").lower())
    if not row.get("campaign") or not row.get("amount") or not base or base[0] != unit:
        return None
    more = math.ceil((need + weekly * (STOCK_WEEKS - 1)) / (row["amount"] * base[1]) - 0.02)
    limit = re.search(r"max (\d+)", str(row["campaign"]).lower())
    more = min(more, int(limit[1])) if limit else more
    return {"count": more, "price": round(unit_price(row["prices"], more) * more, 2)} if more > count else None


def purchase(row, need, unit, weekly=None):
    """Hur många förpackningar som behövs och vad de kostar. weekly är hela veckans behov om en del finns hemma."""
    amount, base, count, sure = row.get("amount"), TO_BASE.get((row.get("unit") or "").lower()), 1, False
    if amount and base and base[0] == unit:
        count, sure = max(1, math.ceil(need / (amount * base[1]) - 0.02)), True
    price = unit_price(row.get("prices") or {}, count)
    if price is None:
        return None
    return {"id": row["product_id"], "name": row["name"], "brand": row.get("brand") or "",
            "package": row.get("package") or "", "gtin": row.get("gtin"), "category": row.get("category") or "",
            "link": shop_link(row), "count": count, "sure": sure, "price": round(price * count, 2),
            "size": amount * base[1] if sure else None, "stock": stock_up(row, need, unit, count, weekly or need)}


def shop_name(term):
    return SHOP_NAMES.get(term.lower().strip(), term)


def options(term, need, unit, rows, allergens=(), other=(), weekly=None):
    """Tänkbara varor med den bästa först. Varor vars namn krockar med en allergi tas bort."""
    term = shop_name(term)
    ranked = []
    for row in rows:
        score = match_score(term, row["name"])
        if score is None or row.get("available") is False or not butiker.is_food(row):
            continue
        if allergier.judge(row["name"], allergens, other)[0] == "stopp":
            continue
        category = (row.get("category") or "").lower()
        if ("krydd" in category and "färsk" not in category) or "konserv" in category:
            score -= 1  # "Paprika" är hellre grönsaken än kryddan eller burken.
        product = purchase(row, need, unit, weekly)
        if product:
            ranked.append((score, product))
    if not ranked:
        return []
    best = max(score for score, _product in ranked)
    ranked.sort(key=lambda r: (r[0] < best - 0.5, not r[1]["sure"], r[1]["price"] if r[0] >= best - 0.5 else -r[0]))
    return [product for _score, product in ranked]


def _key(name, unit):
    return " ".join(_tokens(name)) or name.lower(), unit


def combine(dishes):
    """Samma vara i flera rätter blir en rad, även om bara en av rätterna räknar den som basvara."""
    items = {}
    for dish in dishes:
        for part in dish["ingredienser"]:
            item = items.setdefault(_key(part["vara"], part["enhet"]), {
                "name": part["vara"], "need": 0, "unit": part["enhet"], "pantry": False, "dishes": [], "allergens": []})
            item["need"] += part["mangd"]
            item["pantry"] = item["pantry"] or part["basvara"]
            item["allergens"] += [key for key in part["allergener"] if key not in item["allergens"]]
            if dish["titel"] not in item["dishes"]:
                item["dishes"].append(dish["titel"])
    return list(items.values())


def need_text(item):
    if "need" not in item:
        return ""
    need, unit = item["need"], item["unit"]
    if unit in ("g", "ml") and need >= 1000:
        need, unit = need / 1000, {"g": "kg", "ml": "l"}[unit]
    return f"{sprak.number(f'{need:.4g}')} {_(unit)}"


def find_products(item, settings, search, choices):
    """Letar upp varan i butiken. search(term) ger butikens varor, eller None när sökningen inte går att göra."""
    rows = search(shop_name(item["name"]))
    item["products"], item["searched"] = [], rows is not None
    products = options(item["name"], item.get("missing") or item["need"], item["unit"], rows or [], settings["allergens"],
                       settings["other_allergies"], item["need"])
    preferred = choices.get(item["name"].lower())
    products.sort(key=lambda product: product["id"] != preferred)
    item["products"] = [p if item.get("staple") and not item.get("fresh") else {**p, "stock": None} for p in products[:6]]


def build_list(items, settings, search, choices, progress=lambda text: None):
    """Inköpslistan med butikens varor. Det som kanske eller säkert finns hemma slås inte upp."""
    for number, item in enumerate(items, 1):
        item["products"], item["searched"] = [], False
        if item["pantry"]:
            continue
        progress(_("Letar upp varor, {number} av {total}", number=number, total=len(items)))
        find_products(item, settings, search, choices)
    # Samma ordning som butikens avdelningar. Varor utan träff sist.
    items.sort(key=lambda i: (i["pantry"], not i["products"],
                              i["products"][0]["category"] if i["products"] else "", i["name"].lower()))
    return items


def _bought(item):
    """Hur mycket av varan som redan är köpt den här veckan."""
    have, product = item.get("have") or 0, next(iter(item.get("products") or []), {})
    if not item["done"]:
        return have
    return have + product["size"] * product["count"] if product.get("size") else max(item["need"], have)


def keep_bought(items, old, find, cooked=()):
    """Det som redan är köpt följer med när samma vecka godkänns igen.

    Behövs det mer än så hamnar resten på listan, och find letar upp varan på nytt. Basvaror sköts av skafferiet.
    Det som redan lagade rätter har använt räcker inte till fler. used är hur mycket av det som raden har räknat bort.
    Returnerar det färska som också ligger i skafferiet men redan är köpt till veckan, som (vara, mängd).
    """
    covered = []
    eaten = {_key(i["name"], i["unit"]): i["need"] for i in combine(cooked)}
    before = {_key(i["name"], i["unit"]): i for i in old if not i["manual"] and not i.get("staple")}
    for item in items:
        last = before.get(_key(item["name"], item["unit"]))
        counted = item.get("staple") and not item.get("fresh")  # Resten av det färska ligger inte i skafferiet.
        used = eaten.get(_key(item["name"], item["unit"]), 0)
        bought = _bought(last) - used + last.get("used", 0) if last and not item["pantry"] and not counted else 0
        item["used"] = used
        if bought > 0 and bought >= item["need"] * ENOUGH:
            item |= {"done": True, "done_by": last["done_by"], "staple": False, "purchase": last.get("purchase")}
            if last["done"]:  # Visa det som faktiskt köptes.
                item |= {key: last.get(key) for key in ("products", "searched", "have", "missing")}
                item["used"] = last.get("used", 0)
        elif bought > 0:
            compare(item, bought)
            find(item)
        if bought > 0 and item.get("fresh"):
            covered.append((item["name"], min(bought, item["need"])))
    return covered


def version(items):
    """Ändras när listan ser annorlunda ut, men inte när en vara bockas av."""
    hidden = ("done", "done_by", "purchase", "stocked")
    shown = [{key: value for key, value in item.items() if key not in hidden} for item in items]
    return hashlib.sha256(json.dumps(shown, sort_keys=True).encode()).hexdigest()[:12]


def price_lines(search, settings, limit):
    """Ordinarie jämförpriser för de sparade varorna, till AI:n."""
    lines = []
    for term in sorted(search.saved):
        rows = search.rows(term)
        best = options(term, 1, "g", rows, settings["allergens"], settings["other_allergies"])
        row = next((r for r in rows if best and r["product_id"] == best[0]["id"]), {})
        compared = (row.get("prices") or {}).get("comparison") or {}
        if compared.get("price") and compared.get("unit"):
            lines.append(f"- {term}: {compared['price']:g} kr/{compared['unit']}")
    return lines[:limit]


def total(items):
    return sum(item["products"][0]["price"] for item in items if item.get("products"))


def dish_costs(dishes, items):
    """Ungefär vad varje rätt kostar per plats: rättens del av förpackningarna som köps till veckan."""
    prices = {}
    for item in items:
        product = next(iter(item.get("products") or []), {})
        if product.get("size") and "unit" in item:
            prices[_key(item["name"], item["unit"])] = product["price"] / (product["size"] * product["count"])
    costs = {dish["plats"]: sum(prices.get(_key(p["vara"], p["enhet"]), 0) * p["mangd"] for p in dish["ingredienser"])
             for dish in dishes}
    return {slot: cost for slot, cost in costs.items() if cost}


def dish_lacking(dish, items):
    """Det som saknas till en rätt i veckan, enligt bockarna på inköpslistan. kolla är basvaror som ingen har svarat om."""
    rows, lacking = {_key(i["name"], i["unit"]): i for i in items if "unit" in i}, {"saknas": [], "kolla": []}
    for part in dish["ingredienser"]:
        item = rows.get(_key(part["vara"], part["enhet"]))
        if item and not item["done"] and not item.get("home"):
            lacking["kolla" if item.get("pantry") else "saknas"].append(part["vara"])
    return lacking


def note_last_price(items, last):
    """Märker varor vars pris har ändrats märkbart. last är det senaste köpet per vara och enhet."""
    for item in items:
        product = next(iter(item.get("products") or []), {})
        before = last.get((identify(item["name"])[0], item.get("unit")))
        if item["done"] or not before or not product.get("size") or not product.get("price"):
            continue
        price = before["pris"] / before["mangd"] * product["size"] * product["count"]
        if abs(product["price"] - price) >= price * NOTICEABLE:
            item["sist"] = {"pris": price, "datum": before["datum"], "nyckel": before["nyckel"],
                            "dyrare": product["price"] > price}


def warnings_text(hits):
    return ", ".join(_(ALLERGENS.get(hit, hit)).lower() for hit in hits)


def item_text(item):
    """Varan på en rad, för andra appar. Till exempel "mjölk: 2 × Mellanmjölk, Arla, 1,5 l"."""
    product = next(iter(item.get("products") or []), None)
    if product:
        details = ", ".join(filter(None, (product["name"], product.get("brand"), product.get("package"))))
        text = f"{item['name']}: {product['count']} × {details}"
    else:
        text = ", ".join(filter(None, (item["name"], need_text(item))))
    if item.get("warning"):
        text += f" ({_('Kan innehålla {allergens}', allergens=warnings_text(item['warning']))})"
    return text
