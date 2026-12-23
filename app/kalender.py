"""Den godkända maten per datum, som kalenderfil och som JSON för Home Assistant."""

import re
import secrets
from datetime import date, datetime, timedelta, timezone

from .installningar import MEALS
from .tid import SWEDEN

TIMES = {"frukost": "07:30", "lunch": "12:00", "middag": "17:30"}
KEEP_DAYS = 60
RATE_DAYS = 14


def plan_days(plan):
    # Hela veckan räknas, även dagar vars rätter har valts bort. Äldre planer saknar "dagar".
    return plan.get("dagar") or max(int(dish["plats"].split("-")[0]) for dish in plan["ratter"])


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
            raise KalenderFel("Skriv tiderna som 17:30.")
        self.lager.set("maltidstider", {meal: times[meal] for meal in MEALS})

    def entries(self):
        return self.lager.value("kalender", [])

    def publish(self, plan, links=None):
        """Ersätter dagarna som planen täcker. Tidigare veckor ligger kvar i två månader.

        links är receptens adresser per plats.
        """
        start, days = date.fromisoformat(plan["start"]), plan_days(plan)
        first, last = start.isoformat(), (start + timedelta(days=days - 1)).isoformat()
        oldest = (datetime.now(SWEDEN).date() - timedelta(days=KEEP_DAYS)).isoformat()
        entries = [e for e in self.entries() if e["datum"] >= oldest and not first <= e["datum"] <= last]
        for dish in plan["ratter"]:
            day, meal = dish["plats"].split("-")
            when = start + timedelta(days=int(day) - 1)
            entries.append({"datum": when.isoformat(), "maltid": meal, "ratt": dish,
                            "lank": (links or {}).get(dish["plats"]), "plan": plan.get("id")})
        order = list(MEALS)
        entries.sort(key=lambda e: (e["datum"], order.index(e["maltid"])))
        self.lager.set("kalender", entries)

    def withdraw(self, plan):
        """Tar bort en vecka som familjen har ångrat, utom det som redan är ätet. Returnerar datumen som ändrades."""
        entries, eaten = self.entries(), self.eaten(None)
        start = date.fromisoformat(plan["start"])
        days = {(start + timedelta(days=n)).isoformat() for n in range(plan_days(plan))}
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
        found = [e for e in self.entries() if e["datum"] >= today.isoformat()]

        def on(day):
            return {e["maltid"]: e["ratt"]["titel"] for e in found if e["datum"] == day.isoformat()}

        return {
            "idag": on(today), "imorgon": on(today + timedelta(days=1)),
            "vecka": [{"datum": e["datum"], "maltid": MEALS[e["maltid"]], "ratt": e["ratt"]["titel"],
                       "minuter": e["ratt"]["minuter"], "recept": e.get("lank")} for e in found],
        }

    def ics(self, use_links=True):
        """use_links är falskt när Mealie är frånkopplat. Då visas recepten i stället för länkarna."""
        _, saved = self.lager.get("kalender")
        stamp = (saved or datetime.now(timezone.utc)).strftime("%Y%m%dT%H%M%SZ")
        times = self.times()
        lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Matbeställning//SV", "CALSCALE:GREGORIAN",
                 "X-WR-CALNAME:Mat", "REFRESH-INTERVAL;VALUE=DURATION:PT1H", "X-PUBLISHED-TTL:PT1H"]
        for entry in self.entries():
            dish, link = entry["ratt"], entry.get("lank") if use_links else None
            hour, minute = map(int, times[entry["maltid"]].split(":"))
            local = datetime.combine(date.fromisoformat(entry["datum"]), datetime.min.time(), SWEDEN)
            begins = local.replace(hour=hour, minute=minute).astimezone(timezone.utc)
            if link:
                recipe = [f"Recept i Mealie: {link}"]
            else:  # Utan Mealie får receptet plats i själva inlägget.
                recipe = [*(f"- {i['mangdtext']} {i['vara']}" for i in dish["ingredienser"]), "",
                          *(f"{n}. {step}" for n, step in enumerate(dish["steg"], 1))]
            if dish.get("kalla"):
                recipe += ["", f"Från {dish['kalla']['sajt']}: {dish['kalla']['url']}"]
            text = "\n".join([f"{dish['minuter']} min, {dish['portioner']} portioner"
                              + (f", varav {dish['matlador']} till matlådor" if dish.get("matlador") else ""), "", *recipe])
            lines += ["BEGIN:VEVENT", f"UID:{entry['datum']}-{entry['maltid']}@matbestallning", f"DTSTAMP:{stamp}",
                      f"DTSTART:{begins:%Y%m%dT%H%M%SZ}", f"DTEND:{begins + timedelta(hours=1):%Y%m%dT%H%M%SZ}",
                      f"SUMMARY:{_escape(MEALS[entry['maltid']] + ': ' + dish['titel'])}",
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
