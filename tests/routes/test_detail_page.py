from datetime import date

from freezegun import freeze_time

from confetti.app import create_app
from confetti.models import Conference, YearEntry


def _client(monkeypatch, conf: Conference):
    monkeypatch.setattr("confetti.routes.conferences.load_and_validate_conferences", lambda: ([conf], []))
    monkeypatch.setattr("confetti.routes.conferences.load_talks", lambda: [])
    return create_app().test_client()


@freeze_time("2026-12-03")
def test_detail_page_offers_plan_button_for_unplanned_edition(monkeypatch):
    conf = Conference(
        filename="test.yaml",
        name="FakeConf",
        city="Test",
        country="Netherlands",
        website="https://example.com",
        years={2027: YearEntry(conference_start=date(2027, 6, 3), conference_end=date(2027, 6, 5))},
    )
    client = _client(monkeypatch, conf)

    result = client.get("/conferences/FakeConf")

    assert (result.status_code, b"Plan 2027" in result.data) == (200, True)


@freeze_time("2026-12-03")
def test_detail_page_shows_planned_badge_for_planned_edition(monkeypatch):
    conf = Conference(
        filename="test.yaml",
        name="FakeConf",
        city="Test",
        country="Netherlands",
        website="https://example.com",
        years={2027: YearEntry(conference_start=date(2027, 6, 3), planned=True)},
    )
    client = _client(monkeypatch, conf)

    result = client.get("/conferences/FakeConf")

    assert (result.status_code, b"Planned 2027" in result.data) == (200, True)
