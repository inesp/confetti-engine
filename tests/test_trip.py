from datetime import datetime

import pytest

from confetti.models import Trip


def test_trip_starts_two_and_a_half_hours_before_the_flight():
    trip = Trip(flight_out=datetime(2026, 3, 10, 8, 15))
    result = trip.start
    assert result == datetime(2026, 3, 10, 5, 45)


def test_trip_ends_half_an_hour_after_landing():
    trip = Trip(flight_home=datetime(2026, 3, 13, 14, 20))
    result = trip.end
    assert result == datetime(2026, 3, 13, 14, 50)


def test_a_train_skips_the_time_at_the_airport():
    trip = Trip(flight_out=datetime(2026, 4, 14, 8, 20), flight_home=datetime(2026, 4, 16, 18, 10), is_flight=False)
    result = (trip.start, trip.end)
    assert result == (datetime(2026, 4, 14, 7, 50), datetime(2026, 4, 16, 18, 40))


def test_no_drive_when_going_by_car_the_whole_way():
    trip = Trip(flight_out=datetime(2026, 4, 14, 7), is_flight=False, drive_there_minutes=0)
    result = trip.start
    assert result == datetime(2026, 4, 14, 7)


def test_drive_there_and_drive_home_can_differ():
    trip = Trip(
        flight_out=datetime(2026, 3, 10, 8, 15),
        flight_home=datetime(2026, 3, 13, 14, 20),
        drive_there_minutes=45,
        drive_home_minutes=90,
    )
    result = (trip.start, trip.end)
    assert result == (datetime(2026, 3, 10, 5, 30), datetime(2026, 3, 13, 15, 50))


def test_time_away_is_readable():
    trip = Trip(
        is_flight=False,
        drive_there_minutes=0,
        drive_home_minutes=0,
        flight_out=datetime(2026, 9, 8, 6, 0),
        flight_home=datetime(2026, 9, 11, 17, 15),
    )
    result = trip.time_away
    assert result == "3 days 11h 15min (83h 15min)"


def test_time_away_under_a_day():
    trip = Trip(
        is_flight=False,
        drive_there_minutes=0,
        drive_home_minutes=0,
        flight_out=datetime(2026, 9, 8, 6, 0),
        flight_home=datetime(2026, 9, 8, 19, 5),
    )
    result = trip.time_away
    assert result == "13h 05min"


def test_no_time_away_while_the_way_home_is_missing():
    trip = Trip(is_flight=False, drive_there_minutes=0, drive_home_minutes=0, flight_out=datetime(2026, 9, 8, 6, 0))
    result = trip.time_away
    assert result is None


@pytest.mark.parametrize(
    ("trip", "expected"),
    [
        (Trip(), 0),
        (Trip(my_car_there=True, km_there=30), 30),
        (Trip(my_car_there=True, km_there=30, my_car_home=True, km_home=100), 130),
        (Trip(km_there=30), 0),
        (Trip(my_car_there=True), 0),
    ],
)
def test_car_km_counts_only_the_drives_with_my_car(trip, expected):
    result = trip.car_km
    assert result == expected


def test_a_train_can_have_time_at_the_station():
    trip = Trip(flight_out=datetime(2026, 4, 14, 8, 20), is_flight=False, drive_there_minutes=50, minutes_before=30)
    result = trip.start
    assert result == datetime(2026, 4, 14, 7, 0)


def test_time_away_leaves_out_zero_minutes():
    trip = Trip(flight_out=datetime(2026, 9, 8, 10, 30), flight_home=datetime(2026, 9, 11, 17, 30))
    result = trip.time_away
    assert result == "3 days 10h (82h)"
