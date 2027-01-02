"""Det som är gemensamt för tjänsterna som priserna kommer från."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import timedelta


class PrisFel(Exception):
    """Fel med en text som kan visas för användaren."""

    wait = 0  # Sekunder att vänta innan samma anrop går att göra igen, om tjänsten bara vill att det går långsammare.


@dataclass(frozen=True)
class Regler:
    """Hur kvoten räknas och hur länge det som är hämtat duger. Primat räknar rader och Prej räknar anrop."""

    name: str
    quota: int  # Gratis per dygn hos Primat och per vecka hos Prej. Börjar om vid midnatt UTC.
    reserve: int  # Lämnas kvar till familjen när priser hämtas i förväg.
    least: int  # Minsta utrymme per kväll när dagarna till en komplett prislista räknas ut.
    together: int  # Så många sökord hämtas åt gången.
    offers_guess: int  # Antal erbjudanden i en butik som inte är hämtad än.
    refresh_after: timedelta  # Så gamla priser förnyas i förväg.
    price_max_age: timedelta  # Äldre priser förnyas innan de används.
    no_hits_max_age: timedelta  # Sedan provas en sökning utan träffar igen.
    cost: Callable[[int, int, int], int]  # Kostnaden för (sökord, kända varor, erbjudanden).
