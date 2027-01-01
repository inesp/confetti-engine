"""How long and how far it is from home to the places my trips start from, from travel_defaults.yaml."""

from functools import lru_cache

import yaml
from pydantic import BaseModel, ConfigDict

from confetti.constants import AT_AIRPORT_BEFORE_FLIGHT, HOME_TO_AIRPORT, MINUTE, TRAVEL_DEFAULTS_FILE


class PlaceDefaults(BaseModel):
    model_config = ConfigDict(extra="forbid")

    drive_minutes: int = HOME_TO_AIRPORT // MINUTE
    km: float | None = None  # one way
    minutes_before: int = 0  # how long before departure I want to be there


class AirportDefaults(PlaceDefaults):
    minutes_before: int = AT_AIRPORT_BEFORE_FLIGHT // MINUTE


class TravelDefaults(BaseModel):
    model_config = ConfigDict(extra="forbid")

    airport: AirportDefaults = AirportDefaults()
    stations: dict[str, PlaceDefaults] = {}  # named as the calendar spells them


def load_travel_defaults() -> TravelDefaults:
    """Read again whenever the file changes, so editing it needs no restart."""
    if not TRAVEL_DEFAULTS_FILE.exists():
        return TravelDefaults()
    stat = TRAVEL_DEFAULTS_FILE.stat()
    return _parse(TRAVEL_DEFAULTS_FILE, stat.st_mtime_ns, stat.st_size)


@lru_cache(maxsize=1)
def _parse(path, _mtime_ns: int, _size: int) -> TravelDefaults:
    return TravelDefaults.model_validate(yaml.safe_load(path.read_text()) or {})
