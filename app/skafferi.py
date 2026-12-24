"""Basvaror som finns hemma. De köps inte in igen förrän de är förbrukade eller någon säger att de är slut."""

import re

from . import allergier

# Varor som räknas som samma sak hemma, till exempel spaghetti och penne.
GROUPS = {
    "Pasta": r"(?:snabb|fullkorns)?(?:pasta|makaroner|makaroni|spaghetti)|spagetti|"
             r"penne|fusilli|tagliatelle|rigatoni|farfalle|linguine",
    "Ris": r"(?:jasmin|basmati|fullkorns|långkorns|risotto)?ris",
    "Olja": r"(?:oliv|raps|mat|solros)?olja|(?:oliven|raps|solsikke|mad)?olie",
    "Salt": r"(?:havs|fling|bords)?salt",
    "Peppar": r"(?:svart|vit)?peppar|(?:sort|hvid)?peber",
    "Socker": r"(?:strö)?socker|(?:rør)?sukker",
    "Vetemjöl": r"vetemjöl|hvedemel",
    "Vinäger": r"\w*vinäger|\w*eddike",
    "Senap": r"\w*senap|\w*sennep",
    "Sojasås": r"soja(?:sås|sovs|sauce)?",
    "Buljong": r"\w*buljong(?:tärning(?:ar)?|fond|pulver)?|\w*bouillon(?:terning(?:er)?|pulver)?",
    "Krossade tomater": r"krossade tomater|hakkede tomater",
}
# Fler varor som håller länge och därför är värda att köpa extra av på kampanj.
DURABLE = re.compile(r"nudlar|bulgur|couscous|quinoa|matvete|linser|kikärt|bönor|majs\b|mjöl\b|gryn\b|ströbröd|ketchup|"
                     r"krydd|sirap|honung|tomatpuré|passerade|kokosmjölk|tonfisk|risoni|lasagneplattor|ris\b|müsli|"
                     r"nudler|kikært|bønner|mel\b|rasp\b|honning|tomatkoncentrat|kokosmælk|tun\b|lasagneplader|mysli")
FRESH = re.compile(r"färsk|fryst|frysta|haricots|gröna bönor|sockerärt|kokt|pastasallad|gris\b|frisk|frost|frosne|"
                   r"frossen|grønne bønner|sukkerært|kogt|pastasalat|friske?")
SPECIAL = re.compile(r"\w+fri(?:a|tt)?\b|vegansk")  # Glutenfri pasta får aldrig bytas mot vanlig.
DESCRIPTIONS = {"torkad", "torkade", "torkat", "malen", "mald", "malet", "hel", "hela", "grov", "fin", "neutral",
                "tørret", "tørrede", "stødt", "groft"}
COMMON = [*GROUPS, "Ketchup", "Havregryn", "Tomatpuré", "Kokosmjölk", "Paprikapulver", "Oregano", "Timjan", "Curry",
          "Spiskummin", "Kanel"]
ENOUGH = 0.9  # Så stor del av behovet räcker, eftersom mängderna är ungefärliga.


def identify(name):
    """(nyckel, namn) för varan i skafferiet."""
    lower = " ".join(name.lower().split())
    if not SPECIAL.search(lower) and not FRESH.search(lower):
        for label, pattern in GROUPS.items():
            if re.search(rf"\b(?:{pattern})\b", lower):
                return label.lower(), label
    words = [allergier._stem(w) for w in re.findall(r"[^\W\d_]+", lower) if w not in DESCRIPTIONS]
    return " ".join(words) or lower, name[:1].upper() + name[1:]


def is_durable(name):
    lower = name.lower()
    return not FRESH.search(lower) and (identify(name)[0] in {g.lower() for g in GROUPS} or bool(DURABLE.search(lower)))


def compare(item, left):
    """Jämför behovet med det som finns, där None är en okänd mängd. missing är det som måste köpas."""
    item["have"] = None if left is None else max(0, left)
    item["home"] = left is None or left >= item["need"] * ENOUGH
    item["missing"] = item["need"] - item["have"] if not item["home"] else 0


class Skafferi:
    """En vara utan mängd finns hemma tills någon säger att den är slut.

    Det som veckan behöver dras av först när nästa vecka godkänns, så att samma vecka kan godkännas om.
    """

    def __init__(self, lager):
        self.lager = lager

    def all(self):
        with self.lager.db() as db:
            rows = db.execute("SELECT * FROM skafferi ORDER BY svensk(namn)").fetchall()
        used, units = (self.lager.value("uttag", {}).get(name, {}) for name in ("behov", "enheter"))
        return [{**dict(r), "behov": used.get(r["nyckel"], 0), "enhet": r["enhet"] or units.get(r["nyckel"]),
                 "kvar": None if r["mangd"] is None else max(0, r["mangd"] - used.get(r["nyckel"], 0))} for r in rows]

    def set_amount(self, name, amount, unit):
        """Det någon har mätt eller uppskattat hemma ersätter appens egen räkning. Noll betyder slut."""
        key, label = identify(name)
        if amount <= 0:
            return self.remove(key)
        with self.lager.db() as db:
            db.execute("INSERT OR REPLACE INTO skafferi VALUES (?, ?, ?, ?)", (key, label, amount, unit))

    def set_home(self, name):
        key, label = identify(name)
        with self.lager.db() as db:
            db.execute("INSERT INTO skafferi VALUES (?, ?, NULL, NULL) ON CONFLICT (nyckel) "
                       "DO UPDATE SET mangd = NULL, enhet = NULL", (key, label))

    def remove(self, key):
        with self.lager.db() as db:
            db.execute("DELETE FROM skafferi WHERE nyckel = ?", (key,))

    def bought(self, name, amount, unit, undo=False):
        """Lägger till det som köpts, eller tar bort det igen om någon bockade i fel."""
        key, label = identify(name)
        if not amount:
            return self.remove(key) if undo else self.set_home(name)
        with self.lager.db() as db:
            if undo:
                db.execute("UPDATE skafferi SET mangd = mangd - ? WHERE nyckel = ? AND enhet = ?", (amount, key, unit))
            else:
                db.execute("INSERT INTO skafferi VALUES (?, ?, ?, ?) ON CONFLICT (nyckel) DO UPDATE SET mangd = "
                           "CASE WHEN enhet = excluded.enhet THEN mangd + excluded.mangd ELSE mangd END",
                           (key, label, amount, unit))
            db.execute("DELETE FROM skafferi WHERE mangd <= 0")

    def _settle(self, plan_id):
        """Drar av det förra veckan använde."""
        last = self.lager.value("uttag", {})
        if last and last["plan"] != plan_id:
            with self.lager.db() as db:
                db.executemany("UPDATE skafferi SET mangd = mangd - ? WHERE nyckel = ?",
                               [(need, key) for key, need in last["behov"].items()])
                db.execute("DELETE FROM skafferi WHERE mangd <= 0")
            self.lager.set("uttag", {"plan": plan_id, "behov": {}, "enheter": {}})

    def release(self, plan_id):
        """Veckan blev inte av, så det den skulle ha använt finns kvar hemma."""
        if self.lager.value("uttag", {}).get("plan") == plan_id:
            self.lager.set("uttag", {})

    def mark(self, items, plan_id):
        """Märker basvarorna på listan, och vilka av dem som redan finns hemma."""
        self._settle(plan_id)
        with self.lager.db() as db:
            stock = {r["nyckel"]: dict(r) for r in db.execute("SELECT * FROM skafferi")}
        used, units = {}, {}
        for item in items:
            item["staple"] = item["pantry"] or is_durable(item["name"])
            if not item["staple"]:
                continue
            key, _ = identify(item["name"])
            row = stock.get(key)
            if row and row["enhet"] in (None, item["unit"]):
                left = None if row["mangd"] is None else row["mangd"] - used.get(key, 0)
                compare(item, left)
            else:
                item["home"] = bool(row)
            if not row or row["enhet"] in (None, item["unit"]):
                used[key], units[key] = used.get(key, 0) + item["need"], item["unit"]
            item["pantry"] = item["pantry"] or item["home"]
        self.lager.set("uttag", {"plan": plan_id, "behov": used, "enheter": units})
