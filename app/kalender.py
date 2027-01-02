"""Den godkända maten per datum, som kalenderfil och som JSON för Home Assistant."""

import re
import secrets
from datetime import date, datetime, timedelta, timezone

from .installningar import MEALS
from .sprak import _
from .tid import SWEDEN

TIMES = {"frukost": "07:30", "lunch": "12:00", "middag": "17:30"}
KEEP_DAYS = 60
RATE_DAYS = 14


def plan_dates(plan):
    """Datumen som planen täcker, även dagar vars rätter har valts bort."""
    days = plan.get("dagar") or max(int(dish["plats"].split("-")[0]) for dish in plan["ratter"])
    if isinstance(days, int):  # Äldre planer har ett antal dagar i följd, eller inget alls.
        days = range(1, days + 1)
    start = date.fromisoformat(plan["start"])
    return {(start + timedelta(days=day - 1)).isoformat() for day in days}


def plan_entries(plan, links=None):
    """Planens rätter per datum. links är receptens adresser per plats."""
    start, entries = date.fromisoformat(plan["start"]), []
    for dish in plan["ratter"]:
        day, meal = dish["plats"].split("-")
        entries.append({"datum": (start + timedelta(days=int(day) - 1)).isoformat(), "maltid": meal, "ratt": dish,
                        "lank": (links or {}).get(dish["plats"]), "plan": plan.get("id")})
    return entries


def in_order(entries):
    order = list(MEALS)
    return sorted(entries, key=lambda e: (e["datum"], order.index(e["maltid"])))


def with_boxes(entries):
    """Lägger till matlådorna som lunch dagen efter, där ingen annan lunch är planerad.

    De räknas fram varje gång, så att de alltid stämmer när en rätt byts eller tas bort.
    """
    lunches, boxes = {e["datum"] for e in entries if e["maltid"] == "lunch"}, {}
    for entry in in_order(entries):
        after = (date.fromisoformat(entry["datum"]) + timedelta(days=1)).isoformat()
        if entry["ratt"].get("matlador") and after not in lunches:
            boxes[after] = {**entry, "datum": after, "maltid": "lunch", "lada": True}
    return in_order([*entries, *boxes.values()])


def entry_title(entry):
    return _("Matlåda: {title}", title=entry["ratt"]["titel"]) if entry.get("lada") else entry["ratt"]["titel"]


class KalenderFel(Exception):
    """Fel med en text som kan visas för användaren."""


class Kalender:
    def __init__(self, lager):
        self.lager = lager

    def token(self, renew=False):
        """Den hemliga delen av länken. Kalenderprogram kan inte logga in, så länken är nyckeln."""
        token = self.lager.value("kalendernyckel")
        if not token or renew:
            token = secrets.token_urlsafe(24)
            self.lager.set("kalendernyckel", token)
        return token

    def valid(self, token):
        saved = self.lager.value("kalendernyckel")
        return bool(saved) and secrets.compare_digest(saved.encode(), token.encode())

    def times(self):
        return {**TIMES, **self.lager.value("maltidstider", {})}

    def set_times(self, times):
        if any(not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", times.get(meal, "")) for meal in MEALS):
            raise KalenderFel(_("Skriv tiderna som 17:30."))
        self.lager.set("maltidstider", {meal: times[meal] for meal in MEALS})

    def entries(self):
        return self.lager.value("kalender", [])

    def publish(self, plan, links=None):
        """Ersätter dagarna som planen täcker. Andra dagar ligger kvar, i högst två månader."""
        dates = plan_dates(plan)
        oldest = (datetime.now(SWEDEN).date() - timedelta(days=KEEP_DAYS)).isoformat()
        entries = [e for e in self.entries() if e["datum"] >= oldest and e["datum"] not in dates]
        self.lager.set("kalender", in_order([*entries, *plan_entries(plan, links)]))

    def withdraw(self, plan, cooked=()):
        """Tar bort en vecka som familjen har ångrat, utom det som redan är lagat eller ätet. Returnerar datumen som ändrades."""
        entries, eaten = self.entries(), [*self.eaten(None), *cooked]
        days = plan_dates(plan)
        # Måltider från en äldre version saknar plan. De hör till veckan om datumet stämmer.
        gone = [e for e in entries if e["datum"] in days and e.get("plan", plan["id"]) == plan["id"] and e not in eaten]
        if gone:
            self.lager.set("kalender", [e for e in entries if e not in gone])
        return {e["datum"] for e in gone}

    def eaten(self, days=RATE_DAYS):
        """Måltider vars tid har passerat, de senaste två veckorna eller alla."""
        now, times = datetime.now(SWEDEN), self.times()
        oldest = (now.date() - timedelta(days=days)).isoformat() if days else ""
        moment = f"{now:%Y-%m-%d %H:%M}"
        return [e for e in self.entries() if e["datum"] >= oldest and f"{e['datum']} {times[e['maltid']]}" <= moment]

    def upcoming(self):
        """Det som är planerat från och med i dag."""
        today = datetime.now(SWEDEN).date()
        found = [e for e in with_boxes(self.entries()) if e["datum"] >= today.isoformat()]

        def on(day):
            return {e["maltid"]: entry_title(e) for e in found if e["datum"] == day.isoformat()}

        return {
            "idag": on(today), "imorgon": on(today + timedelta(days=1)),
            "vecka": [{"datum": e["datum"], "maltid": _(MEALS[e["maltid"]]), "ratt": entry_title(e),
                       "minuter": 0 if e.get("lada") else e["ratt"]["minuter"], "recept": e.get("lank")} for e in found],
        }

    def ics(self, use_links=True):
        """use_links är falskt när Mealie är frånkopplat. Då visas recepten i stället för länkarna."""
        saved = self.lager.get("kalender")[1]
        stamp = (saved or datetime.now(timezone.utc)).strftime("%Y%m%dT%H%M%SZ")
        times = self.times()
        lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Matbeställning//SV", "CALSCALE:GREGORIAN",
                 f"X-WR-CALNAME:{_('Mat')}", "REFRESH-INTERVAL;VALUE=DURATION:PT1H", "X-PUBLISHED-TTL:PT1H"]
        for entry in with_boxes(self.entries()):
            dish, link = entry["ratt"], entry.get("lank") if use_links else None
            hour, minute = map(int, times[entry["maltid"]].split(":"))
            local = datetime.combine(date.fromisoformat(entry["datum"]), datetime.min.time(), SWEDEN)
            begins = local.replace(hour=hour, minute=minute).astimezone(timezone.utc)
            if link:
                recipe = [_("Recept i Mealie: {url}", url=link)]
            else:  # Utan Mealie får receptet plats i själva inlägget.
                recipe = [*(f"- {i['mangdtext']} {i['vara']}" for i in dish["ingredienser"]), "",
                          *(f"{n}. {step}" for n, step in enumerate(dish["steg"], 1))]
            if dish.get("kalla"):
                recipe += ["", _("Från {site}: {url}", site=dish["kalla"]["sajt"], url=dish["kalla"]["url"])]
            about = _("{minutes} min, {count} portioner", minutes=dish["minuter"], count=dish["portioner"])
            if dish.get("matlador"):
                about += _(", varav {count} till matlådor", count=dish["matlador"])
            text = "\n".join([about, "", *recipe])
            if entry.get("lada"):
                text, link = _("Matlåda från dagen före."), None
            lines += ["BEGIN:VEVENT", f"UID:{entry['datum']}-{entry['maltid']}@matbestallning", f"DTSTAMP:{stamp}",
                      f"DTSTART:{begins:%Y%m%dT%H%M%SZ}", f"DTEND:{begins + timedelta(hours=1):%Y%m%dT%H%M%SZ}",
                      f"SUMMARY:{_escape(_(MEALS[entry['maltid']]) + ': ' + entry_title(entry))}",
                      f"DESCRIPTION:{_escape(text)}", "TRANSP:TRANSPARENT",
                      *([f"URL:{link}"] if link else []), "END:VEVENT"]
        lines.append("END:VCALENDAR")
        return "".join(_fold(line) for line in lines)


def _escape(text):
    text = re.sub(r"[\x00-\x09\x0b-\x1f\x7f]", " ", text)
    return text.replace("\\", "\\\\").replace(";", r"\;").replace(",", r"\,").replace("\n", r"\n")


def _fold(line):
    """Rader i en kalenderfil får vara högst 75 byte, och ett tecken får inte delas."""
    parts, current, size = [], "", 0
    for char in line:
        width = len(char.encode())
        if size + width > 74:
            parts.append(current)
            current, size = "", 0
        current += char
        size += width
    return "\r\n ".join([*parts, current]) + "\r\n"
