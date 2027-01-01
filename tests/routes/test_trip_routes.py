import re
from datetime import date, datetime, timedelta

import pytest
import yaml

from confetti.app import create_app
from confetti.google import TokenRefreshError
from confetti.models import Trip, TripNote

_YAML = """- name: FakeConf
  city: Faketown
  country: Netherlands
  website: https://example.com
  years:
    2026:
      conference_start: 2026-02-05
      conference_end: 2026-02-09
      talks:
      - talk: impacts
        status: accepted
        title: A Talk
"""
_TRIP = Trip(flight_out=datetime(2026, 2, 6, 10, 45), flight_home=datetime(2026, 2, 9, 22, 15))


@pytest.fixture
def conf_file(tmp_path, monkeypatch):
    monkeypatch.setattr("confetti.yaml.yaml_parser.CONFERENCES_DIR", tmp_path)
    monkeypatch.setattr("confetti.models.CONFERENCES_DIR", tmp_path)
    path = tmp_path / "fake.yaml"
    path.write_text(_YAML)
    return path


def _saved_trip(path):
    return yaml.safe_load(path.read_text())[0]["years"][2026].get("trip")


def test_saves_typed_flight_times(conf_file):
    form = {"year": "2026", "flight_out": "2026-02-06T10:45", "flight_home": "2026-02-09T22:15"}
    create_app().test_client().post("/conferences/FakeConf/update-trip", data=form)
    result = _saved_trip(conf_file)
    assert result == {"flight_out": datetime(2026, 2, 6, 10, 45), "flight_home": datetime(2026, 2, 9, 22, 15)}


def test_empty_form_removes_the_trip(conf_file):
    client = create_app().test_client()
    client.post("/conferences/FakeConf/update-trip", data={"year": "2026", "flight_out": "2026-02-06T10:45"})
    client.post("/conferences/FakeConf/update-trip", data={"year": "2026"})
    result = _saved_trip(conf_file)
    assert result is None


def test_find_flights_fills_accepted_conferences(conf_file, monkeypatch):
    monkeypatch.setattr("confetti.routes.past.google.fetch_trip", lambda start, end: _TRIP)
    create_app().test_client().post("/past/2026/find-flights")
    result = _saved_trip(conf_file)
    assert result == {"flight_out": datetime(2026, 2, 6, 10, 45), "flight_home": datetime(2026, 2, 9, 22, 15)}


def test_find_flights_keeps_what_i_typed(conf_file, monkeypatch):
    monkeypatch.setattr("confetti.routes.past.google.fetch_trip", lambda start, end: _TRIP)
    client = create_app().test_client()
    client.post("/conferences/FakeConf/update-trip", data={"year": "2026", "flight_out": "2026-02-05T07:00"})
    client.post("/past/2026/find-flights")
    result = _saved_trip(conf_file)
    assert result == {
        "flight_home": datetime(2026, 2, 9, 22, 15),
        "flight_out": datetime(2026, 2, 5, 7, 0),
    }


def test_find_flights_reports_an_expired_token(conf_file, monkeypatch):
    def _expired(start: date, end: date) -> Trip:
        raise TokenRefreshError("google_token.json")

    monkeypatch.setattr("confetti.routes.past.google.fetch_trip", _expired)
    response = create_app().test_client().post("/past/2026/find-flights", follow_redirects=True)
    result = b"google_token.json" in response.data
    assert result is True


def test_past_page_shows_my_own_year_note(conf_file):
    app = create_app()
    app.config["YEAR_NOTE"] = lambda past_confs: f"Note for {past_confs[0].conf.name}"
    response = app.test_client().get("/past")
    result = "Note for FakeConf" in response.get_data(as_text=True)
    assert result is True


def _summary(response) -> list[str]:
    """The texts of the time summary, in the order they are shown."""
    page = response.get_data(as_text=True)
    if "data-trip-summary" not in page:
        return []
    table = page.split("data-trip-summary", 1)[1].split("</div>")[0]
    return [" ".join(text.split()) for text in re.findall(r"<span[^>]*>([^<]*)</span>", table)]


def test_summary_shows_when_i_left_and_got_home(conf_file):
    form = {"year": "2026", "flight_out": "2026-02-06T10:45", "flight_home": "2026-02-09T22:25"}
    response = create_app().test_client().post("/conferences/FakeConf/update-trip", data=form, follow_redirects=True)
    result = _summary(response)
    assert result == [
        "Left home",
        "Fri 06.02.2026 08:15",
        "✈️ 10:45, 2h before at the airport, 🚗 30 min drive",
        "Back home",
        "Mon 09.02.2026 22:55",
        "🛬 22:25, 🚗 30 min drive",
        "Away",
        "3 days 14h 40min (86h 40min)",
        "",
    ]


def test_summary_shows_the_way_there_alone(conf_file):
    form = {"year": "2026", "flight_out": "2026-02-06T10:45"}
    response = create_app().test_client().post("/conferences/FakeConf/update-trip", data=form, follow_redirects=True)
    result = _summary(response)
    assert result == ["Left home", "Fri 06.02.2026 08:15", "✈️ 10:45, 2h before at the airport, 🚗 30 min drive"]


def test_detail_page_shows_my_own_trip_note(conf_file):
    app = create_app()
    app.config["TRIP_NOTE"] = lambda conf, year: TripNote("Bonus", "12€", f"for {conf.name} {year}")
    response = app.test_client().get("/conferences/FakeConf")
    result = _summary(response)
    assert result == ["Bonus", "12€", "for FakeConf 2026"]


def test_conference_button_fills_flights_from_calendar(conf_file, monkeypatch):
    monkeypatch.setattr("confetti.google.fetch_trip", lambda start, end: _TRIP)
    create_app().test_client().post("/conferences/FakeConf/find-flights", data={"year": "2026"})
    result = _saved_trip(conf_file)
    assert result == {"flight_out": datetime(2026, 2, 6, 10, 45), "flight_home": datetime(2026, 2, 9, 22, 15)}


def test_conference_button_keeps_typed_times(conf_file, monkeypatch):
    monkeypatch.setattr("confetti.google.fetch_trip", lambda start, end: _TRIP)
    form = {"year": "2026", "flight_out": "2026-02-05T07:00"}
    create_app().test_client().post("/conferences/FakeConf/find-flights", data=form)
    result = _saved_trip(conf_file)
    assert result == {"flight_out": datetime(2026, 2, 5, 7, 0), "flight_home": datetime(2026, 2, 9, 22, 15)}


def test_conference_button_says_when_nothing_was_found(conf_file, monkeypatch):
    monkeypatch.setattr("confetti.google.fetch_trip", lambda start, end: None)
    response = (
        create_app()
        .test_client()
        .post("/conferences/FakeConf/find-flights", data={"year": "2026"}, follow_redirects=True)
    )
    result = "No new flights or trains in the calendar." in response.get_data(as_text=True)
    assert result is True


def test_conference_page_has_the_button(conf_file):
    response = create_app().test_client().get("/conferences/FakeConf")
    result = "Get flights or trains from calendar" in response.get_data(as_text=True)
    assert result is True


def test_saves_a_different_drive_time(conf_file):
    form = {"year": "2026", "flight_out": "2026-02-06T10:45", "drive_there_minutes": "30", "drive_home_minutes": "90"}
    create_app().test_client().post("/conferences/FakeConf/update-trip", data=form)
    result = _saved_trip(conf_file)
    assert result == {"flight_out": datetime(2026, 2, 6, 10, 45), "drive_home_minutes": 90}


def test_does_not_save_the_default_drive_time(conf_file):
    form = {"year": "2026", "flight_out": "2026-02-06T10:45", "drive_there_minutes": "30", "drive_home_minutes": "30"}
    create_app().test_client().post("/conferences/FakeConf/update-trip", data=form)
    result = _saved_trip(conf_file)
    assert result == {"flight_out": datetime(2026, 2, 6, 10, 45)}


def test_prefills_the_time_at_the_airport(conf_file):
    page = create_app().test_client().get("/conferences/FakeConf").get_data(as_text=True)
    result = re.findall(r'name="minutes_before"[^>]*value="([^"]*)"', page)
    assert result == ["120"]


def test_calendar_link_opens_the_conference_week(conf_file):
    response = create_app().test_client().get("/conferences/FakeConf")
    result = "https://calendar.google.com/calendar/r/week/2026/2/5" in response.get_data(as_text=True)
    assert result is True


def test_calendar_link_opens_the_week_i_leave(conf_file):
    form = {"year": "2026", "flight_out": "2026-02-03T10:45"}
    response = create_app().test_client().post("/conferences/FakeConf/update-trip", data=form, follow_redirects=True)
    result = "https://calendar.google.com/calendar/r/week/2026/2/3" in response.get_data(as_text=True)
    assert result is True


def test_detail_page_shows_the_total_time(conf_file):
    form = {"year": "2026", "flight_out": "2026-02-06T10:45", "flight_home": "2026-02-09T22:15"}
    response = create_app().test_client().post("/conferences/FakeConf/update-trip", data=form, follow_redirects=True)
    result = "3 days 14h 30min (86h 30min)" in response.get_data(as_text=True)
    assert result is True


def _saved_vacation_days(path):
    return yaml.safe_load(path.read_text())[0]["years"][2026].get("vacation_days")


def test_saves_vacation_days_with_the_trip(conf_file):
    create_app().test_client().post("/conferences/FakeConf/update-trip", data={"year": "2026", "vacation_days": "2"})
    result = _saved_vacation_days(conf_file)
    assert result == 2


def test_calendar_button_keeps_typed_vacation_days(conf_file, monkeypatch):
    monkeypatch.setattr("confetti.google.fetch_trip", lambda start, end: _TRIP)
    form = {"year": "2026", "vacation_days": "3"}
    create_app().test_client().post("/conferences/FakeConf/find-flights", data=form)
    result = _saved_vacation_days(conf_file)
    assert result == 3


def test_vacation_days_come_right_before_the_flights(conf_file):
    page = create_app().test_client().get("/conferences/FakeConf").get_data(as_text=True)
    fields = re.findall(r'name="(\w+)"', page)
    result = fields[fields.index("flight_out") - 1]
    assert result == "vacation_days"


def test_does_not_write_unchanged_vacation_days(conf_file):
    create_app().test_client().post("/conferences/FakeConf/update-trip", data={"year": "2026", "vacation_days": "0"})
    result = _saved_vacation_days(conf_file)
    assert result is None


@pytest.mark.parametrize(("days_ago", "expected"), [(0, False), (1, True)])
def test_conference_page_alerts_when_flights_are_missing_afterwards(conf_file, days_ago, expected):
    day = date.today() - timedelta(days=days_ago)
    text = _YAML.replace("2026:", f"{day.year}:").replace("2026-02-05", str(day)).replace("2026-02-09", str(day))
    conf_file.write_text(text)
    response = create_app().test_client().get("/conferences/FakeConf")
    result = "Add the flight times" in response.get_data(as_text=True)
    assert result is expected


def test_away_shows_what_my_note_counts_it_as(conf_file):
    app = create_app()
    app.config["TRIP_NOTE"] = lambda conf, year: TripNote("Bonus", "12€", counts_as="2.5 bonus days")
    form = {"year": "2026", "flight_out": "2026-02-06T10:40", "flight_home": "2026-02-09T20:50"}
    response = app.test_client().post("/conferences/FakeConf/update-trip", data=form, follow_redirects=True)
    result = _summary(response)[6:9]
    assert result == ["Away", "3 days 13h 10min (85h 10min)", "→ 2.5 bonus days"]


def _write_past_conference(conf_file) -> int:
    day = date.today() - timedelta(days=1)
    text = _YAML.replace("2026:", f"{day.year}:").replace("2026-02-05", str(day)).replace("2026-02-09", str(day))
    conf_file.write_text(text)
    return day.year


def test_ignoring_the_trip_times_replaces_the_alert(conf_file):
    year = _write_past_conference(conf_file)
    response = (
        create_app()
        .test_client()
        .post(
            "/conferences/FakeConf/ignore-trip-times",
            data={"year": str(year), "ignore": "true"},
            follow_redirects=True,
        )
    )
    page = response.get_data(as_text=True)
    result = ("Add the flight times" in page, "Missing times are ignored" in page)
    assert result == (False, True)


def test_ignored_trip_times_can_be_brought_back(conf_file):
    year = _write_past_conference(conf_file)
    client = create_app().test_client()
    client.post("/conferences/FakeConf/ignore-trip-times", data={"year": str(year), "ignore": "true"})
    client.post("/conferences/FakeConf/ignore-trip-times", data={"year": str(year), "ignore": "false"})
    result = yaml.safe_load(conf_file.read_text())[0]["years"][year]
    assert "ignore_trip_times" not in result


def test_saving_the_trip_keeps_it_ignored(conf_file):
    year = _write_past_conference(conf_file)
    client = create_app().test_client()
    client.post("/conferences/FakeConf/ignore-trip-times", data={"year": str(year), "ignore": "true"})
    client.post("/conferences/FakeConf/update-trip", data={"year": str(year), "vacation_days": "1"})
    result = yaml.safe_load(conf_file.read_text())[0]["years"][year]["ignore_trip_times"]
    assert result is True


@pytest.mark.parametrize(
    ("status", "expected"),
    [("accepted", True), ("submitted", False), ("shortlisted", False), ("waitlisted", False), ("rejected", False)],
)
def test_resources_show_only_once_a_talk_is_accepted(conf_file, status, expected):
    conf_file.write_text(_YAML.replace("status: accepted", f"status: {status}"))
    page = create_app().test_client().get("/conferences/FakeConf").get_data(as_text=True)
    result = 'name="promised"' in page or 'name="flight_out"' in page
    assert result is expected


def test_enter_in_the_trip_form_saves_instead_of_ignoring(conf_file):
    _write_past_conference(conf_file)
    page = create_app().test_client().get("/conferences/FakeConf").get_data(as_text=True)
    trip_form = page.split('/update-trip"', 1)[1].split("</form>")[0]
    result = [
        button
        for button in re.findall(r"<button[^>]*>", trip_form)
        if "form=" not in button.replace("formaction=", "")
    ]
    assert "formaction" not in result[0]


_CAR_FORM = {"year": "2026", "flight_out": "2026-02-06T10:45", "km_there": "23", "km_home": "23"}


def test_saves_the_car_answers(conf_file):
    form = _CAR_FORM | {"my_car_there": "true"}
    create_app().test_client().post("/conferences/FakeConf/update-trip", data=form)
    result = _saved_trip(conf_file)
    assert result == {
        "flight_out": datetime(2026, 2, 6, 10, 45),
        "my_car_there": True,
        "km_there": 23,
        "my_car_home": False,
    }


def test_does_not_save_the_car_without_any_trip_times(conf_file):
    form = {"year": "2026", "km_there": "23", "my_car_there": "true", "vacation_days": "2"}
    create_app().test_client().post("/conferences/FakeConf/update-trip", data=form)
    result = _saved_trip(conf_file)
    assert result is None


def test_calendar_button_saves_the_car_with_the_flights_it_finds(conf_file, monkeypatch):
    monkeypatch.setattr("confetti.google.fetch_trip", lambda start, end: _TRIP)
    form = {"year": "2026", "km_there": "23", "my_car_there": "true"}
    create_app().test_client().post("/conferences/FakeConf/find-flights", data=form)
    result = _saved_trip(conf_file)["my_car_there"]
    assert result is True


def _checked_cars(response) -> list[bool]:
    boxes = re.findall(r'<input type="checkbox" name="my_car_[^>]*>', response.get_data(as_text=True))
    return ["checked" in box for box in boxes]


def test_my_car_is_checked_until_i_say_otherwise(conf_file):
    response = create_app().test_client().get("/conferences/FakeConf")
    result = _checked_cars(response)
    assert result == [True, True]


def test_an_unchecked_car_stays_unchecked(conf_file):
    form = _CAR_FORM | {"my_car_there": "true"}
    response = create_app().test_client().post("/conferences/FakeConf/update-trip", data=form, follow_redirects=True)
    result = _checked_cars(response)
    assert result == [True, False]


@pytest.mark.parametrize(
    ("form", "expected"), [(_CAR_FORM, False), ({"year": "2026", "flight_out": "2026-02-06T10:45"}, True)]
)
def test_reminds_to_save_when_the_checked_car_does_not_count_yet(conf_file, form, expected):
    response = create_app().test_client().post("/conferences/FakeConf/update-trip", data=form, follow_redirects=True)
    result = "press Save to count the car" in response.get_data(as_text=True)
    assert result is expected


def test_asks_for_the_km_of_a_drive_with_my_car(conf_file):
    form = _CAR_FORM | {"my_car_there": "true", "km_there": ""}
    response = create_app().test_client().post("/conferences/FakeConf/update-trip", data=form, follow_redirects=True)
    result = "add the km" in response.get_data(as_text=True)
    assert result is True


def test_prefills_the_usual_km_to_the_airport(conf_file, monkeypatch, tmp_path):
    (tmp_path / "travel_defaults.yaml").write_text("airport: {km: 27}")
    monkeypatch.setattr("confetti.travel_defaults.TRAVEL_DEFAULTS_FILE", tmp_path / "travel_defaults.yaml")
    page = create_app().test_client().get("/conferences/FakeConf").get_data(as_text=True)
    result = re.findall(r'name="(km_\w+)"[^>]*value="([^"]*)"', page)
    assert result == [("km_there", "27"), ("km_home", "27")]


def test_saves_the_free_meals(conf_file):
    form = {"year": "2026", "free_breakfasts": "0", "free_lunches": "2", "free_dinners": ""}
    create_app().test_client().post("/conferences/FakeConf/update-trip", data=form)
    result = _saved_trip(conf_file)
    assert result == {"free_lunches": 2}


@pytest.mark.parametrize("hook", [None, lambda conf, year: None])
def test_asks_about_meals_only_when_something_uses_them(conf_file, hook):
    app = create_app()
    app.config["TRIP_NOTE"] = hook
    page = app.test_client().get("/conferences/FakeConf").get_data(as_text=True)
    result = 'name="free_lunches"' in page
    assert result is (hook is not None)


_TRAIN_FORM = {
    "year": "2026",
    "station_home": "Utrecht",
    "flight_out": "2026-02-06T08:20",
    "flight_home": "2026-02-09T18:10",
    "drive_there_minutes": "60",
    "drive_home_minutes": "0",
    "is_flight": "false",
}


def test_saves_that_it_was_not_a_flight(conf_file):
    create_app().test_client().post("/conferences/FakeConf/update-trip", data=_TRAIN_FORM)
    result = _saved_trip(conf_file)["is_flight"]
    assert result is False


def test_does_not_save_that_it_was_a_flight(conf_file):
    form = {"year": "2026", "flight_out": "2026-02-06T08:20", "is_flight": ["false", "true"]}
    create_app().test_client().post("/conferences/FakeConf/update-trip", data=form)
    result = _saved_trip(conf_file)
    assert result == {"flight_out": datetime(2026, 2, 6, 8, 20)}


def test_summary_of_a_train(conf_file):
    response = (
        create_app().test_client().post("/conferences/FakeConf/update-trip", data=_TRAIN_FORM, follow_redirects=True)
    )
    result = _summary(response)[:6]
    assert result == [
        "Left home",
        "Fri 06.02.2026 07:20",
        "🚆 08:20, 🚗 60 min drive",
        "Back home",
        "Mon 09.02.2026 18:10",
        "🚆 Utrecht 18:10",
    ]


def test_calendar_button_does_not_look_for_flights_of_a_train(conf_file, monkeypatch):
    monkeypatch.setattr("confetti.google.fetch_trip", lambda start, end: _TRIP)
    form = {"year": "2026", "flight_out": "2026-02-06T08:20", "is_flight": "false"}
    create_app().test_client().post("/conferences/FakeConf/find-flights", data=form)
    result = _saved_trip(conf_file)
    assert result == {"flight_out": datetime(2026, 2, 6, 8, 20), "is_flight": False}


@pytest.mark.parametrize(
    ("last_day", "expected"),
    [
        ("2026-02-09", "· 7 days · 6 nights · 5 conference days"),
        ("2026-02-05", "· 3 days · 2 nights · 1 conference days"),
    ],
)
def test_shows_the_real_days_and_nights_next_to_vacation(conf_file, last_day, expected):
    conf_file.write_text(_YAML.replace("2026-02-09", last_day))
    page = create_app().test_client().get("/conferences/FakeConf").get_data(as_text=True)
    result = expected in " ".join(re.sub(r"<[^>]+>", "", page).split())
    assert result is True


def test_no_real_days_without_conference_dates(conf_file):
    text = _YAML.replace("      conference_start: 2026-02-05\n      conference_end: 2026-02-09\n", "")
    conf_file.write_text(text)
    page = create_app().test_client().get("/conferences/FakeConf").get_data(as_text=True)
    result = "conference days" in page
    assert result is False


def test_summary_shows_the_parts_above_their_total(conf_file):
    app = create_app()
    app.config["TRIP_NOTE"] = lambda conf, year: TripNote(
        "Total", "12€", parts=(TripNote("Bonus", "7€", "1 × 7€"), TripNote("Car", "5€"))
    )
    response = app.test_client().get("/conferences/FakeConf")
    result = _summary(response)
    assert result == ["Bonus", "7€", "1 × 7€", "Car", "5€", "", "Total", "12€", ""]


def test_real_trip_times_win_over_the_conference_dates(conf_file):
    form = {"year": "2026", "flight_out": "2026-02-07T08:20", "flight_home": "2026-02-09T18:10"}
    response = create_app().test_client().post("/conferences/FakeConf/update-trip", data=form, follow_redirects=True)
    page = re.sub(r"<[^>]+>", "", response.get_data(as_text=True))
    result = "· 3 days · 2 nights · 5 conference days" in " ".join(page.split())
    assert result is True


def test_calendar_button_fills_in_trains(conf_file, monkeypatch):
    train = _TRIP.model_copy(update={"is_flight": False})
    monkeypatch.setattr("confetti.google.fetch_trip", lambda start, end: train)
    client = create_app().test_client()
    response = client.post("/conferences/FakeConf/find-flights", data={"year": "2026"}, follow_redirects=True)
    result = (
        _saved_trip(conf_file)["is_flight"],
        "check the drive to the station" in response.get_data(as_text=True),
    )
    assert result == (False, True)


@pytest.mark.parametrize(
    ("is_flight", "typed", "saved"),
    [("true", "120", None), ("true", "60", 60), ("false", "120", None), ("false", "30", 30), ("false", "0", None)],
)
def test_saves_the_time_before_only_when_unusual(conf_file, is_flight, typed, saved):
    form = {"year": "2026", "flight_out": "2026-02-06T08:20", "is_flight": is_flight, "minutes_before": typed}
    create_app().test_client().post("/conferences/FakeConf/update-trip", data=form)
    result = _saved_trip(conf_file).get("minutes_before")
    assert result == saved


def test_summary_shows_the_time_at_the_station(conf_file):
    form = {**_TRAIN_FORM, "minutes_before": "30"}
    response = create_app().test_client().post("/conferences/FakeConf/update-trip", data=form, follow_redirects=True)
    result = _summary(response)[1:3]
    assert result == ["Fri 06.02.2026 06:50", "🚆 08:20, 30 min before at the station, 🚗 60 min drive"]


def _selected_places(page):
    selects = re.findall(r'<select name="station_\w+".*?</select>', page, re.DOTALL)
    return [re.search(r"<option[^>]* selected[^>]*>([^<]*)<", select)[1].strip() for select in selects]


def test_places_are_the_airport_by_default(conf_file):
    page = create_app().test_client().get("/conferences/FakeConf").get_data(as_text=True)
    result = _selected_places(page)
    assert result == ["Ljubljana airport", "Ljubljana airport"]


def test_shows_the_station_i_saved(conf_file):
    form = {**_TRAIN_FORM, "station_there": "Utrecht", "station_home": "other", "drive_home_minutes": "20"}
    response = create_app().test_client().post("/conferences/FakeConf/update-trip", data=form, follow_redirects=True)
    result = _selected_places(response.get_data(as_text=True))
    assert result == ["Utrecht", "somewhere else"]


def test_summary_names_the_station(conf_file):
    form = {**_TRAIN_FORM, "station_there": "Utrecht", "station_home": "Utrecht"}
    response = create_app().test_client().post("/conferences/FakeConf/update-trip", data=form, follow_redirects=True)
    result = _summary(response)[2:6:3]
    assert result == ["🚆 Utrecht 08:20, 🚗 60 min drive", "🚆 Utrecht 18:10"]


def test_a_flight_saves_no_station(conf_file):
    form = {"year": "2026", "flight_out": "2026-02-06T08:20", "is_flight": "true", "station_there": "Utrecht"}
    create_app().test_client().post("/conferences/FakeConf/update-trip", data=form)
    result = _saved_trip(conf_file)
    assert result == {"flight_out": datetime(2026, 2, 6, 8, 20)}


def test_no_drive_means_by_car_all_the_way(conf_file):
    form = {**_TRAIN_FORM, "station_there": "car", "station_home": "car", "drive_there_minutes": "0"}
    response = create_app().test_client().post("/conferences/FakeConf/update-trip", data=form, follow_redirects=True)
    result = _selected_places(response.get_data(as_text=True))
    assert result == ["nowhere, by car all the way", "nowhere, by car all the way"]


def test_summary_of_a_car_trip_has_no_train(conf_file):
    form = {**_TRAIN_FORM, "station_there": "car", "station_home": "car", "drive_there_minutes": "0"}
    response = create_app().test_client().post("/conferences/FakeConf/update-trip", data=form, follow_redirects=True)
    result = _summary(response)[2:6:3]
    assert result == ["🚗 08:20", "🚗 18:10"]
