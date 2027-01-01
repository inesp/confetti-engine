from datetime import datetime

import pytest

from confetti import travel_defaults
from confetti.models import Trip
from confetti.travel_defaults import AirportDefaults, PlaceDefaults, load_travel_defaults

_YAML = """
airport: {drive_minutes: 45, km: 25, minutes_before: 90}
stations:
  Utrecht: {drive_minutes: 50, km: 60, minutes_before: 30}
"""


@pytest.fixture
def defaults_file(tmp_path, monkeypatch):
    path = tmp_path / "travel_defaults.yaml"
    monkeypatch.setattr(travel_defaults, "TRAVEL_DEFAULTS_FILE", path)
    return path


def test_works_without_a_file(defaults_file):
    result = load_travel_defaults().airport
    assert result == AirportDefaults(drive_minutes=30, km=None, minutes_before=120)


def test_reads_the_stations(defaults_file):
    defaults_file.write_text(_YAML)
    result = load_travel_defaults().stations
    assert result == {"Utrecht": PlaceDefaults(drive_minutes=50, km=60, minutes_before=30)}


def test_an_edited_file_counts_without_a_restart(defaults_file):
    defaults_file.write_text(_YAML)
    load_travel_defaults()
    defaults_file.write_text(_YAML.replace("km: 25", "km: 4000"))
    result = load_travel_defaults().airport.km
    assert result == 4000


def test_a_flight_starts_with_the_airport_defaults(defaults_file):
    defaults_file.write_text(_YAML)
    result = Trip(flight_out=datetime(2026, 4, 14, 10)).start
    assert result == datetime(2026, 4, 14, 7, 45)
