"""Kalendern, Home Assistant och Mealie."""

from fastapi import Form, HTTPException, Request
from fastapi.responses import JSONResponse, Response

from ..homeassistant import HomeAssistantFel
from ..kalender import KalenderFel
from ..mealie import MealieFel
from ..sprak import _
from .gemensamt import ADMIN, begin, go

CALENDAR_PATH = "/kalender/"  # Öppen för kalenderprogram, men adressen innehåller en hemlig nyckel.


def routes(app, t, page):
    calendar, mealie, home, notices = t.calendar, t.mealie, t.homeassistant, t.notices

    def links_page(request, error=None, notice=None, status_code=200):
        address = f"{request.url.scheme}://{request.url.netloc}{CALENDAR_PATH}{calendar.token()}"
        return page(request, "kopplingar.html", status_code, address=address, times=calendar.times(),
                    planned=len(calendar.upcoming()["vecka"]), mealie=mealie, home=home, notices=notices, error=error,
                    notice=notice, approved=bool((t.week.plan() or {}).get("godkand")))

    @app.get("/kopplingar", dependencies=ADMIN)
    def show_links(request: Request):
        return links_page(request)

    @app.post("/kopplingar/tider", dependencies=ADMIN)
    def save_times(request: Request, frukost: str = Form(""), lunch: str = Form(""), middag: str = Form("")):
        try:
            calendar.set_times({"frukost": frukost, "lunch": lunch, "middag": middag})
        except KalenderFel as error:
            return links_page(request, error=str(error), status_code=422)
        return links_page(request, notice=_("Tiderna är sparade."))

    @app.post("/kopplingar/ny-lank", dependencies=ADMIN)
    def renew_link(request: Request):
        calendar.token(renew=True)
        return links_page(request, notice=_("Länken är utbytt. Den gamla fungerar inte längre."))

    @app.post("/kopplingar/mealie", dependencies=ADMIN)
    def save_mealie(request: Request, adress: str = Form(""), nyckel: str = Form("")):
        try:
            mealie.configure(adress, nyckel)
        except MealieFel as error:
            return links_page(request, error=str(error), status_code=422)
        try:
            name = mealie.check()
        except MealieFel as error:
            return links_page(request, error=_("Sparat, men anslutningen fungerar inte. {error}", error=error))
        return links_page(request, notice=_("Sparat. Mealie svarar och nyckeln hör till {name}.", name=name))

    @app.post("/kopplingar/mealie/koppla-fran", dependencies=ADMIN)
    def disconnect_mealie(request: Request):
        mealie.disconnect()
        return links_page(request, notice=_("Mealie är frånkopplat och nyckeln är borttagen ur appen."))

    @app.post("/kopplingar/mealie/skicka", dependencies=ADMIN)
    def send_to_mealie():
        plan = t.week.plan()
        if not plan:
            raise HTTPException(404)
        if not mealie.ready or not plan["godkand"]:
            raise HTTPException(422)
        begin(t.job, _("Skickar till Mealie"), t.week.send, plan)
        return go("/kopplingar")

    @app.post("/kopplingar/homeassistant", dependencies=ADMIN)
    def save_home_assistant(request: Request, adress: str = Form(""), lista: str = Form("")):
        try:
            home.configure(adress, lista)
        except HomeAssistantFel as error:
            return links_page(request, error=str(error), status_code=422)
        try:
            home.check()
        except HomeAssistantFel as error:
            return links_page(request, error=_("Sparat, men anslutningen fungerar inte. {error}", error=error))
        return links_page(request, notice=_("Sparat. Home Assistant svarar. Lägg nu in automationen nedan."))

    @app.post("/kopplingar/homeassistant/koppla-fran", dependencies=ADMIN)
    def disconnect_home_assistant(request: Request):
        home.disconnect()
        return links_page(request, notice=_("Inköpslistan skickas inte längre till Home Assistant."))

    @app.post("/kopplingar/notiser", dependencies=ADMIN)
    def save_notices(request: Request, adress: str = Form(""), mobiler: str = Form("")):
        try:
            notices.configure(adress, mobiler)
        except HomeAssistantFel as error:
            return links_page(request, error=str(error), status_code=422)
        try:
            notices.check()
        except HomeAssistantFel as error:
            return links_page(request, error=_("Sparat, men anslutningen fungerar inte. {error}", error=error))
        return links_page(request, notice=_("Sparat. Home Assistant svarar. Lägg nu in automationen nedan."))

    @app.post("/kopplingar/notiser/prova", dependencies=ADMIN)
    def try_notice(request: Request):
        if not notices.ready:
            raise HTTPException(422)
        try:
            notices.send(_("Matappen"), _("Notiserna fungerar."))
        except HomeAssistantFel as error:
            return links_page(request, error=str(error))
        return links_page(request, notice=_("Skickat. Kommer ingen notis, kontrollera automationen och mobilens namn."))

    @app.post("/kopplingar/notiser/koppla-fran", dependencies=ADMIN)
    def disconnect_notices(request: Request):
        notices.disconnect()
        return links_page(request, notice=_("Notiserna är avstängda."))

    @app.get(CALENDAR_PATH + "{name}")
    def calendar_file(name: str):
        token, _dot, kind = name.rpartition(".")
        if kind not in ("ics", "json") or not calendar.valid(token):
            raise HTTPException(404)
        # En vecka som godkändes innan kalendern fanns kommer med ändå.
        plan = t.week.plan()
        if plan and plan["godkand"] and t.lager.value("kalender") is None:
            calendar.publish(plan)
        if kind == "json":
            return JSONResponse(calendar.upcoming())
        return Response(calendar.ics(use_links=mealie.ready), media_type="text/calendar; charset=utf-8")
