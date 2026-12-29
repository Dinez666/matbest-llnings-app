"""Dagarna i kalendern, matlådor till lunchen dagen efter och det som redan är planerat."""

import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

import pytest

from app import planering
from app.kalender import Kalender, plan_dates, with_boxes
from tests.conftest import START, TODAY, dish, ingredient, wait
from tests.test_mat import FAMILY, plan, prepare


def day(number):
    return (START + timedelta(days=number - 1)).isoformat()


def approve(client, app):
    client.post("/veckoplan/godkann")
    assert wait(app) == ""


def slots(lager):
    return [d["plats"] for d in lager.value("plan")["ratter"]]


def test_days_can_have_gaps(client, app, lager):
    prepare(client)
    assert plan(client, app, dag=[day(4), day(1), day(1)]) == ""
    saved = lager.value("plan")
    assert saved["start"] == day(1) and slots(lager) == ["1-middag", "4-middag"]
    assert plan_dates(saved) == {day(1), day(4)}
    approve(client, app)
    assert [e["datum"] for e in Kalender(lager).entries()] == [day(1), day(4)]


@pytest.mark.parametrize("dates", [
    [], ["fel"], [str(TODAY - timedelta(days=1))], [str(TODAY + timedelta(days=36))],
    [str(TODAY + timedelta(days=n)) for n in range(planering.MAX_DAYS + 1)]])
def test_other_days_are_refused(client, app, lager, dates):
    prepare(client)
    assert client.post("/veckoplan", data={"dag": dates}).status_code == 422 and not lager.value("plan")


def test_plans_from_older_versions_still_work():
    old = {"start": day(1), "ratter": [dish("2-middag", "A")]}
    assert plan_dates({**old, "dagar": 3}) == {day(1), day(2), day(3)} and plan_dates(old) == {day(1), day(2)}


@pytest.mark.parametrize("meals, boxed, boxes, expected", [
    (["lunch", "middag"], [1], 3, ["1-lunch", "1-middag", "2-middag", "4-lunch", "4-middag"]),
    (["lunch", "middag"], [1], 2, ["1-lunch", "1-middag", "2-lunch", "2-middag", "4-lunch", "4-middag"]),
    (["lunch", "middag"], [2], 3, ["1-lunch", "1-middag", "2-lunch", "2-middag", "4-lunch", "4-middag"]),
    (["lunch"], [1, 2], 3, ["1-lunch", "4-lunch"])])
def test_enough_lunchboxes_replace_the_next_lunch(meals, boxed, boxes, expected):
    assert planering.slots_for({**FAMILY, "meals": meals}, [1, 2, 4], boxed, boxes)[0] == expected


def test_lunchbox_is_chosen_per_day(client, app, lager):
    prepare(client, meals=["lunch", "middag"])
    plan(client, app, lada=[day(1), day(5)], matlador="3")
    assert [(d["plats"], d["portioner"]) for d in lager.value("plan")["ratter"]] == [
        ("1-lunch", 3), ("1-middag", 6), ("2-middag", 3)]
    assert "3 matlådor från dagen före" in client.get("/").text
    approve(client, app)
    calendar = Kalender(lager)
    assert {"datum": day(2), "maltid": "Lunch", "ratt": "Matlåda: Rätt 1 1-middag", "minuter": 0,
            "recept": None} in calendar.upcoming()["vecka"]
    assert "Lunch: Matlåda: Rätt 1 1-middag" in calendar.ics().replace("\r\n ", "")
    assert len(calendar.entries()) == 3  # Matlådan är inte en egen rätt att ge omdöme om.


def test_lunchbox_never_hides_a_planned_lunch():
    entries = [{"datum": day(1), "maltid": "middag", "ratt": {**dish("1-middag", "A"), "matlador": 1}},
               {"datum": day(2), "maltid": "lunch", "ratt": dish("2-lunch", "B")}]
    assert with_boxes(entries) == entries and with_boxes(entries[:1])[1]["datum"] == day(2)


def test_new_days_keep_the_approved_ones(client, member, app, lager):
    prepare(client)
    plan(client, app, dag=[day(1), day(3)], lada=[day(1)], matlador="1")
    approve(client, app)
    plan(client, app, dag=[day(2), day(3)])
    text = member.get("/").text
    assert "Redan planerat" in text and f'href="/maltid/{day(1)}/middag"' in text
    assert f'href="/maltid/{day(3)}/middag"' not in text  # Den dagen har ett nytt förslag.
    assert "1 matlåda från dagen före" in text
    shown = member.get(f"/maltid/{day(1)}/middag")
    assert "Rätt 1 1-middag" in shown.text and "<form" not in shown.text
    assert member.get(f"/maltid/{day(2)}/middag").status_code == member.get("/maltid/fel/middag").status_code - 18 == 404
    approve(client, app)
    assert [e["datum"] for e in Kalender(lager).entries()] == [day(1), day(2), day(3)]


def test_calendar_suggests_the_next_free_days(client, app):
    prepare(client)
    first = (TODAY + timedelta(days=1)).isoformat()
    plan(client, app, dag=[first])
    approve(client, app)
    text = client.get("/").text
    picked = [part.split('"')[0] for part in text.split('name="dag" value="')[1:] if "checked" in part.split(">")[0]]
    assert picked == [(TODAY + timedelta(days=n)).isoformat() for n in (2, 3)] and "har redan mat" in text


def test_finished_dishes_are_kept_when_the_ai_gives_up(client, app, lager, fake_ai):
    """Tio dagar är två frågor till AI:n. Den andra går inte att använda."""
    prepare(client)
    plan(client, app, dag=[day(9)])
    approve(client, app)
    bad = [dish("8-middag", "Ett", utrustning="ugn")]
    fake_ai.answers = [[dish(f"{n}-middag", f"Rätt {n}") for n in range(1, 8)], bad, bad, bad]
    error = plan(client, app, dag=[day(n) for n in range(1, 11)])
    assert "Bara 7 av 10 måltider blev klara." in error and error in client.get("/").text.replace("&#39;", "'")
    assert slots(lager) == [f"{n}-middag" for n in range(1, 8)] and lager.value("plan")["dagar"] == list(range(1, 8))
    approve(client, app)  # Dagen som blev utan förslag har kvar maten som redan var godkänd.
    assert [e["datum"] for e in Kalender(lager).entries()] == [day(n) for n in (*range(1, 8), 9)]


def test_nothing_is_saved_when_no_dish_is_finished(client, app, lager, fake_ai):
    prepare(client)
    fake_ai.answers = [[]] * 3
    assert "AI:n hittade inte rätter" in plan(client, app) and not lager.value("plan")


def test_the_ai_is_told_what_was_wrong(client, app, lager, fake_ai):
    prepare(client, days="1")
    fake_ai.answers = [[dish("1-middag", "Ett", steg=[])], [dish("1-middag", "Två")]]
    assert plan(client, app) == "" and "- steg: List should have at least 1 item" in fake_ai.prompts[1]


def test_salt_to_taste_does_not_stop_the_dish(client, app, lager, fake_ai):
    prepare(client, days="1")
    salt = ingredient("salt", 0, pantry=True)
    fake_ai.answers = [[dish("1-middag", "Ett", ingredient("nötfärs"), salt, beskrivning="x" * 500)]]
    assert plan(client, app) == ""
    only, = lager.value("plan")["ratter"]
    assert only["ingredienser"][1]["mangd"] == 1 and len(only["beskrivning"]) == 400


def test_two_changes_at_once_are_both_kept(client, app, lager):
    prepare(client)
    plan(client, app)
    week, plan_id = app.state.tjanster.week, lager.value("plan")["id"]

    def rename(slot):
        week.change(plan_id, lambda dishes: [{**d, "titel": "Bytt"} if d["plats"] == slot else d for d in dishes])

    with ThreadPoolExecutor(2) as pool:
        list(pool.map(rename, slots(lager)))
    assert [d["titel"] for d in lager.value("plan")["ratter"]] == ["Bytt", "Bytt"]


@pytest.fixture
def busy(app):
    """Ett arbete som pågår tills testet säger till."""
    done = threading.Event()
    assert app.state.jobb.start("Hämtar priser", done.wait)
    yield done
    done.set()
    wait(app)


def test_a_tap_during_other_work_is_explained(client, app, lager, fake_ai):
    prepare(client)
    plan(client, app)
    approve(client, app)
    done = threading.Event()
    app.state.jobb.start("Hämtar priser", done.wait)
    for path in ("/veckoplan/godkann", f"/maltid/{START}/middag/lagat", "/ratt/1-middag/byt", "/erbjudanden/i-forvag"):
        response = client.post(path)
        assert response.status_code == 409 and "Appen håller på med något annat." in response.text, path
    done.set()
    wait(app)
    assert client.post(f"/maltid/{START}/middag/lagat").status_code == 200


def test_the_same_tap_twice_is_one_job(client, app, lager, busy):
    jobb = app.state.jobb
    assert jobb.start("Hämtar priser", busy.wait) and not jobb.start("Annat", busy.is_set)


def test_what_runs_out_during_other_work_is_added_afterwards(client, app, lager, busy):
    client.post("/skafferi/alltid", data={"vara": "Pasta", "minst": "500", "enhet": "g"})
    assert not lager.shopping()
    busy.set()
    wait(app)
    assert [i["name"] for i in lager.shopping()] == ["Pasta"]
