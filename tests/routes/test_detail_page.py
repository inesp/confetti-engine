import re
from datetime import date

from freezegun import freeze_time

from confetti.app import create_app
from confetti.models import Cfp, Conference, TalkEntry, TalkStatus, YearEntry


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


def test_presumed_cfp_dates_are_day_first(monkeypatch):
    cfp = Cfp(url=None, site=None, formats=None, notes=None, presumed_open="02-29", presumed_close="06-01")
    conf = Conference(
        filename="test.yaml",
        name="FakeConf",
        city="Test",
        country="Netherlands",
        website="https://example.com",
        cfp=cfp,
    )
    response = _client(monkeypatch, conf).get("/conferences/FakeConf")
    result = "presumed 29 Feb to 01 Jun" in response.get_data(as_text=True)
    assert result is True


def _client_with_past_edition(monkeypatch):
    past = YearEntry(
        conference_start=date(2026, 6, 3),
        conference_end=date(2026, 6, 5),
        talks=[TalkEntry(talk="impacts", status=TalkStatus.accepted)],
    )
    conf = Conference(
        filename="test.yaml",
        name="FakeConf",
        city="Test",
        country="Netherlands",
        website="https://example.com",
        years={2027: YearEntry(conference_start=date(2027, 6, 3)), 2026: past},
    )
    return _client(monkeypatch, conf)


@freeze_time("2026-12-03")
def test_previous_years_are_collapsed(monkeypatch):
    page = _client_with_past_edition(monkeypatch).get("/conferences/FakeConf").get_data(as_text=True)
    result = re.findall(r"<details[^>]*>", page)
    assert result == ['<details data-year="2026">']


@freeze_time("2026-12-03")
def test_a_collapsed_year_still_shows_its_warning(monkeypatch):
    page = _client_with_past_edition(monkeypatch).get("/conferences/FakeConf").get_data(as_text=True)
    result = "Add the flight times" in page.split("<summary", 1)[-1].split("</summary>")[0]
    assert result is True


@freeze_time("2026-12-03")
def test_every_previous_year_is_its_own_block(monkeypatch):
    edition = YearEntry(talks=[TalkEntry(talk="impacts", status=TalkStatus.rejected)])
    conf = Conference(
        filename="test.yaml",
        name="FakeConf",
        city="Test",
        country="Netherlands",
        website="https://example.com",
        years={2027: YearEntry(conference_start=date(2027, 6, 3)), 2026: edition, 2025: edition},
    )
    page = _client(monkeypatch, conf).get("/conferences/FakeConf").get_data(as_text=True)
    result = re.findall(r'<div class="bg-white[^>]*>\s*<details data-year="(\d+)">', page)
    assert result == ["2026", "2025"]
