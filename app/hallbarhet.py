"""Ungefär hur länge mat håller i kylen, öppnad, i frysen och tinad. Datumet på förpackningen går alltid före.

Dagarna är försiktiga och följer i stort de vanliga råden för förvaring hemma, bland annat
https://www.foodsafety.gov/food-safety-charts/cold-food-storage-charts. De säger inget om maten är säker.
"""

import re
from datetime import timedelta

DEFAULT = (7, 3, 90, 1)
# Den första träffen gäller, så det sammansatta står före det enkla: köttfärssås före köttfärs, kycklingkorv före kyckling.
RULES = [(re.compile(pattern), days) for pattern, days in (
    # Kylen, öppnad, frysen, tinad
    (r"ketchup|senap|sennep|sylt|marmelad|soja|sambal|majonn|mayonn|dressing|pesto", (60, 30, 180, 30)),
    (r"gryta|soppa|suppe|lasagne|gratäng|gratin|kokt|kogt|rester|sås\b|sovs", (3, 3, 75, 1)),
    (r"korv|pølse|bacon|skink|salami|pålägg|pålæg|leverpast|leverpost", (7, 4, 60, 1)),
    (r"färs(?!k)|hakkekød|hakket|\bfars\b", (2, 1, 90, 1)),
    (r"kyckling|kylling|kalkon|kalkun", (2, 2, 180, 1)),
    (r"lax|laks|fisk|torsk|\bsej|räk|reje|skaldjur|mussl|musling|makrill|makrel", (1, 1, 90, 1)),
    (r"kött|kød|biff|entrec|karré|kotlett|kotelet|fläsk|flæsk|stek|steg\b|lamm|\blam|högrev|\bgris", (3, 3, 180, 2)),
    (r"grädd|fløde(?!ost)|fraiche|kvarg|kvark|yoghurt|yogurt|\bfil\b|filmjölk|skyr|kesella", (10, 6, 60, 2)),
    (r"mjölk|mælk", (7, 5, 30, 2)),
    (r"mozzarella|\bfeta|brie|halloumi|färskost|flødeost|ricotta|mascarpone|keso|hytteost", (14, 5, 60, 3)),
    (r"\bost|ost\b|parmesan|cheddar", (30, 14, 120, 7)),
    (r"smör\b|smør\b|margarin", (60, 30, 180, 14)),
    (r"\bägg(?!pl)|\bæg(?!gepl)", (28, 3, 120, 1)),
    (r"bröd|brød|bulla|bolle|tortilla|baguette|limpa", (5, 4, 75, 2)),
    (r"sallad|salat|spenat|spinat|ruccola|rucola|basilik|persilj|persille|dill|koriander|gräslök|purløg", (5, 3, 240, 1)),
    (r"morot|moröt|gulerod|gulerød|potatis|kartof|lök|løg|vitkål|rödkål|hvidkål|palsternack|pastinak|rödbet|rødbede",
     (21, 5, 240, 2)),
    (r"bär\b|bær|hallon|jordgubb", (4, 3, 270, 1)),
)]
COLUMNS = {"kyl": 0, "oppnad": 1, "frys": 2, "tinad": 3}


def last_day(name, state, day):
    """Ungefärligt sista datum som text, räknat från dagen då varan lades in, öppnades, frystes eller tinades."""
    days = next((days for pattern, days in RULES if pattern.search(name.lower())), DEFAULT)
    return (day + timedelta(days=days[COLUMNS[state]])).isoformat()
