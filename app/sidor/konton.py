"""Första kontot, inloggning, lösenord och användare."""

from fastapi import Form, HTTPException, Query, Request

from .. import sprak
from ..konton import SESSION_DAYS, KontoFel, roles_for
from ..sprak import _
from .gemensamt import PLANNER, SETUP, go

COOKIE = "matapp"


def routes(app, t, page):
    accounts = t.accounts

    def set_session(request, name, password, path="/"):
        """Loggar in och skickar vidare till path."""
        token = accounts.login(name, password, request.client.host if request.client else "")
        response = go(path)
        response.set_cookie(COOKIE, token, max_age=SESSION_DAYS * 86400, httponly=True, samesite="lax",
                            secure=request.url.scheme == "https")
        return response

    @app.get("/start")
    def first_start(request: Request, sprak_: str = Query("", alias="sprak")):
        if accounts.any():
            return go("/")
        # Innan det finns ett konto får besökaren välja språk. Från början gäller webbläsarens.
        if sprak_ in sprak.LANGUAGES or t.lager.value(sprak.KEY) is None:
            chosen = sprak_ if sprak_ in sprak.LANGUAGES else sprak.preferred(request.headers.get("accept-language"))
            t.lager.set(sprak.KEY, chosen)
            sprak.use(chosen)
        return page(request, "start.html", error=None, name="")

    @app.post("/start")
    def create_first(request: Request, namn: str = Form(""), losenord: str = Form(""), igen: str = Form("")):
        try:
            if losenord != igen:
                raise KontoFel(_("Lösenorden är inte likadana."))
            accounts.create(namn, losenord, "admin", first=True)
            t.lager.set("uppstart", True)
            return set_session(request, namn, losenord, SETUP[0][1])
        except KontoFel as error:
            return page(request, "start.html", 422, error=str(error), name=namn)

    @app.get("/logga-in")
    def show_login(request: Request):
        if not accounts.any():
            return go("/start")
        return go("/") if request.state.user else page(request, "logga-in.html", error=None, name="")

    @app.post("/logga-in")
    def login(request: Request, namn: str = Form(""), losenord: str = Form("")):
        try:
            return set_session(request, namn, losenord)
        except KontoFel as error:
            return page(request, "logga-in.html", 401, error=str(error), name=namn)

    @app.post("/logga-ut")
    def logout(request: Request):
        accounts.logout(request.cookies.get(COOKIE, ""))
        response = go("/logga-in")
        response.delete_cookie(COOKIE)
        return response

    @app.get("/losenord")
    def show_password(request: Request):
        return page(request, "losenord.html", error=None, saved=False)

    @app.post("/losenord")
    def change_password(request: Request, nuvarande: str = Form(""), nytt: str = Form("")):
        try:
            accounts.change_own_password(request.state.user["id"], nuvarande, nytt, request.cookies.get(COOKIE))
        except KontoFel as error:
            return page(request, "losenord.html", 422, error=str(error), saved=False)
        return page(request, "losenord.html", error=None, saved=True)

    def users_page(request, error=None, status_code=200):
        return page(request, "anvandare.html", status_code, users=accounts.all(), error=error,
                    roles=roles_for(request.state.user["roll"]))

    @app.get("/anvandare", dependencies=PLANNER)
    def show_users(request: Request):
        return users_page(request)

    @app.post("/anvandare", dependencies=PLANNER)
    def change_users(request: Request, gor: str = Form(""), id: int = Form(0), namn: str = Form(""),
                     losenord: str = Form(""), roll: str = Form("")):
        by = request.state.user["roll"]
        actions = {
            "skapa": lambda: accounts.create(namn, losenord, roll, by=by),
            "roll": lambda: accounts.set_role(id, roll, by=by),
            "losenord": lambda: accounts.set_password(id, losenord, by=by),
            "ta-bort": lambda: accounts.delete(id, by=by),
        }
        if gor not in actions:
            raise HTTPException(400)
        try:
            actions[gor]()
        except KontoFel as error:
            return users_page(request, str(error), 422)
        return go("/anvandare")
