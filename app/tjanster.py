"""Det som alla sidor delar: databasen, kopplingarna till andra tjänster och arbetet i bakgrunden."""

import os

import httpx

from . import installningar, lander, sprak
from .ai import Ai
from .forhand import Forhand
from .homeassistant import HomeAssistant, Notiser
from .jobb import Jobb
from .kalender import Kalender
from .konton import Konton
from .lager import Lager
from .matlador import Matlador
from .mealie import Mealie
from .nycklar import Nycklar
from .prej import Prej
from .primat import Primat
from .prisdata import Prisdata
from .recept import Receptsajter
from .skafferi import Skafferi
from .varukoll import PAUSE, Varukoll
from .veckan import Veckan


class Tjanster:
    """Testerna skickar in låtsasversioner av det som annars går ut på nätet."""

    def __init__(self, lager=None, primat=None, ai=None, http=None, mealie=None, off_pause=PAUSE, primat_pause=1.5,
                 sites=None, prej=None, homeassistant=None, notices=None):
        self.lager = lager = lager or Lager(os.environ.get("DATABAS", "data/matapp.db"))
        self.keys = Nycklar(lager)
        self.primat = primat or Primat(lambda: self.keys.get("PRIMAT_API_KEY"))
        self.prej = prej or Prej(lambda: self.keys.get("PREJ_API_KEY"), lager)
        self.ai = ai or Ai(lager)
        self.sites = sites or Receptsajter(lager)
        self.mealie = mealie or Mealie(lager, os.environ.get("MEALIE_URL", ""), os.environ.get("MEALIE_TOKEN", ""))
        self.homeassistant = homeassistant or HomeAssistant(lager)
        self.notices = notices or Notiser(lager)
        self.labels = Varukoll(lager, http or httpx.Client(), off_pause)
        self.prices = Prisdata(lager, self.source)
        self.prefetch = Forhand(lager, self.source, self.prices, primat_pause)
        self.accounts, self.calendar, self.pantry = Konton(lager), Kalender(lager), Skafferi(lager)
        self.boxes = Matlador(lager)
        self.job = Jobb()
        self.week = Veckan(self)
        sprak.use(lager.value(sprak.KEY, "sv"))

    def source(self, store_key):
        """Tjänsten som butikens priser kommer från."""
        return self.prej if lander.of(store_key) == "dk" else self.primat

    def prices_ready(self):
        """Om det finns en nyckel till priserna för butiken, eller till någon av dem innan butiken är vald."""
        store = self.store()
        return bool(self.source(store["key"]).key if store else self.primat.key or self.prej.key)

    def country(self):
        return lander.of((self.store() or {}).get("key"))

    def family(self):
        """Familjens inställningar, eller None innan de är ifyllda."""
        return installningar.load(self.lager)

    def store(self):
        """Butiken som familjen har valt, eller None."""
        return self.lager.value("butik")
