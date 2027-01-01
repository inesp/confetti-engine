from datetime import date, datetime

import pytest

from confetti.google.flights import find_trip
from confetti.models import Trip
from confetti.travel_defaults import PlaceDefaults


def _event(summary: str, start: str, end: str, location: str | None = None) -> dict:
    return {"summary": summary, "start": {"dateTime": start}, "end": {"dateTime": end}, "location": location}


_OSLO = [
    _event("Flight to Vienna (XX 101)", "2026-03-10T08:15:00+01:00", "2026-03-10T09:10:00+01:00", "Ljubljana LJU"),
    _event("Flight to Oslo (XX 202)", "2026-03-10T10:30:00+01:00", "2026-03-10T12:50:00+01:00", "Vienna VIE"),
    _event("Flight to Vienna (XX 203)", "2026-03-13T09:00:00+01:00", "2026-03-13T11:15:00+01:00", "Oslo OSL"),
    _event("Flight to Ljubljana (XX 104)", "2026-03-13T13:25:00+01:00", "2026-03-13T14:20:00+01:00", "Vienna VIE"),
]


def test_takes_first_leg_out_and_last_leg_home():
    result = find_trip(_OSLO, date(2026, 3, 11), date(2026, 3, 12))
    assert result == Trip(flight_out=datetime(2026, 3, 10, 8, 15), flight_home=datetime(2026, 3, 13, 14, 20))


def test_reads_airline_events_without_a_location():
    events = [
        _event("Your flight from LJU to VIE", "2026-11-10T09:50:00+01:00", "2026-11-10T11:10:00+01:00"),
        _event("Your flight from VIE to LJU", "2026-11-14T17:20:00+01:00", "2026-11-14T18:40:00+01:00"),
    ]
    result = find_trip(events, date(2026, 11, 11), date(2026, 11, 13))
    assert result == Trip(flight_out=datetime(2026, 11, 10, 9, 50), flight_home=datetime(2026, 11, 14, 18, 40))


def test_converts_times_to_the_local_timezone(monkeypatch):
    monkeypatch.setattr("confetti.google.flights.CALENDAR_TIMEZONE", "Europe/Ljubljana")
    events = [_event("Your flight from LJU to VIE", "2026-11-10T08:50:00Z", "2026-11-10T10:10:00Z")]
    result = find_trip(events, date(2026, 11, 11), date(2026, 11, 13))
    assert result == Trip(flight_out=datetime(2026, 11, 10, 9, 50))


def test_flying_out_after_the_first_conference_day():
    events = [
        _event("Flight to Vienna", "2026-09-08T10:30:00+02:00", "2026-09-08T11:30:00+02:00", "Ljubljana LJU"),
        _event("Flight to Ljubljana", "2026-09-11T17:00:00+02:00", "2026-09-11T18:10:00+02:00", "Vienna VIE"),
    ]
    result = find_trip(events, date(2026, 9, 7), date(2026, 9, 11))
    assert result == Trip(flight_out=datetime(2026, 9, 8, 10, 30), flight_home=datetime(2026, 9, 11, 18, 10))


def test_ignores_flights_of_another_trip():
    result = find_trip(_OSLO, date(2026, 9, 7), date(2026, 9, 11))
    assert result is None


def test_ignores_other_events():
    events = [
        _event("Be at the airport", "2026-03-10T07:15:00+01:00", "2026-03-10T08:15:00+01:00", "Ljubljana LJU"),
        {"summary": "Flight to Vienna", "start": {"date": "2026-03-10"}, "end": {"date": "2026-03-11"}},
    ]
    result = find_trip(events, date(2026, 3, 11), date(2026, 3, 12))
    assert result is None


_BERLIN = [
    _event("Drive", "2026-04-14T06:30:00+02:00", "2026-04-14T08:00:00+02:00"),
    _event("Train to Berlin", "2026-04-14T08:20:00+02:00", "2026-04-14T09:20:00+02:00", "Utrecht C.le"),
    _event("Train to Berlin", "2026-04-14T08:20:00+02:00", "2026-04-14T12:10:00+02:00", "Utrecht C.le"),
    _event("Berlin - Utrecht", "2026-04-16T14:15:00+02:00", "2026-04-16T18:10:00+02:00"),
]
_BERLIN_TRIP = Trip(
    flight_out=datetime(2026, 4, 14, 8, 20), flight_home=datetime(2026, 4, 16, 18, 10), is_flight=False
)


@pytest.mark.parametrize(
    ("start", "end"), [(date(2026, 4, 15), date(2026, 4, 15)), (date(2026, 4, 13), date(2026, 4, 17))]
)
def test_finds_trains_around_or_during_the_conference(start, end):
    result = find_trip(_BERLIN, start, end, {"Utrecht": PlaceDefaults()})
    assert (result.flight_out, result.flight_home) == (_BERLIN_TRIP.flight_out, _BERLIN_TRIP.flight_home)


def test_flights_win_over_trains():
    train = _event("Train to Graz", "2026-03-10T06:00:00+01:00", "2026-03-10T07:00:00+01:00", "Ljubljana")
    result = find_trip([train, *_OSLO], date(2026, 3, 11), date(2026, 3, 12))
    assert result == Trip(flight_out=datetime(2026, 3, 10, 8, 15), flight_home=datetime(2026, 3, 13, 14, 20))


def test_ignores_trains_between_other_cities():
    events = [_event("Train to Lyon", "2026-08-20T08:15:00+02:00", "2026-08-20T09:15:00+02:00", "Paris Nord")]
    result = find_trip(events, date(2026, 8, 20), date(2026, 8, 21))
    assert result is None


def test_a_flight_before_the_start_wins_over_one_during_the_conference():
    events = [
        _event("Flight to Vienna", "2026-09-06T10:30:00+02:00", "2026-09-06T11:30:00+02:00", "Ljubljana LJU"),
        _event("Flight to Madrid", "2026-09-09T10:30:00+02:00", "2026-09-09T13:10:00+02:00", "Ljubljana LJU"),
    ]
    result = find_trip(events, date(2026, 9, 7), date(2026, 9, 11))
    assert result == Trip(flight_out=datetime(2026, 9, 6, 10, 30))


def test_a_flight_home_after_the_end_wins_over_one_during_the_conference():
    events = [
        _event("Flight to Ljubljana", "2026-09-08T10:30:00+02:00", "2026-09-08T11:30:00+02:00", "Vienna VIE"),
        _event("Flight to Ljubljana", "2026-09-11T17:00:00+02:00", "2026-09-11T18:10:00+02:00", "Vienna VIE"),
    ]
    result = find_trip(events, date(2026, 9, 7), date(2026, 9, 11))
    assert result == Trip(flight_home=datetime(2026, 9, 11, 18, 10))


def test_a_train_brings_the_drive_to_its_station():
    result = find_trip(
        _BERLIN,
        date(2026, 4, 14),
        date(2026, 4, 16),
        {"Utrecht": PlaceDefaults(drive_minutes=50, km=60, minutes_before=20)},
    )
    drives = {
        "station_there": "Utrecht",
        "station_home": "Utrecht",
        "minutes_before": 20,
        "drive_there_minutes": 50,
        "km_there": 60,
        "drive_home_minutes": 50,
        "km_home": 60,
    }
    assert result == _BERLIN_TRIP.model_copy(update=drives)
