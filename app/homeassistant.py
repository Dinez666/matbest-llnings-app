"""Skickar inköpslistan till en att göra-lista i Home Assistant (https://www.home-assistant.io).

En webhook tar emot listan. Den kan bara fylla på den listan, medan en vanlig nyckel till Home Assistant styr hela hemmet.
"""

import re
import secrets

import httpx

from .inkop import item_text
from .sprak import _

KEY, SENT, NOTICES = "homeassistant", "homeassistant-skickat", "homeassistant-notiser"
EMPTY = {"url": "", "list": "", "webhook": ""}
# Varor som redan står på listan läggs inte till igen, och bara det som appen själv har skickat tas bort.
AUTOMATION = """\
alias: Matappens inköpslista
mode: queued
triggers:
  - trigger: webhook
    webhook_id: "%(webhook)s"
    allowed_methods: [POST]
    local_only: true
actions:
  - action: todo.get_items
    target:
      entity_id: %(list)s
    data:
      status: [needs_action]
    response_variable: svar
  - variables:
      finns: "{{ svar['%(list)s']['items'] | map(attribute='summary') | list }}"
  - repeat:
      for_each: "{{ trigger.json.ta_bort | select('in', finns) | list }}"
      sequence:
        - action: todo.remove_item
          target:
            entity_id: %(list)s
          data:
            item: "{{ repeat.item }}"
  - repeat:
      for_each: "{{ trigger.json.lagg_till | reject('in', finns) | list }}"
      sequence:
        - action: todo.add_item
          target:
            entity_id: %(list)s
          data:
            item: "{{ repeat.item }}"
"""


NOTICE_AUTOMATION = """\
alias: Matappens notiser
mode: queued
triggers:
  - trigger: webhook
    webhook_id: "%s"
    allowed_methods: [POST]
    local_only: true
actions:
"""
NOTICE_ACTION = """\
  - action: %s
    continue_on_error: true
    data:
      title: "{{ trigger.json.titel }}"
      message: "{{ trigger.json.text }}"
"""


class HomeAssistantFel(Exception):
    """Fel med en text som kan visas för användaren."""


def clean_address(url):
    url = url.strip().rstrip("/")
    if not re.fullmatch(r"https?://[\w.-]+(:\d{1,5})?", url):
        raise HomeAssistantFel(_("Skriv hela adressen, till exempel http://192.168.1.10:8123."))
    return url


class _Webhook:
    """En adress till Home Assistant och koden till en automation där."""

    key, empty = "", {}

    def __init__(self, lager, transport=None):
        self.lager = lager
        self.http = httpx.Client(timeout=15, transport=transport)

    def _config(self):
        return self.lager.value(self.key, self.empty)

    @property
    def ready(self):
        return bool(self._config()["webhook"])

    @property
    def url(self):
        return self._config()["url"]

    def _call(self, method, path, **options):
        try:
            response = self.http.request(method, self.url + path, **options)
        except (httpx.HTTPError, httpx.InvalidURL):
            raise HomeAssistantFel(_("Det gick inte att nå Home Assistant. Kontrollera adressen under Kopplingar.")) from None
        if not response.is_success:
            raise HomeAssistantFel(_("Home Assistant svarade med fel {code}.", code=response.status_code))
        return response

    def check(self):
        """Att adressen går till Home Assistant. Det säger inget om automationen."""
        try:
            name = self._call("GET", "/manifest.json").json()["name"]
        except (ValueError, KeyError, TypeError):
            name = ""
        if name != "Home Assistant":
            raise HomeAssistantFel(_("Svaret kom inte från Home Assistant. Kontrollera adressen."))


class HomeAssistant(_Webhook):
    """Inköpslistan."""

    key, empty = KEY, EMPTY

    @property
    def list(self):
        return self._config()["list"]

    @property
    def automation(self):
        return AUTOMATION % self._config()

    def configure(self, url, todo_list):
        url, todo_list, old = clean_address(url), todo_list.strip(), self._config()
        if not re.fullmatch(r"todo\.[a-z0-9_]+", todo_list):
            raise HomeAssistantFel(_("Listans namn ska börja med todo, till exempel todo.inkopslista."))
        if (url, todo_list) != (old["url"], old["list"]):
            self.lager.set(SENT, [])
        self.lager.set(KEY, {"url": url, "list": todo_list, "webhook": old["webhook"] or secrets.token_urlsafe(24)})

    def disconnect(self):
        self.lager.set(KEY, EMPTY)
        self.lager.set(SENT, [])

    def send(self, items):
        """Skickar det som är kvar att köpa och returnerar antalet varor.

        Home Assistant svarar likadant även när automationen saknas, så ett svar betyder inte att varorna kom fram.
        """
        texts = list(dict.fromkeys(item_text(item) for item in items if not item["done"]))
        old = [text for text in self.lager.value(SENT, []) if text not in texts]
        self._call("POST", f"/api/webhook/{self._config()['webhook']}", json={"lagg_till": texts, "ta_bort": old})
        self.lager.set(SENT, texts)
        return len(texts)


class Notiser(_Webhook):
    """Notiser till mobilerna, genom Home Assistants egen app."""

    key, empty = NOTICES, {"url": "", "phones": [], "webhook": ""}

    @property
    def phones(self):
        return self._config()["phones"]

    @property
    def automation(self):
        config = self._config()
        return NOTICE_AUTOMATION % config["webhook"] + "".join(NOTICE_ACTION % phone for phone in config["phones"])

    def configure(self, url, phones):
        url, phones = clean_address(url), list(dict.fromkeys(re.split(r"[\s,]+", phones.strip())))
        if not all(re.fullmatch(r"notify\.[a-z0-9_]+", phone) for phone in phones):
            raise HomeAssistantFel(_("Mobilens namn ska börja med notify, till exempel notify.mobile_app_min_mobil."))
        self.lager.set(NOTICES, {"url": url, "phones": phones,
                                 "webhook": self._config()["webhook"] or secrets.token_urlsafe(24)})

    def disconnect(self):
        self.lager.set(NOTICES, self.empty)

    def send(self, title, text):
        self._call("POST", f"/api/webhook/{self._config()['webhook']}", json={"titel": title, "text": text})
