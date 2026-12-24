"""Länderna som appen har butiker i. Landet följer av den valda butiken."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Land:
    name: str
    language: str  # Språket som butikens varor är skrivna på.
    family: str  # "Du planerar mat för en ... familj".
    shop: str  # "... i en ... matbutik".
    examples: tuple[str, str, str]
    lactose_free: str


LANDER = {
    "se": Land("Sverige", "sv", "svensk", "svensk", ("gul lök", "krossade tomater", "nötfärs"), "laktosfri grädde"),
    "dk": Land("Danmark", "da", "dansk", "dansk", ("løg", "hakkede tomater", "hakket oksekød"), "laktosefri fløde"),
}


def of(store_key):
    """Danska butiker har nycklar som dk:netto. Svenska börjar med kedjan, som willys:1001."""
    prefix = (store_key or "").split(":")[0]
    return prefix if prefix in LANDER else "se"
