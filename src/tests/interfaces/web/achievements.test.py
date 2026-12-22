from datetime import datetime

import pytest

from miningcat.application import achievements, activity
from miningcat.infrastructure.persistence.achievement_repository import AchievementRepository
from miningcat.infrastructure.persistence.database import database
from miningcat.interfaces.web import app as web_app
from miningcat.interfaces.web.jobs import AppState

HEADERS = {"X-MiningCat": "1"}


@pytest.fixture
def client():
    app = web_app.create_app(AppState())
    app.testing = True
    return app.test_client()


def make_card(client, word="我們", **extra):
    body = {"language": "zh", "send": False, "fields": {"word": word, "definition": "we"}, **extra}
    return client.post("/api/cards", json=body, headers=HEADERS).get_json()["card"]


def new_popups(client):
    return client.post("/api/achievements/new", headers=HEADERS).get_json()["new"]


def test_off_by_default_the_home_page_asks(client):
    assert client.get("/api/preferences").get_json()["achievements"] == "ask"
    assert b'id="achievements-offer"' in client.get("/").data
    assert client.get("/api/achievements").get_json() == {"enabled": False}
    make_card(client)
    assert new_popups(client) == []
    with database.session() as conn:
        assert AchievementRepository(conn).count("card") == 0  # Nothing is recorded while they're off.


def test_turned_on_the_past_counts_and_only_the_highest_tier_pops_up(client):
    for word in ("一", "二", "三"):
        make_card(client, word)
    client.post("/api/preferences", json={"achievements": "on"}, headers=HEADERS)
    assert b'id="achievements-offer"' not in client.get("/").data
    popups = {item["key"]: item for item in new_popups(client)}
    assert popups["cards"]["tier"] == 1 and popups["cards"]["tier_name"] == "Bronze"
    assert popups["cards"]["tier_key"] == "Bronze"
    assert new_popups(client) == []  # Each popup is shown once.

    with database.session() as conn:
        repository = AchievementRepository(conn)
        for _ in range(100):
            repository.record("card", "zh", "clipboard")
    achievements.evaluate(force=True)
    assert [item["tier"] for item in new_popups(client) if item["key"] == "cards"] == [2]


def test_a_card_counts_its_origin_and_stays_counted_once_deleted(client):
    client.post("/api/preferences", json={"achievements": "on"}, headers=HEADERS)
    card = make_card(client, origin="clipboard", recommended=True)
    client.post(f"/api/cards/{card['id']}/delete", headers=HEADERS)
    with database.session() as conn:
        repository = AchievementRepository(conn)
        assert repository.details("card") == {"clipboard": 1}
        assert repository.count("card_recommended") == 1
    overview = client.get("/api/achievements").get_json()
    miner = next(
        item for category in overview["categories"] for item in category["achievements"] if item.get("key") == "cards"
    )
    assert (miner["tier"], miner["value"]) == (1, 1)
    assert overview["rank"]["points"] > 0


def test_the_tier_key_stays_in_english_in_every_interface_language(client):
    client.post("/api/preferences", json={"achievements": "on", "ui_language": "fr"}, headers=HEADERS)
    make_card(client)
    with database.session() as conn:
        repository = AchievementRepository(conn)
        for _ in range(100):
            repository.record("card", "zh", "clipboard")
    overview = client.get("/api/achievements").get_json()
    miner = next(
        item for category in overview["categories"] for item in category["achievements"] if item.get("key") == "cards"
    )
    assert (miner["tier_key"], miner["tier_name"]) == ("Silver", "Argent")


def test_once_records_a_detail_a_single_time(client):
    client.post("/api/preferences", json={"achievements": "on"}, headers=HEADERS)
    client.get("/settings/")
    client.get("/settings/")
    with database.session() as conn:
        assert AchievementRepository(conn).details("page") == {"pages.settings_page": 1}


def test_secret_achievements_stay_hidden_until_unlocked(client):
    client.post("/api/preferences", json={"achievements": "on"}, headers=HEADERS)
    secrets = next(
        category
        for category in client.get("/api/achievements").get_json()["categories"]
        if category["name"] == "Secrets"
    )
    assert all(item == {"key": item["key"], "secret": True} for item in secrets["achievements"])


def test_reviews_are_kept_for_when_anki_is_closed(client):
    client.post("/api/preferences", json={"achievements": "on"}, headers=HEADERS)
    activity.note_reviews(
        "zh", {datetime(2026, 1, day).date(): 10 for day in range(1, 8)}, datetime(2026, 1, 7).date(), 10, 0
    )
    values = achievements.metrics()
    assert values["review_streak"] == 7
    assert values["reviews"] == 70


def test_every_page_of_the_grand_tour_exists(client):
    assert set(achievements.PAGES) <= set(client.application.view_functions)


def test_the_side_menu_shows_the_achievements_once_turned_on(client):
    client.post("/api/profile", json={"language": "zh"}, headers=HEADERS)
    assert 'id="menu-achievements" hidden' in client.get("/").get_data(as_text=True)
    client.post("/api/preferences", json={"achievements": "on"}, headers=HEADERS)
    assert 'id="menu-achievements">' in client.get("/").get_data(as_text=True)
