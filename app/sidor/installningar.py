"""Uppstartsguiden, familjen, butiken, nycklarna och AI:n."""

from datetime import datetime, timedelta, timezone

from fastapi import Form, HTTPException, Request
from starlette.concurrency import run_in_threadpool

from .. import allergier, butiker, installningar, planering, prej, sprak
from ..ai import PROVIDERS, AiFel
from ..lander import LANDER, of
from ..nycklar import FIELDS, OLLAMA, NyckelFel
from ..primat import CHAINS
from ..priskalla import PrisFel
from ..sprak import _
from .gemensamt import ADMIN, PLANNER, SETUP, go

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

    @app.post("/sprak", dependencies=PLANNER)
    def choose_language(sprak_: str = Form("", alias="sprak")):
        if sprak_ not in sprak.LANGUAGES:
            raise HTTPException(422)
        lager.set(sprak.KEY, sprak_)
        sprak.use(sprak_)
        return go("/mer")

    # Familjen

    def unfamiliar(settings):
        """Egna ord som appen inte känner igen. Utan en varning märks det inte att spärrarna missar dem."""
        return [word for word in settings["other_allergies"] if not allergier.is_familiar(word)]

    def family_page(request, settings, errors, status_code=200, notice=None):
        """foreign är butikens språk, om det är ett annat än appens. Egna allergier måste skrivas på det."""
        language = LANDER[t.country()].language
        return page(request, "installningar.html", status_code, settings=settings, errors=errors, notice=notice,
                    unfamiliar=unfamiliar(settings),
                    foreign=sprak.LANGUAGES[language] if language != sprak.current() else None)

    @app.get("/installningar", dependencies=PLANNER)
    def show_settings(request: Request):
        return family_page(request, t.family() or installningar.DEFAULTS, [])

    @app.post("/installningar", dependencies=PLANNER)
    async def save_settings(request: Request):
        return await run_in_threadpool(store_settings, request, await request.form())

    def store_settings(request, form):
        settings, errors = installningar.parse(form)
        if errors:
            return family_page(request, settings, errors, 422)
        before = unfamiliar(t.family() or installningar.DEFAULTS)
        lager.set("installningar", settings)
        if set(unfamiliar(settings)) - set(before):
            return family_page(request, settings, [], notice=_("Sparat."))
        return page.after(request, "/installningar")

    # Butiken

    def load_stores():
        stores, saved = lager.get(STORES_KEY)
        if stores and datetime.now(timezone.utc) - saved < STORES_MAX_AGE:
            return stores
        try:
            fresh = primat.stores()
        except PrisFel:
            if stores:
                return stores
            raise
        lager.set(STORES_KEY, fresh)
        return fresh

    def store_page(request, land, status_code=200, **values):
        return page(request, "butik.html", status_code, store=t.store(), land=land,
                    **{"query": "", "chain": "", "results": prej.stores() if land == "dk" else None, "error": None, **values})

    @app.get("/butik", dependencies=PLANNER)
    def find_store(request: Request, q: str = "", kedja: str = "", land: str = ""):
        land = land if land in LANDER else "se" if q else t.country()
        if land == "dk":
            return store_page(request, land)
        query, chain = butiker.normalize_query(q), kedja if kedja in CHAINS else ""
        results, error = None, None
        if query:
            try:
                results = butiker.search(load_stores(), query, primat.locate(query), chain)
            except PrisFel as problem:
                error = str(problem)
        return store_page(request, land, query=query, chain=chain, results=results, error=error)

    @app.post("/butik", dependencies=PLANNER)
    def choose_store(request: Request, butik: str = Form("")):
        chosen = next((s for s in [*prej.stores(), *lager.value(STORES_KEY, [])] if s["key"] == butik), None)
        if not chosen:
            return store_page(request, of(butik), 422, error=_("Butiken hittades inte. Sök igen."))
        before = t.country()
        lager.set("butik", chosen)
        if before != t.country() and (t.family() or {}).get("other_allergies"):
            return go("/installningar")  # Egna allergier är skrivna på det förra landets språk och måste ses över.
        return page.after(request, "/butik")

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
        for name, source in (("PRIMAT_API_KEY", primat), ("PREJ_API_KEY", t.prej)):
            if changes.get(name):
                service = FIELDS[name]["name"]
                try:
                    source.check()
                except PrisFel as error:
                    return keys_page(request, error=_("Sparat, men {name} fungerar inte. {error}", name=service, error=error))
                return keys_page(request, notice=_("Sparat. {name} svarar.", name=service))
        return keys_page(request, notice=_("Sparat."))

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
        return ai_page(request, notice=_("Sparat."))

    @app.post("/ai/prova", dependencies=ADMIN)
    def try_ai(request: Request):
        try:
            answer = ai.ask("Svara på svenska.", "Vad heter Sveriges huvudstad?",
                            planering.object_schema(svar={"type": "string"}), max_tokens=2_000)
            text = str(answer.get("svar", "")) if isinstance(answer, dict) else ""
        except AiFel as error:
            return ai_page(request, error=str(error))
        return ai_page(request, notice=_("AI:n fungerar. Den svarade: {answer}", answer=text[:100]))
