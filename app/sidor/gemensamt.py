"""Det som sidorna delar: mallarna, uppstartsguiden och kravet på administratör."""

import hashlib
import re
from datetime import datetime
from pathlib import Path

from fastapi import Depends, HTTPException, Request
from fastapi.responses import RedirectResponse
from fastapi.templating import Jinja2Templates
from markupsafe import Markup

from .. import inkop, installningar
from ..ai import PROVIDERS
from ..konton import ROLES
from ..primat import CHAINS
from ..tid import SWEDEN

HERE = Path(__file__).parent.parent
STATIC = HERE / "static"
# Uppstartsguiden går igenom de vanliga sidorna i tur och ordning: mall, adress och rubrik.
SETUP = [("nycklar.html", "/nycklar", "Nycklar"), ("ai.html", "/ai", "AI"),
         ("installningar.html", "/installningar", "Familjen"), ("butik.html", "/butik", "Butik"),
         ("kopplingar.html", "/kopplingar", "Kopplingar"), ("anvandare.html", "/anvandare", "Användare")]


def go(path):
    return RedirectResponse(path, status_code=303)


def require_admin(request: Request):
    if not request.state.user or request.state.user["roll"] != "admin":
        raise HTTPException(403)


ADMIN = [Depends(require_admin)]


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
    return f"{value:.2f}".replace(".", ":").replace(":00", "") + " kr"


def date_text(value):
    moment = datetime.fromisoformat(value.replace("Z", "+00:00")) if isinstance(value, str) else value
    moment = moment.astimezone(SWEDEN)
    return f"{moment.day}/{moment.month}"


def time_text(value):
    return f"{date_text(value)} kl. {value.astimezone(SWEDEN):%H:%M}"


def days_text(days):
    return {0: "i kväll", 1: "i morgon"}.get(days, f"om {days} dagar")


def icon(name):
    return Markup('<svg class="ikon" aria-hidden="true"><use href="/static/ikoner.svg#{}"></use></svg>').format(name)


def static_version():
    """Ändras när en fil i static ändras, så att webbläsaren inte visar en gammal layout efter en uppdatering."""
    return hashlib.sha256(b"".join(f.read_bytes() for f in sorted(STATIC.iterdir()))).hexdigest()[:10]


class Sida:
    """Visar en sida: page(request, "mall.html", 422, namn=värde)."""

    def __init__(self, t):
        self.t = t
        self.templates = Jinja2Templates(directory=HERE / "templates")
        self.templates.env.filters.update(
            kronor=kronor, datum=date_text, tid=time_text, om_dagar=days_text, behov=inkop.need_text,
            varning=inkop.warnings_text)
        self.templates.env.globals.update(
            CHAINS=CHAINS, EQUIPMENT=installningar.EQUIPMENT, ALLERGENS=installningar.ALLERGENS,
            MEALS=installningar.MEALS, ROLES=ROLES, PROVIDERS=PROVIDERS, ikon=icon, STATIC=static_version())

    def __call__(self, request, template, status_code=200, **context):
        user = request.state.user
        is_admin = bool(user and user["roll"] == "admin")
        guide = is_admin and self.setup_active()
        context |= {"user": user, "is_admin": is_admin, "job": self.t.job, "setup_active": guide}
        step = next((n for n, (name, _, _) in enumerate(SETUP) if name == template), None)
        if guide and step is not None:
            context["setup"] = {"number": step + 1, "steps": SETUP,
                                "back": SETUP[step - 1][1] if step else None,
                                "next": SETUP[step + 1][1] if step + 1 < len(SETUP) else None}
        return self.templates.TemplateResponse(request, template, context, status_code=status_code)

    def setup_active(self):
        return bool(self.t.lager.value("uppstart"))

    def after(self, path):
        """Nästa sida när något har sparats: nästa steg i guiden, annars veckan."""
        paths = [address for _, address, _ in SETUP]
        return go(paths[paths.index(path) + 1] if self.setup_active() else "/")
