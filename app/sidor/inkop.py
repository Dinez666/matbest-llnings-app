"""Inköpslistan och sidan för att beställa på nätet."""

import threading

from fastapi import Form, HTTPException, Request
from fastapi.responses import JSONResponse

from .. import inkop, installningar
from ..homeassistant import HomeAssistantFel
from ..lander import of
from ..prisdata import Varusok
from ..skafferi import compare, identify, today
from ..sprak import _
from .gemensamt import amount, go
from .listor import saved_lists


def routes(app, t, page):
    lager, pantry = t.lager, t.pantry
    ticking = threading.RLock()  # En bock i taget, så att ett snabbt ångrat tryck ser köpet som det ska ta bort.

    def get_item(item_id):
        item = next((i for i in lager.shopping() if i["id"] == item_id), None)
        if not item:
            raise HTTPException(404)
        return item

    def list_store():
        """Butiken som listan gäller, även om familjen har bytt butik sedan dess."""
        return lager.value("inkopsinfo", {}).get("nyckel") or (t.store() or {}).get("key")

    def allergens():
        return (t.family() or installningar.DEFAULTS)["allergens"]

    # Visa listan

    def shopping_page(request, template, view, **context):
        """view får listans varor, märkta enligt allergierna som gäller nu, och ger det som mallen behöver."""
        settings, items = t.family() or installningar.DEFAULTS, lager.shopping()
        version = inkop.version(items)
        return page(request, template, version=version, info=lager.value("inkopsinfo", {}),
                    allergies=bool(settings["allergens"] or settings["other_allergies"]),
                    home_assistant=t.homeassistant.ready, lists=saved_lists(lager),
                    **view(t.labels.mark(items, settings)), **context)

    def list_page(request, **context):
        plan, info, store = t.week.plan(), lager.value("inkopsinfo", {}), t.store()
        approved = plan and plan["godkand"] and info.get("plan") == plan["id"]
        # Listan går att göra om så länge veckan gäller, men i ett annat land heter varorna något annat.
        again = bool(approved and store and of(store["key"]) == of(info.get("nyckel")))

        def view(items):
            buy = [i for i in items if not i.get("pantry")]
            inkop.note_last_price(buy, lager.last_prices())
            waiting = [i for i in buy if not i["manual"] and not i["done"] and not i.get("searched")]
            return {"buy": buy, "ask": [i for i in items if i.get("pantry") and not i.get("home")],
                    "home": [i for i in items if i.get("home")], "total": inkop.total(buy),
                    "stopped": [i for i in items if i["stops"]],
                    "linked": any(i.get("products") and i["products"][0].get("link") for i in buy),
                    "changed": bool(plan and not plan["godkand"]), "waiting": len(waiting) if again else 0,
                    "moved": store["name"] if again and info.get("nyckel") not in (None, store["key"]) else None}

        return shopping_page(request, "inkop.html", view, rests=[rest["namn"] for rest in pantry.rests().values()], **context)

    @app.get("/inkop")
    def show_shopping(request: Request):
        return list_page(request)

    @app.post("/inkop/homeassistant")
    def send_to_home_assistant(request: Request):
        items = t.labels.mark(lager.shopping(), t.family() or installningar.DEFAULTS)
        if not t.homeassistant.ready or any(i["stops"] for i in items):
            raise HTTPException(422)
        try:
            count = t.homeassistant.send([i for i in items if not i.get("pantry")])
        except HomeAssistantFel as error:
            return list_page(request, error=str(error))
        return list_page(request, notice=_("Skickat till Home Assistant. Varor kvar att köpa: {count}.", count=count))

    @app.get("/bestall")
    def order_online(request: Request):
        def view(items):
            buy = [i for i in items if not i.get("pantry")]
            linked = [i for i in buy if i.get("products") and i["products"][0].get("link")]
            return {"items": linked, "others": [i for i in buy if i not in linked]}

        return shopping_page(request, "bestall.html", view)

    @app.get("/inkop/klara")
    def shopping_state():
        items = lager.shopping()
        return JSONResponse({"version": inkop.version(items), "klara": {str(i["id"]): i["done"] for i in items}})

    # Ändra listan

    @app.post("/inkop/lagg-till")
    def add_item(vara: str = Form("")):
        name = " ".join(vara.split())[:80]
        if name:
            lager.add_shopping(name)
        return go("/inkop")

    @app.post("/inkop/{item_id}/ta-bort")
    def remove_item(item_id: int):
        lager.remove_shopping(item_id)
        return go("/inkop")

    def check(item_id, done, name):
        """Bockar av varan, eller ångrar det. Basvaror följer med till skafferiet. Returnerar om bocken ändrades."""
        with ticking:
            if not lager.check_shopping(item_id, done, name):
                return False
            item = get_item(item_id)
            product, staple = next(iter(item.get("products") or []), {}), item.get("staple")
            key, size = identify(item["name"])[0], (product.get("size") or 0) * product.get("count", 0)
            if done:
                # Det som ändras sparas på varan, för den kan ha bytts innan någon ångrar bocken.
                bought = product.get("price") and lager.add_purchase(
                    today().isoformat(), product["name"], product["price"],
                    lager.value("inkopsinfo", {}).get("butik") or "", key, size, item.get("unit"))
                stocked = pantry.bought(item["name"], size, item["unit"]) if staple else None
                lager.update_shopping(item_id, {"purchase": bought, "stocked": stocked})
            else:
                lager.remove_purchase(item.get("purchase"))
                if staple:
                    # Det som bockades av i en äldre version saknar stocked.
                    old = {"nyckel": key, "mangd": size, "enhet": item["unit"]} if size else {"nyckel": key, "fore": None}
                    pantry.take_back(item.get("stocked", old))
            if not staple and not item["manual"]:
                item["got"] = inkop.ticked(item) if done else 0
                lager.update_shopping(item_id, {"got": item["got"]})
                pantry.note_rest(item, inkop.left_over(item))
            return True

    @app.post("/inkop/alla-klara")
    def check_all(request: Request, vara: list[int] = Form([]), klar: int = Form(0)):
        """Gäller bara varorna som syntes på sidan, inte det som någon annan just har lagt till."""
        changed = [i["id"] for i in lager.shopping() if i["id"] in vara and not i.get("pantry")
                   and check(i["id"], bool(klar), request.state.user["namn"])]
        if not klar:
            return go("/inkop")
        return list_page(request, notice=_("Allt är avbockat."), undo=changed)

    @app.post("/inkop/{item_id}/klar")
    def check_item(request: Request, item_id: int, klar: int = Form(0), fran: str = Form("")):
        check(get_item(item_id)["id"], bool(klar), request.state.user["namn"])
        return go("/bestall" if fran == "bestall" else "/inkop")

    @app.post("/inkop/{item_id}/hemma")
    def answer_pantry(item_id: int, finns: int = Form(0), mangd: str = Form("")):
        """Basvaran finns hemma, är slut eller finns till en viss mängd. Bara det som saknas köps."""
        item, store_key, measured = get_item(item_id), list_store(), amount(mangd)
        if item["manual"] or not (item.get("staple") or item["pantry"]) or item["done"]:
            raise HTTPException(422)
        key = identify(item["name"])[0]
        if measured is not None:
            pantry.set_amount(item["name"], measured, item["unit"])
            # Spaghetti och penne delar på samma pasta.
            left = measured - sum(i["need"] for i in lager.shopping()
                                  if i["id"] != item_id and i.get("home") and identify(i["name"])[0] == key)
        elif finns:
            pantry.set_home(item["name"])
            left = None
        else:
            pantry.remove(key)
            left = 0
        minimum = pantry.minimum().get(key)
        if minimum and not item["dishes"]:  # Ingen rätt behöver varan, så bara den lägsta mängden avgör. Se restock nedan.
            item |= {"need": minimum["mangd"], "have": left, "home": True, "missing": 0}
        else:
            compare(item, left)
        if not item["home"]:
            item["staple"] = True
            if store_key:
                search = Varusok(lager, t.source(store_key), store_key)
                inkop.find_products(item, t.family() or installningar.DEFAULTS, search,
                                    lager.value("varuval", {}).get(store_key, {}))
                search.save()
                t.labels.check_now(item, allergens())
        if inkop.apart(item):  # Svaret gäller allt som finns hemma, även det som redan är köpt till veckan.
            pantry.spare([(item["name"], -inkop.apart(item))])
        lager.update_shopping(item_id, {"pantry": item["home"], "staple": True, "home": item["home"], "have": item["have"],
                                        "need": item["need"], "missing": item["missing"], "always": 0, "apart": 0,
                                        "products": item.get("products", []), "searched": item.get("searched", False)})
        t.week.restock()  # Det som alltid ska finnas hemma köps utöver veckans behov.
        return go("/inkop")

    @app.post("/inkop/{item_id}/extra")
    def toggle_stock(item_id: int):
        """Växlar mellan veckans behov och att köpa extra på kampanjen."""
        item = get_item(item_id)
        first, *others = item.get("products") or [{}]
        if not first.get("stock") or item["done"]:
            raise HTTPException(422)
        swapped = {**first, **first["stock"], "stock": {"count": first["count"], "price": first["price"]}}
        lager.update_shopping(item_id, {"products": [swapped, *others]})
        return go("/inkop")

    @app.post("/inkop/{item_id}/byt")
    def swap_product(item_id: int, produkt: str = Form("")):
        with ticking:
            item = get_item(item_id)
            if not any(p["id"] == produkt for p in item.get("products", [])):
                raise HTTPException(404)
            item["products"] = sorted(item["products"], key=lambda p: p["id"] != produkt)
            # Är varan redan avbockad var det den nya som köptes, så kostnaden och skafferiet görs om.
            if item["done"]:
                check(item_id, False, None)
            lager.update_shopping(item_id, {"products": item["products"]})
            if item["done"]:
                check(item_id, True, item["done_by"])
        t.labels.check_now(item, allergens())
        choices = lager.value("varuval", {})
        choices.setdefault(list_store(), {})[item["name"].lower()] = produkt
        lager.set("varuval", choices)
        return go("/inkop")
