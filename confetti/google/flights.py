import re
from collections.abc import Iterable, Mapping
from datetime import date, datetime, timedelta
from types import MappingProxyType
from zoneinfo import ZoneInfo

import requests

from confetti.constants import (
    CALENDAR_TIMEZONE,
    FLIGHT_SEARCH_WINDOW,
    HOME_AIRPORT_CITY,
    HOME_AIRPORT_CODE,
)
from confetti.google.auth import get_credentials
from confetti.google.calendar_sync import _BASE_URL, get_selected_calendar_id
from confetti.models import Trip
from confetti.travel_defaults import PlaceDefaults, load_travel_defaults

# Gmail writes "Flight to Vienna (XX 101)" with the departure airport as the location,
# airlines write "Your flight from LJU to VIE".
_FLIGHT = re.compile(r"\bflight\b", re.IGNORECASE)
_LEAVES_HOME = re.compile(rf"\bfrom {HOME_AIRPORT_CODE}\b", re.IGNORECASE)
_HOME_IN_LOCATION = re.compile(rf"\b{HOME_AIRPORT_CODE}\b")
_LANDS_HOME = re.compile(rf"\bto ({HOME_AIRPORT_CODE}|{HOME_AIRPORT_CITY})\b", re.IGNORECASE)

# Gmail writes "Train to Berlin" with the station as the location, I write "Berlin - Utrecht".
# {stations} are the ones in travel_defaults.yaml.
_TRAIN = re.compile(r"^train to\b", re.IGNORECASE)
_STATION_IN_LOCATION = r"\b({stations})\b"
_TRAIN_LANDS_HOME = r"^train to ({stations})\b|^[\w. ]+ [-–→] ({stations})$"
_TRAIN_LEAVES_HOME = r"^({stations}) [-–→] [\w. ]+$"


def _flight_leg(summary: str, location: str) -> tuple[str, str] | None:
    """Whether a flight leaves home ("out") or brings me back ("home"), and the airport."""
    if not _FLIGHT.search(summary):
        return None
    if _LANDS_HOME.search(summary):
        return "home", HOME_AIRPORT_CITY
    if _LEAVES_HOME.search(summary) or _HOME_IN_LOCATION.search(location):
        return "out", HOME_AIRPORT_CITY
    return None


def _train_leg(summary: str, location: str, station_names: Iterable[str]) -> tuple[str, str] | None:
    """The same for a train, and the station."""
    stations = "|".join(re.escape(name) for name in station_names)
    if not stations:
        return None

    def _search(pattern: str, text: str) -> re.Match[str] | None:
        return re.search(pattern.replace("{stations}", stations), text, re.IGNORECASE)

    if match := _search(_TRAIN_LANDS_HOME, summary):
        return "home", match[1] or match[2]
    match = _search(_TRAIN_LEAVES_HOME, summary)
    if match is None and _TRAIN.search(summary):
        match = _search(_STATION_IN_LOCATION, location)
    return ("out", match[1]) if match else None


def find_trip(
    events: list[dict],
    conference_start: date,
    conference_end: date,
    stations: Mapping[str, PlaceDefaults] = MappingProxyType({}),
) -> Trip | None:
    """How I got to a conference and back: by plane, or by train when there are no flights."""
    for is_flight in (True, False):
        departures: dict[datetime, str] = {}
        arrivals: dict[datetime, str] = {}
        for event in events:
            start, end = _local_time(event.get("start")), _local_time(event.get("end"))
            if start is None or end is None:
                continue
            summary, location = (event.get("summary") or "").strip(), event.get("location") or ""
            leg = _flight_leg(summary, location) if is_flight else _train_leg(summary, location, stations)
            if leg is None:
                continue
            way, place = leg
            if way == "out":
                departures[start] = place
            else:
                arrivals[end] = place

        out = _pick_departure(list(departures), conference_start, conference_end)
        home = _pick_arrival(
            [time for time in arrivals if out is None or time > out], conference_start, conference_end
        )
        if not out and not home:
            continue
        trip = Trip(flight_out=out, flight_home=home, is_flight=is_flight)
        if is_flight:
            return trip
        names = {name.casefold(): name for name in stations}
        drives: dict[str, str | float | None] = {}
        if out:
            name = names[departures[out].casefold()]
            drives |= {
                "station_there": name,
                "minutes_before": stations[name].minutes_before,
                "drive_there_minutes": stations[name].drive_minutes,
                "km_there": stations[name].km,
            }
        if home:
            name = names[arrivals[home].casefold()]
            drives |= {
                "station_home": name,
                "drive_home_minutes": stations[name].drive_minutes,
                "km_home": stations[name].km,
            }
        return trip.model_copy(update=drives)
    return None


def _pick_departure(times: list[datetime], conference_start: date, conference_end: date) -> datetime | None:
    """The last one before the conference starts. If there is none I came later, so the first one during it."""
    earliest = conference_start - FLIGHT_SEARCH_WINDOW
    before = [time for time in times if earliest <= time.date() <= conference_start]
    during = [time for time in times if conference_start < time.date() <= conference_end]
    return max(before, default=None) or min(during, default=None)


def _pick_arrival(times: list[datetime], conference_start: date, conference_end: date) -> datetime | None:
    """The first one once the conference ends. If there is none I left early, so the last one during it."""
    latest = conference_end + FLIGHT_SEARCH_WINDOW
    after = [time for time in times if conference_end <= time.date() <= latest]
    during = [time for time in times if conference_start <= time.date() < conference_end]
    return min(after, default=None) or max(during, default=None)


def fetch_trip(conference_start: date, conference_end: date) -> Trip | None:
    """Look for the flights or trains in my main calendar and in the one confetti syncs to."""
    creds = get_credentials()
    if not creds:
        return None

    calendar_ids = ["primary"]
    selected_calendar_id = get_selected_calendar_id()
    if selected_calendar_id:
        calendar_ids.append(selected_calendar_id)

    events: list[dict] = []
    for calendar_id in calendar_ids:
        response = requests.get(
            f"{_BASE_URL}/calendars/{calendar_id}/events",
            headers={"Authorization": f"Bearer {creds.token}"},
            params={
                "timeMin": f"{conference_start - FLIGHT_SEARCH_WINDOW}T00:00:00Z",
                "timeMax": f"{conference_end + FLIGHT_SEARCH_WINDOW + timedelta(days=1)}T00:00:00Z",
                "singleEvents": "true",
                "maxResults": "2500",
            },
            timeout=15,
        )
        response.raise_for_status()
        events.extend(response.json().get("items", []))
    return find_trip(events, conference_start, conference_end, load_travel_defaults().stations)


def _local_time(moment: dict | None) -> datetime | None:
    """All-day events have no dateTime, so they are never a flight."""
    if not moment or "dateTime" not in moment:
        return None
    return datetime.fromisoformat(moment["dateTime"]).astimezone(ZoneInfo(CALENDAR_TIMEZONE)).replace(tzinfo=None)
