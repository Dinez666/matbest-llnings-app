"""Det som finns hemma i skafferi, kyl och frys. Det köps inte in igen förrän det är slut."""

import re
import threading
from datetime import date, datetime, timedelta
from functools import wraps

from . import allergier, hallbarhet
from .tid import SWEDEN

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
EXTRAS = re.compile(r"\s(?:i|med|utan|uden|på|till|til)\s.*")  # Tonfisk i olja är tonfisk och ingen olja.
SPECIAL = re.compile(r"\w+fri(?:a|tt)?\b|vegansk")  # Glutenfri pasta får aldrig bytas mot vanlig.
DESCRIPTIONS = {"torkad", "torkade", "torkat", "malen", "mald", "malet", "hel", "hela", "grov", "fin", "neutral",
                "tørret", "tørrede", "stødt", "groft"}
COMMON = [*GROUPS, "Ketchup", "Havregryn", "Tomatpuré", "Kokosmjölk", "Paprikapulver", "Oregano", "Timjan", "Curry",
          "Spiskummin", "Kanel"]
PLACES = {"skafferi": "Skafferi", "kyl": "Kyl", "frys": "Frys"}
USE_ORDER = ("kyl", "skafferi", "frys")  # Det som är i kylen går åt först.
SOON = 7  # Så många dagar före sitt datum ska en vara ätas upp först.
REST_SHARE = 0.25  # Så stor del av en förpackning ska bli över för att appen ska fråga om den.
REST_DAYS = 14
FROZEN = re.compile(r"fryst|frysta|frost|frosne|frossen")
ENOUGH = 0.9  # Så stor del av behovet räcker, eftersom mängderna är ungefärliga.


def identify(name):
    """(nyckel, namn) för varan i skafferiet."""
    lower = " ".join(name.lower().split())
    if not SPECIAL.search(lower) and not FRESH.search(lower):
        for label, pattern in GROUPS.items():
            if re.search(rf"\b(?:{pattern})\b", EXTRAS.sub("", lower)):
                return label.lower(), label
    words = [allergier._stem(w) for w in re.findall(r"[^\W\d_]+", lower) if w not in DESCRIPTIONS]
    return " ".join(words) or lower, name[:1].upper() + name[1:]


def is_durable(name):
    lower = name.lower()
    return not FRESH.search(lower) and (identify(name)[0] in {g.lower() for g in GROUPS} or bool(DURABLE.search(lower)))


def comparable(first, second):
    """Om två mängder går att räkna ihop. Gram och milliliter är nära nog, men inte gram och styck."""
    return first == second or {first, second} == {"g", "ml"}


def compare(item, left):
    """Jämför behovet med det som finns, där None är en okänd mängd. missing är det som måste köpas."""
    item["have"] = None if left is None else max(0, left)
    item["home"] = left is None or left >= item["need"] * ENOUGH
    item["missing"] = item["need"] - item["have"] if not item["home"] else 0


def today():
    return datetime.now(SWEDEN).date()


def _row_key(key, place):
    """Samma vara kan finnas både i kylen och i frysen."""
    return key if place == "skafferi" else f"{key}|{place}"


def base_key(row_key):
    return row_key.split("|")[0]


def outdated(row):
    """Det som ligger i kylen med passerat datum räknas inte som mat att laga av."""
    return row["plats"] == "kyl" and bool(row["bast_fore"]) and row["bast_fore"] < today().isoformat()


def rest_key(item):
    """Numret på frågan om det som blir över. Varan får ett nytt nummer när listan görs om, men frågan är densamma."""
    return item.get("rest") or str(item["id"])


def meal_key(entry):
    return f"{entry['datum']}/{entry['maltid']}"


def one_at_a_time(method):
    """Två tryck samtidigt räknar annars på samma gamla värden, så att maten dras av två gånger."""
    @wraps(method)
    def locked(self, *args, **kwargs):
        with self._lock:
            return method(self, *args, **kwargs)
    return locked


class Skafferi:
    """En vara utan mängd finns hemma tills någon säger att den är slut.

    Det som veckan behöver dras av när en rätt är lagad, och resten när nästa vecka godkänns. På så sätt kan samma vecka
    godkännas om.
    """

    def __init__(self, lager):
        self.lager, self._lock = lager, threading.RLock()

    @staticmethod
    def _rows(db, key=None):
        """Raderna i den ordning de används: kylen före frysen, och det äldsta datumet först."""
        rows = [dict(r) for r in db.execute("SELECT * FROM skafferi")]
        return sorted((r for r in rows if key is None or base_key(r["nyckel"]) == key),
                      key=lambda r: (USE_ORDER.index(r["plats"]), r["bast_fore"] or "9999"))

    def all(self):
        """Allt som finns hemma. behov är det som veckan ska använda av varan, och kvar är det som blir över."""
        with self.lager.db() as db:
            names = [r["nyckel"] for r in db.execute("SELECT nyckel FROM skafferi ORDER BY svensk(namn)")]
            rows = self._rows(db)
        used, units = (dict(self.lager.value("uttag", {}).get(name, {})) for name in ("behov", "enheter"))
        minimum, usable = self.minimum(), {}
        for row in rows:
            usable.setdefault(base_key(row["nyckel"]), []).append(row)
        for key, same in usable.items():
            need = used.get(key, 0)
            for number, row in enumerate(same, 1):
                have = row["mangd"]
                # Den sista raden får stå för det som saknas.
                row["behov"] = need if have is None or number == len(same) else 0 if outdated(row) else min(need, have)
                need -= row["behov"]
                row["enhet"] = row["enhet"] or units.get(key)
                row["kvar"] = None if have is None else max(0, have - row["behov"])
                row["minst"] = minimum.get(key)
        return sorted(rows, key=lambda r: names.index(r["nyckel"]))

    def _good_rows(self, db, key):
        """Raderna utom det som har gått ut i kylen. Det nya får en egen rad, annars räknas även det som utgånget."""
        return [row for row in self._rows(db, key) if not outdated(row)]

    @one_at_a_time
    def set_amount(self, name, amount, unit):
        """Det någon har mätt eller uppskattat hemma ersätter appens egen räkning. Noll betyder slut.

        Ligger varan på flera platser är det kylen som ändras först, för det är därifrån den tas.
        """
        key, label = identify(name)
        if amount <= 0:
            return self.remove(key)
        with self.lager.db() as db:
            rows = self._good_rows(db, key)
            if not rows:
                db.execute("INSERT INTO skafferi (nyckel, namn, mangd, enhet) VALUES (?, ?, ?, ?)", (key, label, amount, unit))
                return
            # Raden som får det som inte ryms på de andra: den med okänd mängd, annars den som används först.
            last = next((row for row in rows if row["mangd"] is None or not comparable(row["enhet"], unit)), rows[0])
            for row in reversed(rows):
                if row is not last:
                    left = min(amount, row["mangd"] or 0) if comparable(row["enhet"], unit) else 0
                    amount -= left
                    db.execute("UPDATE skafferi SET mangd = ? WHERE nyckel = ?", (left, row["nyckel"]))
            db.execute("UPDATE skafferi SET mangd = ?, enhet = ? WHERE nyckel = ?", (amount, unit, last["nyckel"]))
            db.execute("DELETE FROM skafferi WHERE mangd <= 0")

    @one_at_a_time
    def set_home(self, name):
        key, label = identify(name)
        with self.lager.db() as db:
            rows = self._good_rows(db, key)
            if rows:
                db.execute("UPDATE skafferi SET mangd = NULL, enhet = NULL WHERE nyckel = ?", (rows[0]["nyckel"],))
            else:
                db.execute("INSERT INTO skafferi (nyckel, namn) VALUES (?, ?)", (key, label))

    @one_at_a_time
    def put(self, name, amount, unit, place="skafferi", best_before=None, guessed=False, opened=None):
        """Lägger till en vara på en plats. Finns den redan där läggs mängden till och det tidigaste datumet gäller.

        Det som har gått ut i kylen ersätts av det nya.
        """
        key, label = identify(name)
        row_key = _row_key(key, place)
        with self.lager.db() as db:
            old = db.execute("SELECT * FROM skafferi WHERE nyckel = ?", (row_key,)).fetchone()
            if old and not outdated(old):
                if amount and old["mangd"] and comparable(old["enhet"], unit):
                    amount += old["mangd"]
                if old["bast_fore"] and (not best_before or old["bast_fore"] <= best_before):
                    best_before, guessed = old["bast_fore"], old["ungefar"]
                opened = opened or old["oppnad"]
            db.execute("INSERT OR REPLACE INTO skafferi (nyckel, namn, mangd, enhet, plats, bast_fore, ungefar, oppnad) "
                       "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                       (row_key, label, amount or None, unit if amount else None, place, best_before,
                        int(bool(guessed and best_before)), opened))

    def _moved_date(self, row, place, best_before):
        """(datum, om det är ungefärligt) när raden ändras. Det någon själv har skrivit gäller alltid."""
        if best_before != row["bast_fore"] or place == row["plats"]:
            return best_before, bool(row["ungefar"]) and best_before == row["bast_fore"]
        if place == "frys":
            return hallbarhet.last_day(row["namn"], "frys", today()), True
        if row["plats"] == "frys":
            return (hallbarhet.last_day(row["namn"], "tinad", today()), True) if place == "kyl" else (None, False)
        if place == "kyl" and not best_before:
            return hallbarhet.last_day(row["namn"], "kyl", today()), True
        return (None, False) if row["ungefar"] else (best_before, False)

    @one_at_a_time
    def handle(self, row_key, action):
        """Varan i kylen eller frysen har öppnats, frysts in eller tinats, så datumet räknas om."""
        row = next((r for r in self.all() if r["nyckel"] == row_key), None)
        if not row or row["plats"] != ("frys" if action == "tina" else "kyl"):
            return False
        if action == "oppna":
            last = min(filter(None, (row["bast_fore"], hallbarhet.last_day(row["namn"], "oppnad", today()))))
            with self.lager.db() as db:
                db.execute("UPDATE skafferi SET oppnad = ?, ungefar = CASE WHEN bast_fore = ? THEN ungefar ELSE 1 END, "
                           "bast_fore = ? WHERE nyckel = ?", (today().isoformat(), last, last, row_key))
        else:
            self.edit(row_key, row["mangd"], row["enhet"], "kyl" if action == "tina" else "frys", row["bast_fore"])
        return True

    @one_at_a_time
    def edit(self, row_key, amount, unit, place, best_before):
        """Ändrar en rad. Flyttas den till en plats där varan redan finns slås de ihop."""
        with self.lager.db() as db:
            row = db.execute("SELECT * FROM skafferi WHERE nyckel = ?", (row_key,)).fetchone()
            if not row:
                return
            best_before, guessed = self._moved_date(row, place, best_before)
            opened = row["oppnad"] if place == row["plats"] else None
            moved = _row_key(base_key(row_key), place)
            if moved == row_key or not db.execute("SELECT 1 FROM skafferi WHERE nyckel = ?", (moved,)).fetchone():
                db.execute("UPDATE skafferi SET nyckel = ?, mangd = ?, enhet = ?, plats = ?, bast_fore = ?, ungefar = ?, "
                           "oppnad = ? WHERE nyckel = ?",
                           (moved, amount, unit if amount else None, place, best_before, int(guessed), opened, row_key))
                return
            db.execute("DELETE FROM skafferi WHERE nyckel = ?", (row_key,))
        self.put(row["namn"], amount, unit, place, best_before, guessed, opened)

    def remove(self, key):
        """Varan är slut överallt."""
        with self.lager.db() as db:
            db.executemany("DELETE FROM skafferi WHERE nyckel = ?", [(row["nyckel"],) for row in self._rows(db, key)])

    def remove_row(self, row_key):
        """Varan är slut på en av platserna."""
        with self.lager.db() as db:
            db.execute("DELETE FROM skafferi WHERE nyckel = ?", (row_key,))

    @staticmethod
    def _take(db, rows, amount):
        """Drar av mängden, från en rad i taget. Returnerar det som togs, så att det går att lägga tillbaka."""
        taken = []
        for row in rows:
            if row["mangd"] is None or amount <= 0:
                continue
            part = min(amount, row["mangd"])
            amount -= part
            taken.append({**row, "mangd": part})
            db.execute("UPDATE skafferi SET mangd = mangd - ? WHERE nyckel = ?", (part, row["nyckel"]))
        db.execute("DELETE FROM skafferi WHERE mangd <= 0")
        return taken

    @one_at_a_time
    def bought(self, name, amount, unit):
        """Lägger till det som köpts. Returnerar det som ändrades, så att take_back kan ångra just det."""
        key, label = identify(name)
        with self.lager.db() as db:
            rows = self._good_rows(db, key)
            if not amount:  # Hur mycket det är i förpackningen är okänt, så varan finns hemma tills någon säger annat.
                if not rows:
                    db.execute("INSERT INTO skafferi (nyckel, namn) VALUES (?, ?)", (key, label))
                    return {"nyckel": key, "fore": None}
                first = rows[0]
                db.execute("UPDATE skafferi SET mangd = NULL, enhet = NULL WHERE nyckel = ?", (first["nyckel"],))
                return {"nyckel": first["nyckel"], "fore": [first["mangd"], first["enhet"]]}
            if not rows:
                db.execute("INSERT INTO skafferi (nyckel, namn, mangd, enhet) VALUES (?, ?, ?, ?)", (key, label, amount, unit))
                return {"nyckel": key, "mangd": amount, "enhet": unit}
            same = next((row for row in rows if comparable(row["enhet"], unit)), None)
            if same:
                db.execute("UPDATE skafferi SET mangd = mangd + ? WHERE nyckel = ?", (amount, same["nyckel"]))
            return {"nyckel": same["nyckel"], "mangd": amount, "enhet": unit} if same else None

    @one_at_a_time
    def take_back(self, change):
        """Någon bockade i fel, så det som bought ändrade görs ogjort. Det som fanns hemma innan ligger kvar."""
        if not change:
            return
        with self.lager.db() as db:
            if "fore" in change:
                if change["fore"]:
                    db.execute("UPDATE skafferi SET mangd = ?, enhet = ? WHERE nyckel = ? AND mangd IS NULL",
                               (*change["fore"], change["nyckel"]))
                else:
                    db.execute("DELETE FROM skafferi WHERE nyckel = ? AND mangd IS NULL", (change["nyckel"],))
                return
            rows = [row for row in self._rows(db, base_key(change["nyckel"])) if comparable(row["enhet"], change["enhet"])]
            # Varan kan ha flyttats till en annan plats sedan den köptes.
            self._take(db, sorted(rows, key=lambda row: row["nyckel"] != change["nyckel"]), change["mangd"])

    # Det som veckan använder

    def _settle(self, plan_id):
        """Drar av det förra veckan använde och som inte redan är draget när rätterna lagades."""
        last = self.lager.value("uttag", {})
        if last and last["plan"] != plan_id:
            with self.lager.db() as db:
                for key, need in last["behov"].items():
                    unit = last.get("enheter", {}).get(key)
                    self._take(db, [row for row in self._good_rows(db, key)
                                    if not unit or comparable(row["enhet"], unit)], need)
            self.lager.set("uttag", {"plan": plan_id, "behov": {}, "enheter": {}})

    @one_at_a_time
    def release(self, plan_id):
        """Veckan blev inte av, så det den skulle ha använt finns kvar hemma."""
        if self.lager.value("uttag", {}).get("plan") == plan_id:
            self.lager.set("uttag", {})

    def _usable(self):
        with self.lager.db() as db:
            stock = {}
            for row in self._rows(db):
                if not outdated(row):
                    stock.setdefault(base_key(row["nyckel"]), []).append(row)
        return stock

    @one_at_a_time
    def mark(self, items, plan_id):
        """Märker det på listan som är basvaror eller finns hemma.

        Färsk mat räknas bara om någon har lagt in den, eller om den alltid ska finnas hemma.
        """
        self._settle(plan_id)
        stock, minimum, used, units = self._usable(), self.minimum(), {}, {}
        for item in items:
            key = identify(item["name"])[0]
            rows = stock.get(key, [])
            same = [row for row in rows if row["enhet"] is None or comparable(row["enhet"], item["unit"])]
            item["staple"] = item["pantry"] or is_durable(item["name"])
            if not item["staple"]:
                if not same and (rows or key not in minimum):
                    continue
                item["staple"] = item["fresh"] = True
            if same:
                known = all(row["mangd"] is not None for row in same)
                compare(item, sum(row["mangd"] for row in same) - used.get(key, 0) if known else None)
            else:
                item["home"] = bool(rows)
            # Buljongtärning i st och buljong i ml går inte att lägga ihop, så bara den första räknas.
            if (not rows or same) and comparable(units.setdefault(key, item["unit"]), item["unit"]):
                used[key] = used.get(key, 0) + item["need"]
            item["pantry"] = item["pantry"] or item["home"]
        self.lager.set("uttag", {"plan": plan_id, "behov": used, "enheter": units})

    @one_at_a_time
    def spare(self, covered):
        """Det som redan är köpt till veckan tas inte från det som ligger hemma."""
        usage = self.lager.value("uttag", {})
        for name, amount in covered:
            key = identify(name)[0]
            if key in usage.get("behov", {}):
                usage["behov"][key] = max(0, usage["behov"][key] - amount)
        self.lager.set("uttag", usage)

    # Lagade rätter

    def cooked(self):
        """Lagade måltider per datum och måltid."""
        return self.lager.value("lagade", {})

    def is_cooked(self, entry):
        return self.cooked().get(meal_key(entry), {}).get("titel") == entry["ratt"]["titel"]

    @one_at_a_time
    def cook(self, entry):
        """Drar av det som rätten använde. En vecka som redan är avräknad dras inte igen."""
        if self.is_cooked(entry):
            return
        usage, taken, needs = self.lager.value("uttag", {}), [], {}
        if usage and usage["plan"] == entry.get("plan"):
            with self.lager.db() as db:
                for part in entry["ratt"]["ingredienser"]:
                    key = identify(part["vara"])[0]
                    amount = min(part["mangd"], usage["behov"].get(key, 0))
                    if amount > 0 and comparable(usage["enheter"].get(key), part["enhet"]):
                        usage["behov"][key] -= amount
                        needs[key] = needs.get(key, 0) + amount
                        rows = [row for row in self._good_rows(db, key) if comparable(row["enhet"], part["enhet"])]
                        taken += self._take(db, rows, amount)
            self.lager.set("uttag", usage)
        oldest = (today() - timedelta(days=60)).isoformat()
        kept = {key: value for key, value in self.cooked().items() if key >= oldest}
        self.lager.set("lagade", {**kept, meal_key(entry): {"titel": entry["ratt"]["titel"], "plan": entry.get("plan"),
                                                            "tagit": taken, "behov": needs}})

    @one_at_a_time
    def uncook(self, entry):
        """Någon tryckte fel, så det som drogs av läggs tillbaka."""
        cooked = self.cooked()
        record = cooked.pop(meal_key(entry), None)
        if not record:
            return
        with self.lager.db() as db:
            for row in record["tagit"]:
                db.execute("INSERT INTO skafferi (nyckel, namn, mangd, enhet, plats, bast_fore, ungefar, oppnad) "
                           "VALUES (:nyckel, :namn, :mangd, :enhet, :plats, :bast_fore, :ungefar, :oppnad) "
                           "ON CONFLICT (nyckel) DO UPDATE SET mangd = mangd + excluded.mangd",
                           {"ungefar": 0, "oppnad": None, **row})
        usage = self.lager.value("uttag", {})
        if usage and usage["plan"] == record["plan"]:
            for key, amount in record["behov"].items():
                usage["behov"][key] = usage["behov"].get(key, 0) + amount
            self.lager.set("uttag", usage)
        self.lager.set("lagade", cooked)

    # Det som alltid ska finnas hemma

    def minimum(self):
        """Lägsta mängd per vara."""
        return self.lager.value("alltid", {})

    @one_at_a_time
    def set_minimum(self, name, amount, unit):
        key, label = identify(name)
        saved = {k: v for k, v in self.minimum().items() if k != key}
        if amount:
            saved[key] = {"namn": label, "mangd": amount, "enhet": unit}
        self.lager.set("alltid", saved)

    def _shortage(self, key, wanted):
        """Det som fattas till veckans rätter, och det som sedan fattas upp till den lägsta mängden."""
        rows, usage, unit = self._usable().get(key, []), self.lager.value("uttag", {}), wanted["enhet"]
        need = usage.get("behov", {}).get(key, 0)
        # Okänd mängd eller en annan enhet går inte att jämföra.
        if any(row["mangd"] is None or not comparable(row["enhet"], unit) for row in rows) or \
                (need and not comparable(usage["enheter"].get(key), unit)):
            return 0, 0
        have = sum(row["mangd"] for row in rows)
        lacking = wanted["mangd"] - max(0, have - need)
        return need - have if have < need * ENOUGH else 0, lacking if lacking > wanted["mangd"] * (1 - ENOUGH) else 0

    def top_up(self, items):
        """Lägger till det som behövs för att komma upp i den lägsta mängden när veckan är slut.

        always är den delen av det som ska köpas. Den räknas om varje gång, för det som finns hemma kan ha ändrats sedan sist.
        """
        for key, wanted in self.minimum().items():
            short, lacking = self._shortage(key, wanted)
            same = [item for item in items if identify(item["name"])[0] == key and comparable(item["unit"], wanted["enhet"])]
            # Hellre raden som redan har fått påfyllningen, sedan en som ändå ska köpas.
            item = min(same, key=lambda i: (not i.get("always"), bool(i.get("home"))), default=None)
            if not item and lacking:
                item = {"name": wanted["namn"], "unit": wanted["enhet"], "dishes": [], "allergens": []}
                items.append(item)
            if not item or not (lacking or item.get("always")):
                continue
            # Spaghetti och penne delar på samma pasta, så det som står på de andra raderna räknas bort.
            others = sum(i.get("missing") or i["need"] for i in same if i is not item and not i.get("home"))
            item |= {"missing": max(0, short - others) + lacking, "always": lacking, "staple": True}
            item["home"] = item["pantry"] = not item["missing"]
            if not item["dishes"]:
                item["need"] = item["missing"] or wanted["mangd"]

    # Rester och det som snart går ut

    @one_at_a_time
    def note_rest(self, item, left):
        """Sparar en fråga om det som blir över av en vara på inköpslistan, eller tar bort den om inget blir över."""
        key, amount = rest_key(item), round(left, None if left >= 10 else 2)
        rests = self.lager.value("rester", {})
        before = rests.pop(key, None)
        if amount:
            size = next(iter(item.get("products") or []), {}).get("size")
            rests[key] = before if before and before["mangd"] == amount else {
                "namn": item["name"], "mangd": amount, "enhet": item["unit"], "datum": today().isoformat(),
                "plats": "frys" if FROZEN.search(item["name"].lower()) else "kyl",
                "plan": self.lager.value("inkopsinfo", {}).get("plan"), "hel": bool(size) and left % size == 0}
        self.lager.set("rester", rests)

    def rests(self):
        oldest = (today() - timedelta(days=REST_DAYS)).isoformat()
        return {key: rest for key, rest in self.lager.value("rester", {}).items() if rest["datum"] >= oldest}

    @one_at_a_time
    def drop_rest(self, rest_id):
        """Någon har svarat på frågan, som returneras."""
        rests = self.rests()
        answered = rests.pop(rest_id, None)
        self.lager.set("rester", rests)
        return answered

    def soon(self):
        """Det som har passerat sitt datum eller gör det inom en vecka, med det äldsta först."""
        limit = (today() + timedelta(days=SOON)).isoformat()
        return sorted((row for row in self.all() if row["bast_fore"] and row["bast_fore"] <= limit and row["kvar"] != 0),
                      key=lambda row: row["bast_fore"])

    def lacking(self, dish, rows):
        """Det som saknas för att laga rätten nu, av det som blir över när veckan är lagad. rows kommer från all.

        kolla är basvaror som ingen har lagt in, och varor där mängden inte går att jämföra.
        """
        stock, missing, unsure = {}, [], []
        for row in rows:
            if row["kvar"] != 0 and not outdated(row):
                stock.setdefault(base_key(row["nyckel"]), []).append(row)
        for part in dish["ingredienser"]:
            found = stock.get(identify(part["vara"])[0], [])
            same = [row for row in found if comparable(row["enhet"], part["enhet"])]
            if any(row["kvar"] is None for row in found) or sum(r["kvar"] for r in same) >= part["mangd"] * ENOUGH:
                continue
            (unsure if part["basvara"] or (found and not same) else missing).append(part["vara"])
        return {"saknas": missing, "kolla": unsure}

    def for_ai(self, start):
        """Det AI:n får veta: basvaror, det som ska ätas upp med sista dagen i planen, och det som finns i frysen."""
        home, first, frozen = [], [], []
        limit = start + timedelta(days=SOON)
        for row in self.all():
            if row["kvar"] == 0 or outdated(row):
                continue
            last = date.fromisoformat(row["bast_fore"]) if row["bast_fore"] else None
            text = row["namn"] + (f" {row['kvar']:g} {row['enhet']}" if row["kvar"] else "")
            if row["plats"] == "kyl" and last and last < start:
                continue  # Hinner gå ut innan planen börjar.
            if row["plats"] == "kyl" or (last and last <= limit):
                first.append((last or date.max, text + (f" (senast dag {max(1, (last - start).days + 1)})" if last else "")))
            elif row["plats"] == "frys":
                frozen.append(text)
            else:
                home.append(row["namn"])
        return {"hemma": home, "at_upp": [text for _last, text in sorted(first)], "frys": frozen}
