"""Vad maten kostar per månad, räknat på det som har bockats av."""

from datetime import date

from fastapi import Form, HTTPException, Request

from ..skafferi import identify, today
from .gemensamt import amount, go

MONTHS = 12


def back(month):
    return go(f"/kostnad?manad={month}" if month.replace("-", "").isdigit() else "/kostnad")


def routes(app, t, page):
    lager = t.lager

    @app.get("/kostnad")
    def show_costs(request: Request, manad: str = ""):
        totals, purchases = {}, lager.purchases()
        for row in purchases:
            totals[row["datum"][:7]] = totals.get(row["datum"][:7], 0) + row["pris"]
        current = today().isoformat()[:7]
        totals.setdefault(current, 0)
        months = sorted(totals.items(), reverse=True)[:MONTHS]
        chosen = manad if manad in totals else current
        return page(request, "kostnad.html", months=months, most=max(totals.values()) or 1, chosen=chosen,
                    total=totals[chosen], rows=[row for row in purchases if row["datum"].startswith(chosen)],
                    today=today(), waste=[row for row in lager.waste() if row["datum"].startswith(chosen)])

    @app.get("/kostnad/vara")
    def price_history(request: Request, nyckel: str = ""):
        rows = [row for row in lager.purchases() if nyckel and row["nyckel"] == nyckel]
        if not rows:
            raise HTTPException(404)
        return page(request, "prishistorik.html", rows=rows, name=identify(nyckel)[1])

    @app.post("/kostnad/slangt/{waste_id}/ta-bort")
    def remove_waste(waste_id: int, manad: str = Form("")):
        lager.remove_waste(waste_id)
        return back(manad)

    @app.post("/kostnad")
    def add_cost(vara: str = Form(""), pris: str = Form(""), datum: date = Form()):
        name, price = " ".join(vara.split())[:80], amount(pris)
        if not name or not price or datum > today():
            raise HTTPException(422)
        lager.add_purchase(datum.isoformat(), name, price, key=identify(name)[0])
        return go(f"/kostnad?manad={datum.isoformat()[:7]}")

    @app.post("/kostnad/{purchase_id}/ta-bort")
    def remove_cost(purchase_id: str, manad: str = Form("")):
        lager.remove_purchase(purchase_id)
        return back(manad)
