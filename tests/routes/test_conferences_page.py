from datetime import date

from freezegun import freeze_time

from confetti.app import create_app
from confetti.models import Conference, TalkEntry, TalkStatus, YearEntry


@freeze_time("2026-12-03")
def test_timeline_header_counts_shortlisted_apart_from_submitted(monkeypatch):
    conferences = [
        Conference(
            filename="test.yaml",
            name=f"FakeConf {status}",
            city="Test",
            country="Netherlands",
            website="https://example.com",
            years={
                2027: YearEntry(
                    conference_start=date(2027, 6, 3), talks=[TalkEntry(talk="talk-a", status=status, title="Talk A")]
                )
            },
        )
        for status in (TalkStatus.shortlisted, TalkStatus.submitted)
    ]
    monkeypatch.setattr("confetti.routes.conferences.load_and_validate_conferences", lambda: (conferences, []))
    client = create_app().test_client()

    result = client.get("/conferences").get_data(as_text=True)

    assert "0 accepted · 1 shortlisted · 1 submitted · 0 planned" in result
