"""Uppstartsguiden, familjen, butiken, nycklarna och AI:n."""

from datetime import datetime, timedelta, timezone

from fastapi import Form, Request
from starlette.concurrency import run_in_threadpool

from .. import butiker, installningar, planering
from ..ai import PROVIDERS, AiFel
from ..nycklar import FIELDS, OLLAMA, NyckelFel
from ..primat import CHAINS, PrimatError
from .gemensamt import ADMIN, SETUP, go

STORES_KEY = "butiker:" + ",".join(CHAINS)  # En ny kedja gör att listan hämtas på nytt.
STORES_MAX_AGE = timedelta(days=7)


def routes(app, t, page):
    lager, keys, primat, ai = t.lager, t.keys, t.primat, t.ai

    @app.post("/uppstart", dependencies=ADMIN)
    def run_setup(gor: str = Form("")):
        lager.set("uppstart", gor == "starta")
        return go(SETUP[0][1] if gor == "starta" else "/")

    @app.get("/mer")
    def more(request: Request):
        return page(request, "mer.html", settings=t.family(), store=t.store(), ai=ai.config())

    # Familjen

    @app.get("/installningar", dependencies=ADMIN)
    def show_settings(request: Request):
        return page(request, "installningar.html", settings=t.family() or installningar.DEFAULTS, errors=[])

    @app.post("/installningar", dependencies=ADMIN)
    async def save_settings(request: Request):
        return await run_in_threadpool(store_settings, request, await request.form())

    def store_settings(request, form):
        settings, errors = installningar.parse(form)
        if errors:
            return page(request, "installningar.html", 422, settings=settings, errors=errors)
        lager.set("installningar", settings)
        return page.after("/installningar")

    # Butiken

    def load_stores():
        stores, saved = lager.get(STORES_KEY)
        if stores and datetime.now(timezone.utc) - saved < STORES_MAX_AGE:
            return stores
        try:
            fresh = primat.stores()
        except PrimatError:
            if stores:
                return stores
            raise
        lager.set(STORES_KEY, fresh)
        return fresh

    @app.get("/butik", dependencies=ADMIN)
    def find_store(request: Request, q: str = "", kedja: str = ""):
        query, chain = butiker.normalize_query(q), kedja if kedja in CHAINS else ""
        results, error = None, None
        if query:
            try:
                results = butiker.search(load_stores(), query, primat.locate(query), chain)
            except PrimatError as problem:
                error = str(problem)
        return page(request, "butik.html", store=t.store(), query=query, chain=chain, results=results, error=error)

    @app.post("/butik", dependencies=ADMIN)
    def choose_store(request: Request, butik: str = Form("")):
        chosen = next((s for s in lager.value(STORES_KEY, []) if s["key"] == butik), None)
        if not chosen:
            return page(request, "butik.html", 422, store=t.store(), query="", chain="", results=None,
                        error="Butiken hittades inte. Sök igen.")
        lager.set("butik", chosen)
        return page.after("/butik")

    # Nycklarna

    def keys_page(request, error=None, notice=None, status_code=200):
        return page(request, "nycklar.html", status_code, FIELDS=FIELDS, ollama=keys.get(OLLAMA), error=error,
                    notice=notice, saved={name: bool(keys.get(name)) for name in FIELDS})

    @app.get("/nycklar", dependencies=ADMIN)
    def show_keys(request: Request):
        return keys_page(request)

    @app.post("/nycklar", dependencies=ADMIN)
    async def save_keys(request: Request):
        form = await request.form()
        values = {name: str(form[name]) for name in (*FIELDS, OLLAMA) if name in form}
        return await run_in_threadpool(store_keys, request, values, form.getlist("ta_bort"))

    def store_keys(request, values, remove):
        try:
            changes = keys.save(values, remove)
        except NyckelFel as error:
            return keys_page(request, error=str(error), status_code=422)
        if changes.get("PRIMAT_API_KEY"):
            try:
                primat.check()
            except PrimatError as error:
                return keys_page(request, error=f"Sparat, men Primat fungerar inte. {error}")
            return keys_page(request, notice="Sparat. Primat svarar.")
        return keys_page(request, notice="Sparat.")

    # AI:n

    def ai_page(request, error=None, notice=None, status_code=200):
        return page(request, "ai.html", status_code, config=ai.config(), used=ai.used(), error=error, notice=notice,
                    connected={key: bool(ai.key(key)) for key in PROVIDERS})

    @app.get("/ai", dependencies=ADMIN)
    def show_ai(request: Request):
        return ai_page(request)

    @app.post("/ai", dependencies=ADMIN)
    def save_ai(request: Request, leverantor: str = Form(""), modell: str = Form(""), tak: str = Form("")):
        try:
            ai.configure(leverantor, modell, tak.replace(" ", "").replace("\u00a0", ""))
        except AiFel as error:
            return ai_page(request, error=str(error), status_code=422)
        return ai_page(request, notice="Sparat.")

    @app.post("/ai/prova", dependencies=ADMIN)
    def try_ai(request: Request):
        try:
            answer = ai.ask("Svara på svenska.", "Vad heter Sveriges huvudstad?",
                            planering.object_schema(svar={"type": "string"}), max_tokens=2_000)
            text = str(answer.get("svar", "")) if isinstance(answer, dict) else ""
        except AiFel as error:
            return ai_page(request, error=str(error))
        return ai_page(request, notice=f"AI:n fungerar. Den svarade: {text[:100]}")
