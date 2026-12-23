"""Nycklar till andra tjänster. Det som är ifyllt i appen gäller före .env."""

import os
import re

FIELDS = {
    "PRIMAT_API_KEY": {"name": "Primat", "about": "Butiker och priser. Gratis.", "link": "https://primat.nu/konto"},
    "ANTHROPIC_API_KEY": {"name": "Claude", "about": "AI. Betalas per användning.",
                          "link": "https://platform.claude.com/settings/keys"},
    "OPENAI_API_KEY": {"name": "OpenAI", "about": "AI. Betalas per användning.",
                       "link": "https://platform.openai.com/api-keys"},
    "GEMINI_API_KEY": {"name": "Gemini", "about": "AI från Google.", "link": "https://aistudio.google.com/apikey"},
}
OLLAMA = "OLLAMA_URL"


class NyckelFel(Exception):
    """Fel med en text som kan visas för användaren."""


class Nycklar:
    def __init__(self, lager, env=None):
        self.lager = lager
        self.env = os.environ if env is None else env

    def get(self, name):
        saved = self.lager.value("nycklar", {})
        return saved[name] if name in saved else self.env.get(name, "").strip()

    def secrets(self):
        """Alla hemliga värden, så att de kan strykas ur text som lämnar appen."""
        mealie = self.lager.value("mealie", {}).get("token") or self.env.get("MEALIE_TOKEN", "").strip()
        values = [*(self.get(name) for name in FIELDS), mealie, self.lager.value("kalendernyckel", "")]
        return [value for value in values if len(value) >= 8]

    def save(self, values, remove=()):
        """Sparar de ifyllda värdena. Tomma fält behåller det som redan finns."""
        changes = {name: "" for name in remove if name in FIELDS}
        for name in FIELDS:
            value = (values.get(name) or "").strip()
            if value and not re.fullmatch(r"[\x21-\x7e]{8,500}", value):
                raise NyckelFel(f"Nyckeln till {FIELDS[name]['name']} ser inte rätt ut. Kopiera den en gång till.")
            if value:
                changes[name] = value
        if OLLAMA in values:
            address = values[OLLAMA].strip().rstrip("/")
            if address and not re.fullmatch(r"https?://[\w.-]+(:\d{1,5})?(/[\w./-]*)?", address):
                raise NyckelFel("Skriv hela adressen till Ollama, till exempel http://192.168.1.10:11434.")
            changes[OLLAMA] = address
        self.lager.set("nycklar", {**self.lager.value("nycklar", {}), **changes})
        return changes
