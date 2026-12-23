"""Butikens erbjudanden och prislistan."""

from fastapi import Request

from .. import butiker
from ..prisdata import current
from .gemensamt import ADMIN, go


def routes(app, t, page):
    @app.get("/erbjudanden")
    def show_offers(request: Request):
        store = t.store()
        if not store:
            return go("/")
        rows, fetched, error = t.prices.offers(store["key"])
        groups = butiker.group_offers(current(rows))
        return page(request, "erbjudanden.html", store=store, groups=groups, fetched=fetched, error=error,
                    total=sum(map(len, groups.values())), rows=len(rows or []),
                    prices=t.prefetch.status(t.calendar.entries()))

    @app.post("/erbjudanden/hamta", dependencies=ADMIN)
    def fetch_offers():
        store = t.store()
        if store:
            t.prices.offers(store["key"], force=True)
        return go("/erbjudanden")

    @app.post("/erbjudanden/i-forvag", dependencies=ADMIN)
    def fetch_ahead():
        if t.store():
            t.job.start("Hämtar priser", t.prefetch.run, t.job.progress)
        return go("/erbjudanden")
