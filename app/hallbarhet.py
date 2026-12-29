"""Ungefär hur länge mat håller i kylen, öppnad, i frysen och tinad. Datumet på förpackningen går alltid före.

Dagarna är försiktiga och följer i stort de vanliga råden för förvaring hemma, bland annat
https://www.foodsafety.gov/food-safety-charts/cold-food-storage-charts. De säger inget om maten är säker.
"""

import re
from datetime import timedelta

DEFAULT = (3, 2, 90, 1)  # Det som appen inte känner igen kan vara rå fisk eller rått kött.
# Den första träffen gäller, så det sammansatta står före det enkla: köttfärssås före köttfärs, kycklingkorv före kyckling.
RULES = [(re.compile(pattern), days) for pattern, days in (
    # Kylen, öppnad, frysen, tinad
    (r"ketchup|senap|sennep|sylt|marmelad|soja(?:sås|sovs|sauce)?\b|sambal|majonn|mayonn|remoulad|dressing|chutney|"
     r"currypasta|karrypasta|tahini|honung|honning|sirap|sirup|vinäger|eddike", (60, 30, 180, 30)),
    (r"pesto|inlag[dt]|matjes|kaviar|ansjovis|ansjos|surkål|kimchi|kapris|kapers|olive[rn]\b|"
     r"(?:salt|ättiks|smörgås)gurk", (30, 14, 90, 1)),
    (r"gryta|soppa|suppe|lasagne|gratäng|gratin|kokt|kogt|rester|sås\b|sovs|buljong|bouillon|\bfond", (3, 3, 75, 1)),
    # Malet kött, rå korv och inälvor.
    (r"färs(?!k)|hakkekød|hakket|fars\b|burgare|burgere?\b|råbiff|tartar|salsiccia|råkorv|färskkorv|medister|"
     r"lever(?!pas|pos)|njure|nyre|hjärta\b|hjerter?\b", (2, 1, 90, 1)),
    (r"korv|pølse|bacon|skink|salami|chorizo|kassler|hamburgerryg|blodpudding|pålägg|pålæg|leverpast|leverpost", (7, 4, 60, 1)),
    (r"kyckling|kylling|kalkon|kalkun|höns|\bhøn|\bank|\band\b|\bande(?:bryst|lår)|\bgås", (2, 2, 180, 1)),
    (r"lax|laks|fisk|torsk|\bsej(?!d)|kolja|kuller|\bgös|sandart|abborr|aborre|gädd|gedde|röding|regnbåg|öring|ørred|ørret|"
     r"forell|strömming|\bsill|\bsild|makrill|makrel|spätta|spætte|flundra|flynder|piggvar|marulk|\bsik|\bål(?:\b|fil)|hoki|"
     r"kummel|sardin|\btun\b|räk(?!ost)|\brej|rejer?\b|scampi|kräft|krebs|hummer|krabb|skaldjur|skaldyr|mussl|musling|ostron(?!sk)|"
     r"østers(?!h)|blæksprutte", (1, 1, 90, 1)),
    (r"kött|kød|biff|entrec|karré|kotlett|kotelet|fläsk|flæsk|stek|steg\b|lamm|\blam|högrev|\bgris|filé|filet|mørbrad|kalv|"
     r"grytbit|\bren(?!s)|renskav|\bälg|hjort|rådjur|vildsvin|revben|ribs", (3, 3, 180, 2)),
    (r"grädd|fløde(?!ost)|fraiche|kvarg|kvark|yoghurt|yogurt|\bfil\b|filmjölk|skyr|ymer|kesella", (10, 6, 60, 2)),
    (r"mjölk|mælk|dryck|drik|juice", (7, 5, 30, 2)),
    (r"mozzarella|\bfeta|brie|halloumi|färskost|friskost|flødeost|mjukost|räkost|ricotta|mascarpone|keso|hytteost|gorgonzola|"
     r"jäst\b|\bgær", (14, 5, 60, 3)),
    (r"\bost(?!ron|kak)|(?<!fruk)ost\b|parmesan|parmigiano|pecorino|gruy|cheddar|havarti|danbo|gouda", (30, 14, 120, 7)),
    (r"smör\b|smør\b|margarin", (60, 30, 180, 14)),
    (r"\bägg(?!pl)|\bæg(?!gepl)", (28, 3, 120, 1)),
    (r"bröd|brød|bulla|bolle|tortilla|baguette|limpa", (5, 4, 75, 2)),
    (r"sallad|salat|spenat|spinat|ruccola|rucola|basilik|persilj|persille|dill|\bdild|koriander|gräslök|purløg|mynt|timjan|"
     r"timian|rosmarin|salvi|oregano|dragon|körvel", (5, 3, 240, 1)),
    (r"morot|moröt|gulerod|gulerød|potatis|kartof|lök|løg|vitkål|rödkål|hvidkål|rødkål|palsternack|pastinak|rödbet|rødbede",
     (21, 5, 240, 2)),
    (r"bär\b|bær|hallon|jordgubb|lingon", (4, 3, 270, 1)),
    (r"kål|broccoli|paprika|peberfrugt|spidspeber|chili|jalape|gurk|tomat|zucchini|squash|aubergine|äggplant|fänkål|fennikel|"
     r"selleri|sparris|asparges|haricot|böna|bönor|bønne|ärta|ärtor|\bärt|ært|majs|pumpa|butternut|græskar|hokkaido|purjo|porre|"
     r"rädis|radis|svamp|champi|kantarell|portobello|skivling|avo[ck]ado|ingefära|ingefær|citron|lime|apelsin|appelsin|äpple|"
     r"æble|päron|pære|banan|persik|fersken|nektarin|plommon|blomme|druv|druer|melon|mango|ananas|kiwi|grönsak|grøntsag|"
     r"frukt|frugt|tofu|tempeh|hummus", (7, 3, 240, 1)),
)]
COLUMNS = {"kyl": 0, "oppnad": 1, "frys": 2, "tinad": 3}


def last_day(name, state, day):
    """Ungefärligt sista datum som text, räknat från dagen då varan lades in, öppnades, frystes eller tinades."""
    days = next((days for pattern, days in RULES if pattern.search(name.lower())), DEFAULT)
    return (day + timedelta(days=days[COLUMNS[state]])).isoformat()
