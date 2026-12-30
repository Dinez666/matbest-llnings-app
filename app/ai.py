"""Valfri AI-leverantör bakom ett gemensamt anrop: ask() ger JSON enligt ett schema."""

import json
import re
import threading
from datetime import datetime, timezone

import anthropic
import httpx

from .nycklar import Nycklar
from .sprak import _

PROVIDERS = {
    "claude": {"name": "Claude (Anthropic)", "env": "ANTHROPIC_API_KEY", "model": "claude-opus-5-6"},
    "openai": {"name": "OpenAI", "env": "OPENAI_API_KEY", "model": "gpt-6.2-sol",
               "url": "https://api.openai.com/v1/chat/completions"},
    "gemini": {"name": "Gemini (Google)", "env": "GEMINI_API_KEY", "model": "gemini-3.8-flash",
               "url": "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions"},
    "ollama": {"name": "Ollama (lokal)", "env": "OLLAMA_URL", "model": "gpt-oss:20b"},
}
DEFAULT_BUDGET = 500_000
TIMEOUT = 600


class AiFel(Exception):
    """Fel med en text som kan visas för användaren."""

    dishes = ()  # Rätterna som hann bli klara, när en plan avbryts på vägen.


class OgiltigtSvar(AiFel):
    """Svaret gick inte att använda, men ett nytt försök kan lyckas."""


def status_error(status):
    if status in (401, 403):
        return AiFel(_("AI-leverantören godkänner inte nyckeln. Kontrollera den under Mer, Nycklar."))
    if status == 404:
        return AiFel(_("AI-modellen hittades inte. Kontrollera modellens namn under AI."))
    if status == 429:
        return AiFel(_("AI-leverantören tar inte emot fler anrop just nu, eller så är krediten slut hos leverantören."))
    if status >= 500:
        return AiFel(_("AI-leverantören har ett tillfälligt fel. Försök igen om en stund."))
    return AiFel(_("AI-leverantören godtog inte anropet (fel {status}). Kontrollera modellen och krediten hos leverantören.",
                   status=status))


class Ai:
    def __init__(self, lager, env=None, transport=None, claude_client=None):
        self.lager = lager
        self.keys = Nycklar(lager, env)
        self.http = httpx.Client(timeout=httpx.Timeout(TIMEOUT, connect=15), transport=transport)
        self._claude = claude_client
        self._usage_lock = threading.Lock()

    # Val och förbrukning

    def key(self, provider):
        return self.keys.get(PROVIDERS[provider]["env"])

    def config(self):
        saved = self.lager.value("ai", {})
        provider = saved.get("provider")
        if provider not in PROVIDERS:
            provider = next((p for p in PROVIDERS if self.key(p)), "claude")
        return {"provider": provider, "model": saved.get("model") or PROVIDERS[provider]["model"],
                "budget": saved.get("budget", DEFAULT_BUDGET), "ready": bool(self.key(provider))}

    def configure(self, provider, model, budget):
        if provider not in PROVIDERS:
            raise AiFel(_("Välj en AI-leverantör."))
        model = model.strip()
        if model and not re.fullmatch(r"[\w.:/-]{1,80}", model):
            raise AiFel(_("Modellens namn innehåller otillåtna tecken."))
        if not budget.isdigit() or not 10_000 <= int(budget) <= 50_000_000:
            raise AiFel(_("Månadstaket ska vara mellan 10 000 och 50 000 000 token."))
        # Ett namn som hör till en annan leverantörs förval följer inte med vid byte.
        others = {p["model"] for key, p in PROVIDERS.items() if key != provider}
        self.lager.set("ai", {"provider": provider, "model": "" if model in others else model, "budget": int(budget)})

    @staticmethod
    def _month():
        return f"forbrukning:{datetime.now(timezone.utc):%Y-%m}"

    def used(self):
        return self.lager.value(self._month(), 0)

    def _count(self, tokens):
        with self._usage_lock:
            self.lager.set(self._month(), self.used() + tokens)

    # Anrop

    def ask(self, system, prompt, schema, max_tokens=48_000):
        config = self.config()
        provider = config["provider"]
        if not config["ready"]:
            raise AiFel(_("{name} är inte inkopplad. Fyll i nyckeln under Mer, Nycklar.", name=PROVIDERS[provider]["name"]))
        if provider != "ollama" and self.used() >= config["budget"]:
            raise AiFel(_("Månadens tak för AI-användning är nått. En administratör kan höja det under AI."))
        # Ingen fråga behöver en nyckel. Skulle någon klistra in en, till exempel bland önskemålen, stryks den här.
        for secret in self.keys.secrets():
            prompt = prompt.replace(secret, "[borttaget]")
        call = {"claude": self._ask_claude, "ollama": self._ask_ollama}.get(provider, self._ask_openai)
        text = call(config, system, prompt, schema, max_tokens)
        try:
            return json.loads(text)
        except (TypeError, ValueError):
            raise OgiltigtSvar(_("AI:n svarade inte i rätt format.")) from None

    def _ask_claude(self, config, system, prompt, schema, max_tokens):
        client = self._claude or anthropic.Anthropic(api_key=self.key("claude"), timeout=TIMEOUT)
        try:
            with client.beta.messages.stream(
                model=config["model"], max_tokens=max_tokens, system=system,
                messages=[{"role": "user", "content": prompt}],
                output_config={"effort": "medium", "format": {"type": "json_schema", "schema": schema}},
                # Om modellen avböjer svarar en reservmodell i samma anrop.
                betas=["server-side-fallback-2026-07-01"], fallbacks="default",
            ) as stream:
                message = stream.get_final_message()
        except anthropic.APIStatusError as error:
            # Överbelastning mitt i svaret har statusen 200, eftersom svaret redan hade börjat.
            raise status_error(error.status_code if error.status_code >= 400 else 500) from None
        except anthropic.APIConnectionError:
            raise AiFel(_("Det gick inte att nå Claude. Kontrollera internetanslutningen.")) from None
        usage = message.usage
        self._count((usage.input_tokens or 0) + (usage.output_tokens or 0)
                    + (usage.cache_creation_input_tokens or 0) + (usage.cache_read_input_tokens or 0))
        if message.stop_reason == "refusal":
            raise AiFel(_("AI:n avböjde förfrågan. Ändra önskemålet och försök igen."))
        if message.stop_reason != "end_turn":
            raise OgiltigtSvar(_("AI:ns svar blev inte komplett."))
        return next((block.text for block in reversed(message.content) if block.type == "text"), None)

    def _post(self, url, body, key=None):
        try:
            response = self.http.post(url, json=body, headers={"Authorization": f"Bearer {key}"} if key else {})
        except httpx.HTTPError:
            raise AiFel(_("Det gick inte att nå AI:n. Kontrollera adressen och anslutningen.")) from None
        if not response.is_success:
            raise status_error(response.status_code)
        try:
            return response.json()
        except ValueError:
            raise OgiltigtSvar(_("AI:n svarade inte i rätt format.")) from None

    def _ask_openai(self, config, system, prompt, schema, max_tokens):
        provider = config["provider"]
        limit = "max_completion_tokens" if provider == "openai" else "max_tokens"
        answer = self._post(PROVIDERS[provider]["url"], {
            "model": config["model"], limit: max_tokens,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": prompt}],
            "response_format": {"type": "json_schema",
                                "json_schema": {"name": "svar", "strict": True, "schema": schema}},
        }, self.key(provider))
        self._count((answer.get("usage") or {}).get("total_tokens") or 0)
        choice = (answer.get("choices") or [{}])[0]
        message = choice.get("message") or {}
        if message.get("refusal"):
            raise AiFel(_("AI:n avböjde förfrågan. Ändra önskemålet och försök igen."))
        if choice.get("finish_reason") != "stop":
            raise OgiltigtSvar(_("AI:ns svar blev inte komplett."))
        return message.get("content")

    def _ask_ollama(self, config, system, prompt, schema, max_tokens):
        # num_ctx sätts här, eftersom Ollamas förval kan vara för litet för erbjudandena.
        answer = self._post(self.key("ollama").rstrip("/") + "/api/chat", {
            "model": config["model"], "stream": False, "format": schema, "options": {"num_ctx": 32_768},
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": prompt}],
        })
        if answer.get("done_reason") == "length":
            raise OgiltigtSvar(_("AI:ns svar blev inte komplett."))
        return (answer.get("message") or {}).get("content")
