from datetime import date, datetime

import pytest

from confetti.models import (
    Booker,
    Booking,
    BookingStatus,
    Conference,
    TalkEntry,
    TalkStatus,
    Travel,
    Trip,
    YearEntry,
)
from confetti.views.travel import TravelNag, travel_nags

TODAY = date(2026, 10, 4)


def _conf(
    travel: Travel | None,
    conference_start: date = date(2026, 11, 12),
    talk_status: TalkStatus = TalkStatus.accepted,
) -> Conference:
    return Conference(
        filename="test.yaml",
        name="Fauxcon",
        city="Faux City",
        country="Netherlands",
        website="https://example.com",
        years={
            2026: YearEntry(
                conference_start=conference_start,
                talks=[TalkEntry(talk="estimation", status=talk_status)],
                travel=travel,
            )
        },
    )


def _done() -> Booking:
    return Booking(status=BookingStatus.done)


def test_missing_travel_nags_to_book_both():
    result = travel_nags([_conf(None)], TODAY)
    assert result == [
        TravelNag("Fauxcon", 2026, "flight", "Book the flight", date(2026, 11, 12)),
        TravelNag("Fauxcon", 2026, "hotel", "Book the hotel", date(2026, 11, 12)),
    ]


def test_todo_far_away_stays_quiet():
    result = travel_nags([_conf(None, conference_start=date(2027, 3, 1))], TODAY)
    assert result == []


def test_not_accepted_stays_quiet():
    result = travel_nags([_conf(None, talk_status=TalkStatus.submitted)], TODAY)
    assert result == []


def test_past_conference_only_nags_about_trip_times():
    result = travel_nags([_conf(None, conference_start=date(2026, 10, 1))], TODAY)
    assert result == [TravelNag("Fauxcon", 2026, "trip", "Add the flight times", date(2026, 10, 1))]


def test_done_stays_quiet():
    result = travel_nags([_conf(Travel(flight=_done(), hotel=_done()))], TODAY)
    assert result == []


def test_organizer_todo_is_my_move():
    flight = Booking(by=Booker.organizer, status=BookingStatus.todo, note="send travel details")
    result = travel_nags([_conf(Travel(flight=flight, hotel=_done()))], TODAY)
    assert result == [
        TravelNag(
            "Fauxcon",
            2026,
            "flight",
            "Your move on the flight, the organizers book it",
            date(2026, 11, 12),
            "send travel details",
        )
    ]


def test_waiting_before_ping_date_stays_quiet():
    flight = Booking(by=Booker.organizer, status=BookingStatus.waiting, ping_on=date(2026, 10, 8))
    result = travel_nags([_conf(Travel(flight=flight, hotel=_done()))], TODAY)
    assert result == []


def test_waiting_on_ping_date_nags_to_ping():
    flight = Booking(by=Booker.organizer, status=BookingStatus.waiting, ping_on=TODAY)
    result = travel_nags([_conf(Travel(flight=flight, hotel=_done()))], TODAY)
    assert result == [
        TravelNag("Fauxcon", 2026, "flight", "Ping the organizers about the flight", date(2026, 11, 12)),
    ]


def test_ping_date_nags_even_when_conference_is_far():
    flight = Booking(by=Booker.organizer, status=BookingStatus.waiting, ping_on=TODAY)
    conf = _conf(Travel(flight=flight, hotel=_done()), conference_start=date(2027, 3, 1))
    result = travel_nags([conf], TODAY)
    assert result == [
        TravelNag("Fauxcon", 2026, "flight", "Ping the organizers about the flight", date(2027, 3, 1)),
    ]


def test_waiting_without_ping_date_nags():
    flight = Booking(by=Booker.organizer, status=BookingStatus.waiting)
    result = travel_nags([_conf(Travel(flight=flight, hotel=_done()))], TODAY)
    assert result == [
        TravelNag("Fauxcon", 2026, "flight", "Waiting on the flight with no ping date", date(2026, 11, 12)),
    ]


def _attended(trip: Trip | None) -> Conference:
    entry = YearEntry(
        conference_start=date(2026, 11, 18),
        conference_end=date(2026, 11, 19),
        talks=[TalkEntry(talk="impacts", status=TalkStatus.accepted)],
        trip=trip,
    )
    return Conference(
        filename="test.yaml",
        name="Attended",
        city="Test",
        country="Netherlands",
        website="https://example.com",
        years={2026: entry},
    )


_OUT = datetime(2026, 11, 17, 10, 40)
_HOME = datetime(2026, 11, 20, 18, 15)


@pytest.mark.parametrize(
    ("trip", "expected"),
    [
        (None, ["Add the flight times"]),
        (Trip(flight_out=_OUT), ["Add the flight home"]),
        (Trip(flight_home=_HOME), ["Add the flight there"]),
        (Trip(flight_out=_OUT, flight_home=_HOME), []),
        (Trip(is_flight=False, drive_there_minutes=0, drive_home_minutes=0, flight_out=_OUT, flight_home=_HOME), []),
    ],
)
def test_nags_about_missing_trip_times_after_the_conference(trip, expected):
    nags = travel_nags([_attended(trip)], date(2026, 11, 20))
    result = [nag.message for nag in nags]
    assert result == expected


@pytest.mark.parametrize("today", [date(2026, 11, 19), date(2027, 11, 20)])
def test_no_trip_time_nag_during_the_conference_or_a_year_later(today):
    nags = travel_nags([_attended(None)], today)
    result = [nag.message for nag in nags if "Add the" in nag.message]
    assert result == []


def test_ignored_trip_times_do_not_nag():
    conf = _attended(None)
    entry = conf.years[2026]
    assert entry is not None
    entry.ignore_trip_times = True
    result = travel_nags([conf], date(2026, 11, 20))
    assert result == []
