"""Startar appen: inloggningskravet, felsidorna och arbetet i bakgrunden. Sidorna finns i mappen sidor."""

import threading
from contextlib import asynccontextmanager
from urllib.parse import urlsplit

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool
from starlette.exceptions import HTTPException as HttpError

from . import kopior, logg
from .sidor import erbjudanden, inkop, installningar, konton, kopplingar, kostnad, listor, matlador, recept, skafferi, vecka
from .sidor.gemensamt import STATIC, Sida, go
from .sprak import _
from .tjanster import Tjanster

AREAS = (konton, installningar, kopplingar, erbjudanden, vecka, recept, inkop, skafferi, listor, kostnad, matlador)
OPEN_PATHS = ("/logga-in", "/start", "/halsa")
CSP = "default-src 'self'; base-uri 'none'; object-src 'none'; form-action 'self'; frame-ancestors 'none'"


def create_app(*args, **options):
    """Argumenten är desamma som till Tjanster."""
    t = Tjanster(*args, **options)
    page, job = Sida(t), t.job

    @asynccontextmanager
    async def lifespan(app):
        stop = threading.Event()
        for work, details in ((t.prefetch.loop, (stop, t.calendar.entries, lambda: job.running)),
                              (kopior.loop, (stop, t.lager.path)), (t.boxes.loop, (stop, t.notices))):
            threading.Thread(target=work, args=details, daemon=True).start()
        yield
        stop.set()

    logg.protect()
    app = FastAPI(title="Matbeställning", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    app.state.jobb, app.state.tjanster = job, t
    app.mount("/static", StaticFiles(directory=STATIC), name="static")

    @app.middleware("http")
    async def guard(request: Request, call_next):
        """Allt utom OPEN_PATHS och kalenderlänken kräver inloggning. Administratörens sidor kräver dessutom ADMIN."""
        origin = request.headers.get("origin")
        if request.method == "POST" and origin and urlsplit(origin).netloc != request.headers.get("host"):
            return PlainTextResponse(_("Otillåten avsändare"), status_code=403)
        request.state.user = None
        path = request.url.path
        if not path.startswith("/static/") and path != "/halsa":
            request.state.user = await run_in_threadpool(t.accounts.user, request.cookies.get(konton.COOKIE))
            if request.state.user is None and path not in OPEN_PATHS and not path.startswith(kopplingar.CALENDAR_PATH):
                return go("/logga-in")
        response = await call_next(request)
        response.headers["Content-Security-Policy"] = CSP
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "same-origin"
        if not path.startswith("/static/"):
            response.headers["Cache-Control"] = "no-store"
        return response

    @app.exception_handler(HttpError)
    async def http_error(request: Request, error: HttpError):
        text = {403: _("Det här kan bara en administratör göra."), 404: _("Sidan finns inte."),
                409: _("Appen håller på med något annat. Försök igen när det är klart."),
                }.get(error.status_code, _("Det gick inte att göra det där."))
        old_list = error.status_code == 404 and request.url.path.startswith("/inkop/")
        if old_list:
            text = _("Inköpslistan har ändrats sedan du öppnade den.")
        return await run_in_threadpool(page, request, "fel.html", error.status_code, text=text, old_list=old_list)

    @app.get("/halsa")
    def health():
        return {"status": "ok"}

    @app.get("/jobb")
    def job_status():
        return JSONResponse({"running": job.running, "text": job.text})

    for area in AREAS:
        area.routes(app, t, page)
    return app
