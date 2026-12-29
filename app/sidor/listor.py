"""Sparade listor som läggs till på inköpslistan med ett tryck."""

import uuid

from fastapi import Form, HTTPException, Request

from .gemensamt import go

KEY = "listor"
MAX_LISTS, MAX_ITEMS = 30, 100


def saved_lists(lager):
    return sorted(lager.value(KEY, {}).items(), key=lambda pair: pair[1]["namn"].casefold())


def routes(app, t, page):
    lager = t.lager

    def get(list_id):
        found = lager.value(KEY, {}).get(list_id)
        if not found:
            raise HTTPException(404)
        return found

    @app.get("/listor")
    def show_lists(request: Request):
        return page(request, "listor.html", lists=saved_lists(lager))

    @app.post("/listor")
    def save_list(lista: str = Form(""), namn: str = Form(""), varor: str = Form("")):
        saved, name = lager.value(KEY, {}), " ".join(namn.split())[:40]
        lines = [" ".join(line.split())[:80] for line in varor.splitlines()]
        lines = list(dict.fromkeys(line for line in lines if line))[:MAX_ITEMS]
        if lista:
            get(lista)
        if not name or not lines or (not lista and len(saved) >= MAX_LISTS):
            raise HTTPException(422)
        lager.set(KEY, {**saved, lista or uuid.uuid4().hex: {"namn": name, "varor": lines}})
        return go("/listor")

    @app.post("/listor/{list_id}/ta-bort")
    def remove_list(list_id: str):
        lager.set(KEY, {key: value for key, value in lager.value(KEY, {}).items() if key != list_id})
        return go("/listor")

    @app.post("/listor/{list_id}/handla")
    def add_list(list_id: str):
        """Varor som redan står på listan och inte är köpta läggs inte till en gång till."""
        waiting = {item["name"].casefold() for item in lager.shopping() if not item["done"] and not item.get("home")}
        for name in get(list_id)["varor"]:
            if name.casefold() not in waiting:
                lager.add_shopping(name)
        return go("/inkop")
