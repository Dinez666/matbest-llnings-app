"""Språket som appen visas på. Den svenska texten är nyckeln, och översättningarna ligger i mappen oversattningar.

Språket gäller hela familjen, så att recepten, inköpslistan och det som sker i bakgrunden hänger ihop.
Saknas en översättning visas den svenska texten.
"""

import json
from pathlib import Path

from markupsafe import Markup

LANGUAGES = {"sv": "Svenska", "da": "Dansk", "nb": "Norsk", "fi": "Suomi", "is": "Íslenska", "en": "English"}
KEY = "sprak"
FOLDER = Path(__file__).parent / "oversattningar"
TEXTS = {code: json.loads((FOLDER / f"{code}.json").read_text("utf-8")) for code in LANGUAGES if code != "sv"}
_current = "sv"


def use(code):
    global _current
    _current = code if code in LANGUAGES else "sv"


def current():
    return _current


def _(text, **values):
    """Texten på det valda språket. Om ett värde är Markup blir resultatet det också, och resten skyddas."""
    text = TEXTS.get(_current, {}).get(text, text)
    if any(isinstance(value, Markup) for value in values.values()):
        return Markup(text).format(**values)
    return text.format(**values) if values else text


def preferred(header):
    """Det första språket i webbläsarens Accept-Language som appen har."""
    for part in (header or "").split(","):
        code = part.split(";")[0].strip().lower().split("-")[0]
        code = "nb" if code in ("no", "nn") else code
        if code in LANGUAGES:
            return code
    return "sv"


def number(text):
    """Decimaltecknet är komma på alla språk utom engelska."""
    return text if _current == "en" else text.replace(".", ",")
