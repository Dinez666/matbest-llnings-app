import sqlite3
from datetime import datetime, timedelta, timezone

import httpx
import pytest

from app import starta
from app.forhand import COMMON as LISTS
from app.forhand import Forhand
from app.lager import Lager
from app.primat import REGLER, Primat, PrimatError
from app.prisdata import SWEDEN, Prisdata, Varusok
from app.priskalla import PrisFel
from tests.conftest import product, wait
from tests.test_mat import plan, prepare

COMMON, RESERVE = LISTS["se"], REGLER.reserve
EVENING = datetime(2026, 12, 22, 21, 30, tzinfo=timezone.utc)  # 22:30 i Sverige.


class Quota:
    """En låtsas-Primat med dagskvot."""

    key, rules = "nyckel", REGLER

    def __init__(self, left):
        self.left, self.terms, self.offer_calls = left, [], 0

    def rows_left(self):
        return self.left

    def offers(self, store_key):
        self.offer_calls += 1
        self.left -= 100
        return []

    def known(self, store_key, ids):
        self.known_ids = ids
        self.left -= len(ids)
        return {i: product(i, "Surkål", 99) for i in ids}

    def search(self, term, store_key):
        if self.left <= 0:
            raise PrimatError("Slut")
        self.terms.append(term)
        self.left -= 10
        return [product(str(n), term, 10) for n in range(10)]


def prefetch(lager, primat):
    lager.set("butik", {"key": "x", "name": "X", "chain": "willys"})
    return Forhand(lager, lambda key: primat, Prisdata(lager, lambda key: primat), pause=0)


def test_runs_in_the_evening_when_food_is_planned(lager):
    ahead = prefetch(lager, Quota(2000))
    planned = [{"datum": "2026-12-23"}]
    assert ahead.due(planned, EVENING)
    assert not ahead.due(planned, EVENING - timedelta(hours=3))
    assert not ahead.due([], EVENING) and not ahead.due([{"datum": "2026-12-21"}], EVENING)
    lager.set("forhand", {"datum": "2026-12-22"})
    assert not ahead.due(planned, EVENING)
    assert ahead.due(planned, EVENING + timedelta(days=1))


def test_leaves_a_reserve_and_continues_the_next_day(lager):
    lager.set("erbjudanden:x", [{"name": "Gammal", "offer_valid_until": "2020-01-01T00:00:00Z"}] * 100)
    with lager.db() as db:
        db.execute("UPDATE data SET sparad = '2020-01-01T00:00:00+00:00'")
    primat = Quota(RESERVE + 100 + 200)
    prefetch(lager, primat).run()
    assert primat.left == RESERVE and len(primat.terms) == 20 and primat.offer_calls == 1
    primat.left = 3000
    prefetch(lager, primat).run()
    assert len(primat.terms) == len(set(primat.terms)) == len(COMMON)
    prefetch(lager, primat).run()
    assert len(primat.terms) == len(COMMON)


def test_an_empty_quota_costs_nothing(lager):
    primat = Quota(0)
    with pytest.raises(PrisFel, match="gratiskvot"):
        prefetch(lager, primat).run()
    assert primat.terms == [] and primat.offer_calls == 0


def age_prices(lager, days, *terms):
    saved, then = lager.value("sok:x"), (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()
    for term in terms or saved:
        saved[term] |= {"tid": then, "sokt": then}
    lager.set("sok:x", saved)


def test_known_items_only_cost_a_row_each(lager):
    primat = Quota(5000)
    prefetch(lager, primat)
    lager.set("varuval", {"x": {"surkål": "7"}})
    search = Varusok(lager, primat, "x")
    search("surkål")
    search.save()
    age_prices(lager, 8)
    primat.terms.clear()
    prefetch(lager, primat).run()
    # De två bästa och den familjen har valt, men ingen ny sökning.
    assert primat.known_ids == ["0", "1", "7"] and "surkål" not in primat.terms
    hit = lager.value("sok:x")["surkål"]
    assert [r["prices"]["regular"] for r in hit["varor"]] == [99, 99, 10, 10, 10, 10, 10, 99, 10, 10]


def test_old_prices_are_refreshed_before_shopping(lager):
    primat = Quota(5000)
    search = Varusok(lager, primat, "x")
    search("ris"), search("pasta")
    search.save()
    age_prices(lager, 20)
    left = primat.left
    search = Varusok(lager, primat, "x")
    search.prepare(["Ris", "pasta", "okänt"])
    assert search("ris")[0]["prices"]["regular"] == 99 and left - primat.left == len(primat.known_ids)
    assert len(primat.terms) == 2
    # Efter två månader söks varan upp på nytt.
    search.save()
    age_prices(lager, 61, "ris")
    Varusok(lager, primat, "x")("ris")
    assert primat.terms[2:] == ["ris"]


@pytest.mark.parametrize("code, header, seconds", [
    ("rate_limited", "7", 7), ("rate_limited", "0", 1), ("rate_limited", "3600", 60), ("rate_limited", None, 60),
    ("rate_limited", "strax", 60), ("daily_row_budget_exceeded", "3600", 0)])
def test_only_the_limit_per_minute_is_worth_waiting_for(code, header, seconds):
    def server(request):
        return httpx.Response(429, json={"error": {"code": code}}, headers={"Retry-After": header} if header else {})

    with pytest.raises(PrimatError) as error:
        Primat("nyckel", transport=httpx.MockTransport(server)).search("mjölk", "willys:1001")
    assert error.value.wait == seconds


def test_discontinued_items_disappear(lager):
    primat = Quota(5000)
    search = Varusok(lager, primat, "x")
    search("ris")
    primat.known = lambda key, ids: {}
    search.refresh(["ris"])
    assert len(search.rows("ris")) == 8


def test_status_counts_the_days(lager):
    primat = Quota(2000)
    ahead = prefetch(lager, primat)
    today = [{"datum": "2999-01-01"}]
    # 75 varor à 10 rader och 800 för erbjudandena ryms på en kväll.
    assert ahead.status(today) == {"total": len(COMMON), "fresh": 0, "complete": False, "waiting": False, "days": 0}
    lager.set("forhand", {"datum": datetime.now(SWEDEN).date().isoformat(), "utrymme": 0})
    assert ahead.status(today)["days"] == 4 and ahead.status([])["waiting"]
    ahead.run()
    status = ahead.status(today)
    assert status["complete"] and status["fresh"] == len(COMMON) and status["days"] == 7


def test_two_searches_at_once_keep_each_others_answers(lager):
    primat = Quota(5000)
    first, second = Varusok(lager, primat, "x"), Varusok(lager, primat, "x")
    first("ris"), second("pasta")
    first.save(), second.save()
    assert set(lager.value("sok:x")) == {"ris", "pasta"}


def test_saved_prices_reach_the_ai_and_the_list(client, app, fake, fake_ai, lager):
    prepare(client, allergens=[])
    row = product("9", "Nötfärs 12%", 60, comparison={"price": 120, "unit": "kg"})
    lager.set("sok:willys:1001", {"nötfärs": {"tid": datetime.now(timezone.utc).isoformat(), "varor": [row]}})
    assert "1 av 75 varor" in client.get("/erbjudanden").text
    plan(client, app)
    assert "- nötfärs: 120 kr/kg" in fake_ai.prompts[0]
    client.post("/veckoplan/godkann")
    wait(app)
    assert fake.terms == ["gul lök"]


@pytest.fixture
def folders(tmp_path):
    data, old = tmp_path / "data", tmp_path / "gammal"
    data.mkdir(), old.mkdir()
    return data, old


def value(path):
    with sqlite3.connect(path) as db:
        return db.execute("SELECT varde FROM data WHERE nyckel = 'a'").fetchone()[0]


def test_old_volume_is_copied_once_with_unfinished_writes(folders):
    data, old = folders
    Lager(old / "matapp.db").set("a", 1)
    db = sqlite3.connect(old / "matapp.db")
    db.execute("PRAGMA journal_mode = WAL")
    db.execute("UPDATE data SET varde = '2' WHERE nyckel = 'a'")
    db.commit()  # Ligger bara i -wal, som efter ett strömavbrott.
    assert starta.move_old_data(data, old)
    db.close()
    assert value(data / "matapp.db") == "2" and not (data / "flytt").exists()
    Lager(data / "matapp.db").set("a", 3)
    assert not starta.move_old_data(data, old)
    assert value(data / "matapp.db") == "3" and value(old / "matapp.db") == "2"


def test_old_list_prices_are_matched_on_product_number(client, app, fake, lager):
    prepare(client)
    old = (datetime.now(timezone.utc) - timedelta(days=20)).isoformat()
    rows = [product("1", "Nötfärs 12%", 40), product("2", "Nötfärs 5%", 80)]
    lager.set("sok:willys:1001", {"nötfärs": {"tid": old, "varor": rows}})  # Så sparade den förra versionen.
    plan(client, app)
    client.post("/veckoplan/godkann")
    assert wait(app) == ""
    assert fake.calls.count("/batch") == 1 and fake.terms == ["gul lök"]
    assert "120 kr" in client.get("/inkop").text  # Två paket till det nya priset 60.
