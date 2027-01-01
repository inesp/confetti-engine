from confetti import google
from confetti.models import Trip, YearEntry


def fill_in_flights(trip: Trip, entry: YearEntry, airport_km: float | None = None) -> Trip:
    """Add the missing flights or trains from my calendar, and the drive to them. What I typed stays."""
    if not entry.conference_start or (trip.flight_out and trip.flight_home and trip.is_flight):
        return trip
    found = google.fetch_trip(entry.conference_start, entry.conference_end or entry.conference_start)
    if found is None or (found.is_flight and not trip.is_flight):
        return trip
    filled = trip.model_copy(
        update={
            "flight_out": trip.flight_out or found.flight_out,
            "flight_home": trip.flight_home or found.flight_home,
            "is_flight": found.is_flight,
            "station_there": trip.station_there or found.station_there,
            "station_home": trip.station_home or found.station_home,
        }
    )
    if found.flight_out:
        minutes, my_car, km = _drive(
            (trip.drive_there_minutes, trip.my_car_there, trip.km_there),
            (found.drive_there_minutes, airport_km if found.is_flight else found.km_there),
            airport_km,
        )
        before = found.minutes_before if trip.minutes_before is None else trip.minutes_before
        filled = filled.model_copy(
            update={
                "minutes_before": before,
                "drive_there_minutes": minutes,
                "my_car_there": my_car,
                "km_there": km,
            }
        )
    if found.flight_home:
        minutes, my_car, km = _drive(
            (trip.drive_home_minutes, trip.my_car_home, trip.km_home),
            (found.drive_home_minutes, airport_km if found.is_flight else found.km_home),
            airport_km,
        )
        filled = filled.model_copy(update={"drive_home_minutes": minutes, "my_car_home": my_car, "km_home": km})
    return filled


def _drive(
    typed: tuple[int | None, bool | None, float | None],
    found: tuple[int | None, float | None],
    airport_km: float | None,
) -> tuple[int | None, bool | None, float | None]:
    """The minutes, "with my car" and km. The form starts with the airport's, so those don't count as typed."""
    minutes, my_car, km = typed
    if minutes is not None or km not in (None, airport_km):
        return typed
    found_minutes, found_km = found
    if my_car is False:
        return found_minutes, False, None
    # My car is the default, but without the km it's better to leave it unanswered.
    return found_minutes, my_car or (True if found_km else None), found_km
