"""Det som sidorna delar: mallarna, uppstartsguiden och kraven på behörighet."""

import hashlib
import re
from datetime import date, datetime, timedelta
from pathlib import Path

from fastapi import Depends, HTTPException, Request
from fastapi.responses import RedirectResponse
from fastapi.templating import Jinja2Templates
from markupsafe import Markup

from .. import inkop, installningar, prej, sprak
from ..ai import PROVIDERS
from ..konton import PLANNERS, ROLES
from ..lander import LANDER, of
from ..primat import CHAINS
from ..sprak import _
from ..tid import SWEDEN

HERE = Path(__file__).parent.parent
STATIC = HERE / "static"
# Uppstartsguiden går igenom de vanliga sidorna i tur och ordning: mall, adress och rubrik.
SETUP = [("nycklar.html", "/nycklar", "Nycklar"), ("ai.html", "/ai", "AI"),
         ("installningar.html", "/installningar", "Familjen"), ("butik.html", "/butik", "Butik"),
         ("kopplingar.html", "/kopplingar", "Kopplingar"), ("anvandare.html", "/anvandare", "Användare")]


MONTHS = ("jan", "feb", "mars", "apr", "maj", "juni", "juli", "aug", "sep", "okt", "nov", "dec")


def go(path):
    return RedirectResponse(path, status_code=303)


def require_admin(request: Request):
    if not request.state.user or request.state.user["roll"] != "admin":
        raise HTTPException(403)


def require_planner(request: Request):
    if not request.state.user or request.state.user["roll"] not in PLANNERS:
        raise HTTPException(403)


ADMIN = [Depends(require_admin)]  # Kopplingar, nycklar, AI och uppstartsguiden, som går igenom dem.
PLANNER = [Depends(require_planner)]  # Allt annat som en familjemedlem inte får.


def begin(job, *args):
    """Startar ett arbete i bakgrunden. Pågår något annat får den som tryckte veta det."""
    if not job.start(*args):
        raise HTTPException(409)


def amount(text):
    """Ett tal som "200" eller "2,5", eller None om fältet är tomt."""
    text = text.replace(" ", "").replace("\u00a0", "").replace(",", ".")
    if not text:
        return None
    if not re.fullmatch(r"\d{1,6}(\.\d{1,3})?", text):
        raise HTTPException(422)
    return float(text)


# Så skrivs priser och datum i mallarna.

def kronor(value):
    text = f"{value:.2f}".removesuffix(".00")
    return (text.replace(".", ":") if sprak.current() == "sv" else sprak.number(text)) + " kr"


def field(value):
    """Mängden i ett formulär. Små mängder behåller decimalerna, annars sparas en halv citron som 0 och försvinner."""
    text = f"{value or 0:.0f}" if (value or 0) >= 100 else f"{value or 0:.3f}".rstrip("0").rstrip(".")
    return "" if text == "0" else sprak.number(text)


def date_text(value):
    moment = datetime.fromisoformat(value.replace("Z", "+00:00")) if isinstance(value, str) else value
    moment = moment.astimezone(SWEDEN)
    return f"{moment.day}/{moment.month}"


def last_day(value):
    """Sista dagen ett erbjudande gäller. Danska slutar vid midnatt, och då är det dagen före som räknas."""
    moment = datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(SWEDEN)
    return date_text(moment - timedelta(minutes=1) if (moment.hour, moment.minute) == (0, 0) else moment)


def rounded(value):
    return f"{int(value + 0.5)} kr"  # round() ger 54 för 54,50.


def day_text(value):
    """Ett datum som 2026-12-31, med året bara när det inte är i år."""
    day = date.fromisoformat(value)
    return f"{day.day}/{day.month}" + (f" {day.year}" if day.year != datetime.now(SWEDEN).year else "")


def month_text(value):
    year, month = value.split("-")
    return f"{_(MONTHS[int(month) - 1])} {year}"


def time_text(value):
    return _("{date} kl. {time}", date=date_text(value), time=f"{value.astimezone(SWEDEN):%H:%M}")


def days_text(days):
    return {0: _("i kväll"), 1: _("i morgon")}.get(days) or _("om {count} dagar", count=days)


def icon(name):
    return Markup('<svg class="ikon" aria-hidden="true"><use href="/static/ikoner.svg#{}"></use></svg>').format(name)


def static_version():
    """Ändras när en fil i static ändras, så att webbläsaren inte visar en gammal layout efter en uppdatering."""
    return hashlib.sha256(b"".join(f.read_bytes() for f in sorted(STATIC.iterdir()))).hexdigest()[:10]


# Texterna som skripten i static visar.
SCRIPT_TEXTS = ("Visa det nya", "Klart.", "Listan har ändrats.", "Välj minst en dag.", "1 dag vald.", "{count} dagar valda.",
                "Det gick inte att spara. Kontrollera anslutningen och försök igen.",
                "Högst {max} dagar åt gången, ni har valt {count}.",
                "Kopierat. Klistra in i en anteckning och slå på kryssrutor där, så blir varje rad en ruta.",
                "Hittade ingen streckkod. Prova närmare och i bra ljus.", "Det gick inte att öppna kameran.",
                "Det finns inget kvar att köpa.", "Det gick inte att kopiera. Markera texten och kopiera den själv.")


class Sida:
    """Visar en sida: page(request, "mall.html", 422, namn=värde)."""

    def __init__(self, t):
        self.t = t
        self.templates = Jinja2Templates(directory=HERE / "templates")
        self.templates.env.filters.update(
            kronor=kronor, datum=date_text, datum_sist=last_day, tid=time_text, om_dagar=days_text, behov=inkop.need_text,
            rad=inkop.item_text, ungefar=rounded, dag=day_text, manad=month_text,
            varning=inkop.warnings_text, decimal=sprak.number, falt=field, _t=_)
        self.templates.env.globals.update(
            _=_, LANG=sprak.current, LANGUAGES=sprak.LANGUAGES, JS=lambda: {text: _(text) for text in SCRIPT_TEXTS},
            CHAINS=CHAINS, SHOPS=CHAINS | prej.CHAINS | prej.OFFERS_ONLY, LANDER=LANDER, land_of=of,
            EQUIPMENT=installningar.EQUIPMENT, ALLERGENS=installningar.ALLERGENS, MEALS=installningar.MEALS, ROLES=ROLES,
            PROVIDERS=PROVIDERS, ikon=icon, STATIC=static_version())

    def __call__(self, request, template, status_code=200, **context):
        user = request.state.user
        is_admin = bool(user and user["roll"] == "admin")
        guide = self.in_guide(request)
        context |= {"user": user, "is_admin": is_admin, "can_plan": bool(user and user["roll"] in PLANNERS),
                    "job": self.t.job, "setup_active": guide}
        step = next((n for n, (name, _path, _title) in enumerate(SETUP) if name == template), None)
        if guide and step is not None:
            context["setup"] = {"number": step + 1, "steps": SETUP,
                                "back": SETUP[step - 1][1] if step else None,
                                "next": SETUP[step + 1][1] if step + 1 < len(SETUP) else None}
        return self.templates.TemplateResponse(request, template, context, status_code=status_code)

    def setup_active(self):
        return bool(self.t.lager.value("uppstart"))

    def in_guide(self, request):
        """Bara administratören följer guiden."""
        user = request.state.user
        return bool(user and user["roll"] == "admin" and self.setup_active())

    def after(self, request, path):
        """Nästa sida när något har sparats: nästa steg i guiden, annars veckan."""
        paths = [address for _name, address, _title in SETUP]
        return go(paths[paths.index(path) + 1] if self.in_guide(request) else "/")
