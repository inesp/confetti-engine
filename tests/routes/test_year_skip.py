from datetime import date

from freezegun import freeze_time

from confetti.app import create_app
from confetti.conference_view import KanbanColumn, Urgency, build_timeline
from confetti.models import Conference, YearEntry


def _conf(name: str, years: dict[int, YearEntry | None]) -> Conference:
    return Conference(
        filename="test.yaml",
        name=name,
        city="Test",
        country="Netherlands",
        website="https://example.com",
        years=years,
    )


@freeze_time("2026-07-09")
def test_skipped_edition_is_marked_skipped():
    conf = _conf("Conf", {2026: YearEntry(conference_start=date(2026, 10, 1), skip=True)})
    result = build_timeline([conf])[0]
    assert result.skipped is True


@freeze_time("2026-07-09")
def test_skipped_edition_drops_out_of_action_lists():
    conf = _conf("Conf", {2026: YearEntry(conference_start=date(2026, 10, 1), skip=True)})
    result = build_timeline([conf])[0]
    assert result.urgency == Urgency.past


@freeze_time("2026-07-09")
def test_unskipped_edition_stays_active():
    conf = _conf("Conf", {2026: YearEntry(conference_start=date(2026, 10, 1))})
    result = build_timeline([conf])[0]
    assert result.kanban_column != KanbanColumn.past


def test_year_skip_from_list_page_returns_to_list(monkeypatch):
    monkeypatch.setattr("confetti.routes.conferences.load_and_validate_conferences", lambda: ([], []))
    client = create_app().test_client()

    result = client.post(
        "/conferences/Conf/update-year-skip", data={"year": "2026", "skip": "true", "from_page": "index"}
    )

    assert result.headers["Location"] == "/conferences"
