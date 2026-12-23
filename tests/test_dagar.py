"""Dagarna i kalendern, matlådor till lunchen dagen efter och det som redan är planerat."""

from datetime import timedelta

import pytest

from app import planering
from app.kalender import Kalender, plan_dates, with_boxes
from tests.conftest import START, TODAY, dish, wait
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
