"""Skafferiet: det som finns hemma i skafferi, kyl och frys."""

import re
from datetime import date

from fastapi import Form, HTTPException, Request

from .. import hallbarhet, inkop
from ..planering import UNITS
from ..skafferi import COMMON, PLACES, base_key, identify, outdated, rest_key, today
from .gemensamt import amount, go


def day_or_none(text):
    try:
        return date.fromisoformat(text).isoformat() if text else None
    except ValueError:
        raise HTTPException(422) from None


def routes(app, t, page):
    pantry = t.pantry

    def check(place, unit):
        if place not in PLACES or unit not in UNITS:
            raise HTTPException(422)

    @app.get("/skafferi")
    def show_pantry(request: Request):
        rows = pantry.all()
        known = {identify(row["namn"])[0] for row in rows}
        minimum = {key: wanted for key, wanted in pantry.minimum().items() if key not in known}
        return page(request, "skafferi.html", places=[(title, [r for r in rows if r["plats"] == key])
                                                      for key, title in PLACES.items()],
                    soon=pantry.soon(), rests=pantry.rests(), minimum=minimum, today=today().isoformat(), outdated=outdated,
                    UNITS=UNITS, PLACES=PLACES, boxes=t.boxes.all(),
                    common=[n for n in COMMON if identify(n)[0] not in known])

    @app.post("/skafferi")
    def add_to_pantry(vara: list[str] = Form([])):
        for name in vara[:50]:
            name = " ".join(name.split())[:60]
            if name:
                pantry.set_home(name)
        return go("/skafferi")

    @app.get("/skafferi/skanna")
    def scan(request: Request):
        return page(request, "skanna.html")

    @app.get("/skafferi/ny")
    def new_item(request: Request, kod: str = "", rest: str = ""):
        """Formuläret för en vara, ifyllt från streckkoden eller från det som kan ha blivit över."""
        code = re.sub(r"[\s-]", "", kod)
        if code and not re.fullmatch(r"\d{8,14}", code):
            return page(request, "skanna.html", 422, wrong=True)
        found = pantry.rests().get(rest) if rest else t.labels.product(code, t.store()) if code else None
        return page(request, "ny-vara.html", found=found or {}, code=code, rest=rest, UNITS=UNITS, PLACES=PLACES)

    @app.post("/skafferi/ny")
    def save_item(vara: str = Form(""), mangd: str = Form(""), enhet: str = Form("g"), plats: str = Form("skafferi"),
                  datum: str = Form(""), kod: str = Form(""), rest: str = Form("")):
        name, measured, best_before = " ".join(vara.split())[:60], amount(mangd), day_or_none(datum)
        check(plats, enhet)
        if not name or (kod and not re.fullmatch(r"\d{8,14}", kod)):
            raise HTTPException(422)
        guessed, leftover = not best_before and plats != "skafferi", bool(rest) and plats == "kyl"
        if guessed:  # Det som blev över kommer från en öppnad förpackning, eller en hel som kan ha legat i några dagar.
            best_before = hallbarhet.last_day(name, "oppnad" if leftover else plats, today())
        opened = leftover and not pantry.rests().get(rest, {}).get("hel")
        pantry.put(name, measured, enhet, plats, best_before, guessed, today().isoformat() if opened else None)
        if kod:
            t.labels.remember(kod, name, measured, enhet, plats)
        if rest:
            answer_rest(rest)
        return go("/skafferi")

    def answer_rest(rest_id):
        """Det som läggs i kylen eller är slut räcker inte till fler rätter på inköpslistan."""
        rest = pantry.drop_rest(rest_id)
        row = next((i for i in t.lager.shopping() if not i["manual"] and rest_key(i) == rest_id), None)
        if rest and row:
            t.lager.update_shopping(row["id"], {"apart": inkop.apart(row) - rest["mangd"]})

    @app.post("/skafferi/rest")
    def no_rest(rest: str = Form("")):
        answer_rest(rest)
        return go("/skafferi")

    @app.post("/skafferi/mangd")
    def change_item(nyckel: str = Form(""), mangd: str = Form(""), enhet: str = Form(""), plats: str = Form(""),
                    datum: str = Form(""), minst: str = Form("")):
        row, measured = next((r for r in pantry.all() if r["nyckel"] == nyckel), None), amount(mangd)
        place = plats or (row or {}).get("plats", "")
        check(place, enhet)
        if not row:
            raise HTTPException(422)
        if measured == 0:
            pantry.remove_row(nyckel)
        else:
            pantry.edit(nyckel, measured, enhet, place, day_or_none(datum))
        pantry.set_minimum(row["namn"], amount(minst), enhet)
        t.week.restock()
        return go("/skafferi")

    @app.post("/skafferi/alltid")
    def always_at_home(vara: str = Form(""), minst: str = Form(""), enhet: str = Form("")):
        """Lägsta mängden för en vara, även om den är slut just nu. Tomt eller noll tar bort den."""
        name = " ".join(vara.split())[:60]
        if not name or enhet not in UNITS:
            raise HTTPException(422)
        pantry.set_minimum(name, amount(minst), enhet)
        t.week.restock()
        return go("/skafferi")

    @app.post("/skafferi/gor")
    def handle_item(nyckel: str = Form(""), gor: str = Form("")):
        if gor not in ("oppna", "frys", "tina") or not pantry.handle(nyckel, gor):
            raise HTTPException(422)
        return go("/skafferi")

    @app.post("/skafferi/slangt")
    def throw_item(nyckel: str = Form("")):
        """Varan är slut hemma och hamnar bland det som har slängts, med priset från det senaste köpet."""
        row = next((r for r in pantry.all() if r["nyckel"] == nyckel), None)
        if not row:
            raise HTTPException(422)
        last = t.lager.last_prices().get((base_key(nyckel), row["enhet"]))
        price = last["pris"] / last["mangd"] * row["mangd"] if last and row["mangd"] else None
        t.lager.add_waste(today().isoformat(), row["namn"], row["mangd"], row["enhet"], price)
        pantry.remove_row(nyckel)
        t.week.restock()
        return go("/skafferi")

    @app.post("/skafferi/slut")
    def pantry_empty(nyckel: str = Form("")):
        pantry.remove_row(nyckel)
        t.week.restock()
        return go("/skafferi")
