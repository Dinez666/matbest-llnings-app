"""Butikens erbjudanden och prislistan."""

from fastapi import Request

from .. import butiker
from ..prisdata import current
from ..sprak import _
from .gemensamt import PLANNER, begin, go


def routes(app, t, page):
    @app.get("/erbjudanden")
    def show_offers(request: Request):
        store = t.store()
        if not store:
            return go("/")
        rows, fetched, error = t.prices.offers(store["key"])
        source = t.source(store["key"])
        groups = butiker.group_offers(current(rows))
        return page(request, "erbjudanden.html", store=store, groups=groups, fetched=fetched, error=error,
                    total=sum(map(len, groups.values())),
                    left=source.rows_left() if t.country() == "dk" else None, cost=source.rules.cost(0, 0, len(rows or [])),
                    prices=t.prefetch.status(t.calendar.entries()))

    @app.post("/erbjudanden/hamta", dependencies=PLANNER)
    def fetch_offers():
        store = t.store()
        if store:
            t.prices.offers(store["key"], force=True)
        return go("/erbjudanden")

    @app.post("/erbjudanden/i-forvag", dependencies=PLANNER)
    def fetch_ahead():
        if t.store():
            begin(t.job, _("Hämtar priser"), t.prefetch.run, t.job.progress)
        return go("/erbjudanden")
