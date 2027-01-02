"""Allergispärrar som inte är beroende av AI:n.

En ingrediens bedöms som
- stopp: innehåller, eller innehåller ofta, något familjen är allergisk mot
- okänd: sammansatt eller inte igenkänd, så en människa måste godkänna den
- känd: en råvara som står i KNOWN eller RAW
Listorna är medvetet försiktiga: hellre en fråga för mycket än en för lite.
Att ett ord finns i WORDS räcker inte för att varan ska vara känd. Fiskpinnar är fisk, men också vete.
"""

import re
from functools import lru_cache

from . import allergiord

WORDS = {
    "gluten": r"vete\w*|dinkel\w*|råg\w*|korn(mjöl|gryn|flingor)?|havre\w*|\w*pasta|spag(h)?etti\w*|makaron\w*|penne|"
              r"fusilli|rigatoni|tagliatelle|lasagne\w*|risoni|farfalle|tortell[io]ni|ravioli|linguin\w*|fettuccin\w*|cannelloni|"
              r"pappardelle|bucatini|orzo|gnocchi|couscous|cous|bulgur|"
              r"\w*bröd\w*|baguett\w*|ciabatta|\w*limpa|panko|krutong\w*|tortilla\w*|pita\w*|naan\w*|\w*deg|seitan|"
              r"mannagryn|matvete|(?!glas|ris)\w*nudl\w*|sojasås|soja|öl|\w*kex|digestive\w*|müsli|granola|"
              r"mjöl|(?!bovete)\w*(vete|graham|siktat|sikt)\w*mjöl|filo\w*|wraps?|panerad\w*|ströbröd|redning\w*|"
              r"fiskpinn\w*|\w*panett\w*|surimi|crab\w*|teriyaki\w*",
    "kraftdjur": r"räk(?!n)\w*|\w*räk(a|or|orna)|\w*kräft(?!ig)\w*|hummer\w*|krabb\w*|scampi|langust\w*|surimi|crab\w*|"
                 r"skaldjur\w*|skagen\w*",
    "agg": r"ägg(?!plant)\w*|\w*ägg|majonn?äs\w*|aioli|maräng\w*|béarnaise\w*|bearnaise\w*|hollandaise\w*|"
           r"remoulad\w*|carbonara|pannkak\w*|våffl\w*|omelett\w*|tortell[io]ni|ravioli|surimi|crab\w*|skagen\w*|"
           r"färsk\w*\s*\w*(pasta|spaghetti|tagliatelle|lasagne\w*|linguine|fettuccine|pappardelle)",
    "fisk": r"\w*fisk\w*|\w*(lax|sill|torsk|makrill|röding)|lax\w*|torsk\w*|sej\w*|kolja\w*|sill\w*|strömming\w*|"
            r"makrill\w*|ansjovis\w*|sardin\w*|sardell\w*|röding\w*|rödspätta\w*|spätta\w*|hoki\w*|gös\w*|abborr\w*|"
            r"gädd(a|filé)\w*|regnbåg\w*|forell\w*|öring\w*|\w*flundra\w*|kummel|pangasius\w*|tilapia\w*|"
            r"\w*kaviar|löjrom|sikrom|stenbitsrom|surimi|crab\w*|worcester\w*|alaska|skagen\w*",
    "jordnotter": r"jordnöt\w*|satay\w*|sataysås",
    "soja": r"soja\w*|tofu|edamame\w*|miso|tempeh|teriyaki\w*|sojasås",
    "mjolk": r"(?!kokos|havre|soja|mandel|ris|ärt|cashew)\w*mjölk\w*|"
             r"(?!havre|soja|kokos)\w*grädde(n)?|gräddfil|grädd(sås|ost)|"
             r"smör(?!g|j)\w*|(?!jordnöts|kakao|äppel|mandel)\w*smör|\w*(?<![rk])ost(en|ar)?|ost(?!ron)\w*|"
             r"(?:räk|mjuk|skink|får|färsk)ost\w*|"
             r"(?!havre|soja|kokos)\w*yogh?urt\w*|fil|filmjölk|kvarg|keso|cottage|\w*parmesan\w*|parmigiano|grana|"
             r"mozz?arella\w*|feta\w*|halloumi\w*|ricotta|mascarpone|cheddar\w*|brie|pecorino|gruyere|gruyère|"
             r"gorgonzola|philadelphia|fraiche|fraîche|cr[eè]me|kesella|vassle\w*|bearnaise\w*|béarnaise\w*|ghee|"
             r"hollandaise\w*|bechamel\w*|béchamel\w*|mjölkchoklad|glass|smetana|skyr|kefir|paneer|burrata|manchego|gouda|"
             r"camembert|ch[eè]vre|västerbotten\w*|carbonara|tortell[io]ni|ravioli|nutella|hasselnötskräm|laxpudding\w*",
    "notter": r"nötter\w*|\w*nötter|hassel\w*|valnöt\w*|cashew\w*|mandel\w*|mandla\w*|pistag\w*|pekan\w*|macadamia\w*|"
              r"paranöt\w*|nutella|nougat\w*|marsipan\w*|pesto",
    "selleri": r"\w*selleri\w*|buljong\w*|fond\w*|\w*buljong",
    "senap": r"\w*senap\w*|dijon\w*|majonn?äs\w*|remoulad\w*",
    "sesam": r"sesam\w*|tahini|hummus|hoummus",
    "sulfit": r"\w*vin|\w*vinet|russin\w*|balsam\w*|balsamico|\w*vinäger|torkad(e)?|sherry|portvin|cider\w*|dijon\w*",
    "lupin": r"lupin\w*",
    "blotdjur": r"\w*mussl\w*|ostron\w*|bläckfisk\w*|calamar\w*|snäck\w*|snigl\w*|skaldjur\w*|ostronsås",
}
WORDS = {key: f"{words}|{allergiord.WORDS[key]}" for key, words in WORDS.items()}
WORDS["laktos"] = WORDS["mjolk"]
PATTERNS = {key: re.compile(rf"\b(?:{words})\b") for key, words in WORDS.items()}
# Så heter varor där det familjen undviker är borttaget.
FREE_FROM = {"gluten": re.compile("gluten[- ]?(?:fri|free)"), "laktos": re.compile("la[ck]tose?[- ]?(?:fri|free)")}
# Sädesslag som inte kan mena den glutenfria varan, till skillnad från "pastan" och "brödet".
GRAINS = re.compile(r"\b(?:(?!bovete)\w*vete\w*|dinkel\w*|råg\w*|korn(mjöl|gryn|flingor)|graham\w*|mannagryn|couscous|"
                    rf"bulgur|seitan|{allergiord.GRAINS})\b")

# Sammansatta varor vars innehåll skiljer sig mellan märken.
UNSURE = re.compile(
    r"\b(?:\w*korv\w*|\w*bull(e|ar)\w*|(?!rygg|löv)\w*biff(ar)?|\w*burgare|\w*sås(en)?|\w*pesto|\w*buljong\w*|\w*fond|\w*krydda|"
    r"\w*kryddmix|\w*mix|\w*marinad\w*|\w*dressing\w*|\w*panera\w*|\w*nugget\w*|\w*schnitzel|\w*bröd\w*|tortilla\w*|"
    r"\w*deg|\w*chips|\w*choklad\w*|\w*kex|\w*glass|vego\w*|vegetarisk\w*|vegansk\w*|växtbaser\w*|quorn\w*|"
    r"margarin|\w*skinka|\w*pastej|\w*soppa|\w*röra|\w*gratäng|\w*färdig\w*|curry(pasta|sås)|\w*ketchup|nudl\w*|"
    r"\w*nudlar|gnocchi|chorizo|salami|\w*müsli|granola|kebab\w*|glutenfri\w*)\b|"
    rf"\b(?:{allergiord.UNSURE})\b")
# Råvaror som kan vara konserverade med något familjen undviker. De stoppas inte, men måste godkännas.
SOMETIMES = {"sulfit": re.compile(rf"\b(?:{WORDS['kraftdjur']}|kokosfl(?:ingor|ager))\b")}

KNOWN = set("""
lök purjolök salladslök schalottenlök vitlök gräslök ramslök potatis sötpotatis morot palsternacka kålrot rödbeta
rädisa majs majskolv ärta ärtor sockerärta haricots verts böna bönor kidneybönor linser linsen belugalinser kikärta
kikärtor tomat tomater körsbärstomater gurka paprika spetspaprika chili jalapeño zucchini squash aubergine pumpa
butternut broccoli blomkål vitkål rödkål spetskål brysselkål grönkål savojkål kål pak choi spenat babyspenat ruccola
sallad isbergssallad romansallad machesallad mangold sparris fänkål svamp champinjon champinjoner kantarell kantareller
avokado oliver kapris äpple päron banan apelsin citron lime mango ananas vindruvor melon kiwi persika nektarin plommon
jordgubb hallon blåbär lingon tranbär granatäpple dadlar ingefära galangal citrongräs koriander persilja basilika dill
mynta timjan rosmarin oregano salvia lagerblad körvel dragon salt peppar svartpeppar vitpeppar kanel kardemumma
spiskummin gurkmeja paprikapulver chilipulver cayennepeppar chiliflakes muskot muskotnöt nejlika kryddnejlika kummin
vitlökspulver lökpulver socker farinsocker strösocker honung sirap olja rapsolja olivolja solrosolja kokosolja vatten
ättika ris jasminris basmatiris arborioris risottoris quinoa bovete hirs polenta majsmjöl rismjöl potatismjöl majsstärkelse
maizena bakpulver bikarbonat jäst vaniljsocker kokosmjölk kokosflingor tomatpuré passata kyckling kycklingfilé
kycklingbröst kycklinglårfilé kycklinglår kycklingklubba kalkon kalkonfilé kalkonfärs nötkött nötfärs köttfärs blandfärs
fläskfärs lammfärs kycklingfärs högrev entrecôte ryggbiff oxfilé fläskfilé fläskkotlett kotlett karré fläskkarré
fläsklägg lamm lammstek lammkotlett viltfärs älgfärs älgkött renskav grytbitar lövbiff stekfläsk sidfläsk solrosfrön
pumpafrön linfrön chiafrön vallmofrön glasnudlar risnudlar kokosgrädde
""".split()) | set(allergiord.KNOWN.split())
# Råvaror som är ett allergen men inte innehåller några andra. Varje ord måste täckas av WORDS, annars släpps det igenom.
RAW = set("""
mjöl vetemjöl grahamsmjöl dinkelmjöl rågmjöl kornmjöl havremjöl havre havregryn korngryn mannagryn matvete bulgur couscous
cous pasta fullkornspasta spaghetti spagetti makaroner penne fusilli rigatoni farfalle risoni linguine
havredryck havremjölk havregrädde sojadryck sojamjölk sojagrädde mandeldryck mandelmjölk
räka räkor jätteräkor tigerräkor scampi kräftor havskräftor kräftstjärtar hummer krabba
musslor blåmusslor pilgrimsmusslor hjärtmusslor ostron bläckfisk
ägg äggula äggulor äggvita äggvitor
fisk fiskfilé fiskfiléer lax laxfilé laxfiléer laxsida torsk torskfilé torskfiléer torskrygg sej sejfilé kolja koljafilé
hoki hokifilé gös gösfilé abborre abborrfilé gädda gäddfilé rödspätta rödspättafilé röding rödingfilé makrill makrillfilé
strömming strömmingsfilé strömmingsfiléer sill sillfilé sillfiléer regnbåge regnbågsfilé tonfisk sardiner
jordnöt jordnötter tofu soja sojabönor edamame edamamebönor
mjölk lättmjölk mellanmjölk standardmjölk kärnmjölk filmjölk mjölkdryck fil gräddfil grädde vispgrädde matlagningsgrädde
crème creme fraiche fraîche yoghurt yogurt matyoghurt matlagningsyoghurt kvarg keso kesella smör ghee
ost hårdost prästost herrgårdsost hushållsost västerbottensost cheddar cheddarost feta fetaost salladsost ädelost getost
grillost halloumi mozzarella parmesan parmesanost parmigiano grana pecorino gruyère gruyere gorgonzola ricotta mascarpone brie
nötter hasselnöt hasselnötter valnöt valnötter cashew cashewnötter mandel mandlar mandelspån mandelmjöl pinjenötter pistage
pistagenötter pekannötter paranötter macadamianötter
selleri rotselleri blekselleri stjälkselleri senapsfrön senapskorn sesamfrön sesamfrö sesamolja tahini
vin vitvin rödvin russin vinäger vitvinsvinäger rödvinsvinäger äppelcidervinäger risvinäger balsamvinäger balsamico
""".split()) | set(allergiord.RAW.split())
NEUTRAL = set("""
och med i på av till utan eller färsk färska fryst frysta frysen röd röda rött gul gula grön gröna grönt vit vita svart
svarta brun bruna mogen mogna liten små stor stora fast fasta mjölig mjöliga hel hela skivad skivade tärnad tärnade
strimlad strimlade hackad hackade finhackad finhackade riven rivna krossad krossade mald malen malda malet torkad torkade
konserverad konserverade kokt kokta förkokt förkokta skalad skalade delad delade benfri benfria ekologisk ekologiska eko
svensk svenska neutral vitt filé filéer burk paket bitar klyftor blad skal saft juice stjälk stjälkar kvist kvistar frön
ben ribbad extra virgin långkornigt rundkornigt lätt mager magert naturell
""".split()) | set(allergiord.NEUTRAL.split())


def _stem(word):
    for ending in ("orna", "arna", "erna", "or", "ar", "er", "en", "na", "a", "e"):
        if len(word) - len(ending) >= 3 and word.endswith(ending):
            return word[: -len(ending)]
    return word


# Böjningar godtas bara för KNOWN. RAW gäller ordagrant, så att ingen böjd form slinker förbi WORDS.
KNOWN_STEMS = {_stem(word) for word in KNOWN} | {"morött", "rödbet", "gulerød"}


WITHOUT = r"\b\w+fri(?:a|tt|t|e)?\b|\b\w+[- ]free\b"  # Mjölkfri, laktosefrit och "gluten-free".

# Orden som familjen skriver själv. Samma vara heter mandel och mandlar, morot och morötter, kartoffel och kartofler.
SOUNDS = [(re.compile(ending), other) for ending, other in (
    (r"([bdfgkmnpt])el$", r"\1l"), (r"([bdfgkmnpt])\1el$", r"\1l"),
    (r"([bdfgkmnpt])l$", r"\1el"), (r"([bdfgkmnpt])l$", r"\1\1el"),
    (r"ro([dt])$", r"rö\1"), (r"ro([dt])$", r"rø\1"), (r"r[öø]([dt])\1$", r"ro\1"), (r"(n[öø])([dt])\2$", r"\1\2"))]
# Ord för en grupp av varor, och varor som ofta heter något annat i recepten.
GROUPS = {
    r"svamp\w*": "champi|kantarell|karljohan|portobello|shiitake|skivling|østershat|kejserhat|stensopp|murkl|tryffel|trøffel",
    r"citrus\w*": "citron|lime|apelsin|appelsin|mandarin|clementin|klementin|satsuma|grapefru|pomelo|yuzu",
    r"baljväxt\w*|bælgfrugt\w*": "bön|bønn|ärt|ært|lins|soja|jordnöt|jordnød|lupin|edamame|tofu|hummus|falafel",
    r"stenfrukt\w*|stenfrugt\w*": "persik|fersken|nektarin|aprikos|abrikos|plommon|blomme|körsbär|kirsebær|mango",
    r"kokosnö\w*|kokosnø\w*": "kokos",
    r"räk(?:a|or)|reje?r?": "räk|rej|scampi",
    # Nötterna står ofta utan ordet nöt i recepten.
    r"cashew\w*": "cashew", r"pista\w*": "pista[gscj]", r"pekan\w*": "pekan", r"macadamia\w*": "macadamia", r"pinje\w*": "pinje",
    r"gris(?:kött|ekød)?|fläsk(?:kött)?|svin(?:kött|ekød)?|flæsk": "gris|svin|fläsk|flæsk|bacon|skink|kassler|blandfärs|medister|"
    "spareribs|revben|hamburgerryg|(?<!lamm)(?<!lamme)(?<!kalv)(?<!kalve)(?:karré|kotlett|kotelet)",
    r"tomat\w*": "tomat|passata|ketchup",
    r"majs\w*": "majs|maizena|polenta|popcorn|nacho",
    r"a?gurka?": "gurk|agurk",
    r"hummer|humrar": "humm|humr",
    r"gås|gäss|gæs": "gås|gäss|gæs",
    r"and|änder|ænder": "änder|ænder",
    r"öl|øl": "(?:lätt|folk|mellan|stark|vete|ljus|jul|påsk|hvidt|malt|skibs)(?:öl|øl)|pilsner",
}
LETTER = r"[^\W\d_]"
START = f"(?<!{LETTER})"
PART = rf"(?:{START}|(?<={LETTER}{{3}})|(?<=\b(?:en|is|ko|ox|rå|te|öl|ål)))"  # Början av ett ord, eller av en del i jasminris.


def _place(stem):
    """Var stammen får stå. De korta finns inuti andra ord: ris i krispig, öl i vetemjöl och ål i kål."""
    return stem if len(stem) > 4 else (PART if len(stem) > 2 else START) + stem


@lru_cache(maxsize=200)
def _own(words):
    """Mönstret för det familjen har skrivit själv, till exempel "kiwi" eller "röd paprika", i alla böjningar."""
    parts = []
    for stem in map(_stem, re.findall(r"\w+", words)):
        parts.append("|".join(map(_place, sorted({stem, *(ending.sub(other, stem) for ending, other in SOUNDS)}))))
    if not parts:
        return re.compile(r"(?!)")  # Bara skiljetecken. Det finns aldrig i en text.
    groups = [f"{PART}(?:{others})" for pattern, others in GROUPS.items() if re.fullmatch(pattern, words)]
    return re.compile("|".join([r"\w*\W+".join(f"(?:{part})" for part in parts), *groups]))


ALL_KNOWN = "\n".join(KNOWN | RAW)


def is_familiar(words):
    """Om appen känner till det familjen har skrivit. Annars kan det vara felstavat, och då hittas det inte i recepten."""
    parts = [word for word in re.findall(r"\w+", words.lower()) if word not in NEUTRAL]
    return bool(parts) and all(_own(word).search(ALL_KNOWN) or UNSURE.search(word) for word in parts)


def contains(text, allergens, other=()):
    """Allergener och egna ord som nämns i texten, bortsett från "utan ägg" och "mjölkfri". "Med eller utan" räknas."""
    text = re.sub(rf"(?<!\beller )(?<!\bor )\b(?:utan|ej|uden|uten|without)\s+\w+|{WITHOUT}", " ", text.lower())
    found = [key for key in allergens if PATTERNS[key].search(text)]
    return found + [word for word in other if _own(word.lower()).search(text)]


def relevant(name, allergens):
    """Allergenerna att leta efter i varan. En glutenfri pasta stoppas inte som pasta, men måste godkännas ändå."""
    lower = name.lower()
    return [key for key in allergens if key not in FREE_FROM or not FREE_FROM[key].search(lower)]


def judge(name, allergens, other=(), declared=()):
    """Returnerar ("stopp", träffar), ("okänd", []) eller ("känd", [])."""
    if not allergens and not other:
        return "känd", []
    checked = relevant(name, allergens)
    if "mjolk" in declared:  # AI:n anger bara mjölk, även för laktos.
        declared = [*declared, "laktos"]
    hits = contains(name, checked, other)
    hits += [key for key in checked if key in declared and key not in hits]
    if hits:
        return "stopp", hits
    if UNSURE.search(name.lower()) or any(key in SOMETIMES and SOMETIMES[key].search(name.lower()) for key in allergens):
        return "okänd", []
    words = [word for word in re.findall(r"[^\W\d_]+", name.lower()) if word not in NEUTRAL]
    known = words and all(word in KNOWN or word in RAW or _stem(word) in KNOWN_STEMS for word in words)
    return ("känd" if known else "okänd"), []


def mentioned(text, names, allergens, other=()):
    """Det i receptets text som familjen undviker, även om det saknas bland ingredienserna i names."""
    free = {key for key, word in FREE_FROM.items() if key in allergens and any(word.search(name.lower()) for name in names)}
    hits = contains(text, [key for key in allergens if key not in free], other)
    # Stegen säger ofta bara "pastan" om den glutenfria pastan. Vetemjöl är däremot alltid vetemjöl.
    if "gluten" in free and GRAINS.search(re.sub(rf"(?:{WITHOUT})\s+\w+", " ", text.lower())):
        hits.append("gluten")
    return hits
