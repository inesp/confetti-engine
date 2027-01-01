from datetime import date, datetime

import pytest

from confetti.models import Trip, YearEntry
from confetti.trip_flights import fill_in_flights

_ENTRY = YearEntry(conference_start=date(2026, 4, 14), conference_end=date(2026, 4, 16))
_TIMES = {"flight_out": datetime(2026, 4, 14, 8, 20), "flight_home": datetime(2026, 4, 16, 18, 10)}
_AIRPORT_CAR = {"my_car_there": True, "km_there": 25, "my_car_home": True, "km_home": 25}
_STATION_DRIVE = {"drive_there_minutes": 90, "km_there": 110, "drive_home_minutes": 90, "km_home": 110}


@pytest.fixture
def calendar(monkeypatch):
    def _set(trip):
        monkeypatch.setattr("confetti.google.fetch_trip", lambda start, end: trip)

    return _set


def test_a_flight_from_home_gets_the_usual_km(calendar):
    calendar(Trip(**_TIMES))
    result = fill_in_flights(Trip(), _ENTRY, airport_km=25)
    assert result == Trip(**_TIMES, **_AIRPORT_CAR)


def test_a_train_replaces_the_airport_drive_i_did_not_change(calendar):
    calendar(Trip(**_TIMES, **_STATION_DRIVE, is_flight=False))
    result = fill_in_flights(Trip(**_AIRPORT_CAR), _ENTRY, airport_km=25)
    assert result == Trip(**_TIMES, **_STATION_DRIVE, my_car_there=True, my_car_home=True, is_flight=False)


def test_a_saved_train_gets_its_drive_corrected(calendar):
    calendar(Trip(**_TIMES, **_STATION_DRIVE, is_flight=False))
    result = fill_in_flights(Trip(**_TIMES, **_AIRPORT_CAR, is_flight=False), _ENTRY, airport_km=25)
    assert (result.drive_there_minutes, result.km_there) == (90, 110)


def test_the_airport_km_are_cleared_when_the_station_km_are_unknown(calendar):
    calendar(Trip(**_TIMES, drive_there_minutes=90, drive_home_minutes=90, is_flight=False))
    result = fill_in_flights(Trip(**_AIRPORT_CAR), _ENTRY, airport_km=25)
    assert (result.km_there, result.km_home) == (None, None)


def test_a_drive_i_typed_stays(calendar):
    calendar(Trip(**_TIMES, **_STATION_DRIVE, is_flight=False))
    typed = Trip(drive_there_minutes=60, my_car_there=True, km_there=80, drive_home_minutes=0, my_car_home=False)
    result = fill_in_flights(typed, _ENTRY, airport_km=25)
    assert result == typed.model_copy(update={**_TIMES, "is_flight": False})


def test_a_drive_with_somebody_else_gets_no_km(calendar):
    calendar(Trip(**_TIMES, **_STATION_DRIVE, is_flight=False))
    result = fill_in_flights(Trip(my_car_there=False, my_car_home=False), _ENTRY, airport_km=25)
    assert (result.drive_there_minutes, result.my_car_there, result.km_there) == (90, False, None)


def test_a_train_gets_the_time_at_its_station(calendar):
    calendar(Trip(**_TIMES, minutes_before=30, is_flight=False))
    result = fill_in_flights(Trip(**_AIRPORT_CAR), _ENTRY, airport_km=25).minutes_before
    assert result == 30


def test_the_time_before_i_typed_stays(calendar):
    calendar(Trip(**_TIMES, minutes_before=30, is_flight=False))
    result = fill_in_flights(Trip(minutes_before=15), _ENTRY, airport_km=25).minutes_before
    assert result == 15


def test_a_saved_train_gets_the_name_of_its_station(calendar):
    calendar(Trip(**_TIMES, station_there="Utrecht", station_home="Utrecht", is_flight=False))
    result = fill_in_flights(Trip(**_TIMES, is_flight=False), _ENTRY)
    assert (result.station_there, result.station_home) == ("Utrecht", "Utrecht")
