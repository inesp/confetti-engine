import logging
from datetime import date
from datetime import datetime

import requests
import werkzeug

from flask import Blueprint
from flask import redirect
from flask import render_template
from flask import request
from flask import session
from flask import url_for

from confetti import google
from confetti.conference_view import KanbanColumn
from confetti.conference_view import Urgency
from confetti.conference_view import best_year
from confetti.conference_view import build_detail_nav
from confetti.conference_view import build_timeline
from confetti.constants import BEFORE_CFP_OPEN
from confetti.date_utils import parse_month_day
from confetti.models import Booker
from confetti.models import Booking
from confetti.models import BookingStatus
from confetti.models import Conference
from confetti.models import Cost
from confetti.models import TalkStatus
from confetti.models import Trip
from confetti.trip_flights import fill_in_flights
from confetti.constants import HOME_AIRPORT_CITY
from confetti.travel_defaults import load_travel_defaults
from confetti.views.timeline import build_cfp_gantt
from confetti.views.timeline import build_gantt
from confetti.views.timeline import build_yearly_dot_timeline
from confetti.views.travel import missing_trip_times
from confetti.yaml.yaml_parser import load_and_validate_conferences
from confetti.views.talk_stats import save_talk_stats
from confetti.yaml.yaml_parser import load_talks
from confetti.yaml.yaml_updater import update_cfp_url
from confetti.yaml.yaml_updater import update_cfp_window
from confetti.yaml.yaml_updater import update_difficulty
from confetti.yaml.yaml_updater import update_favorite
from confetti.yaml.yaml_updater import update_ignore_trip_times
from confetti.yaml.yaml_updater import update_cost
from confetti.yaml.yaml_updater import update_skip
from confetti.yaml.yaml_updater import update_year_planned
from confetti.yaml.yaml_updater import update_year_skip
from confetti.yaml.yaml_updater import add_talk
from confetti.yaml.yaml_updater import update_talk_keynote
from confetti.yaml.yaml_updater import update_talk_status
from confetti.yaml.yaml_updater import update_talk_time
from confetti.yaml.yaml_updater import update_talk_title
from confetti.yaml.yaml_updater import update_travel
from confetti.yaml.yaml_updater import update_trip
from confetti.yaml.yaml_updater import update_vacation_days

logger = logging.getLogger(__name__)

conferences_bp = Blueprint("conferences", __name__)


@conferences_bp.route("/conferences")
def index() -> str:
    conferences, errors = load_and_validate_conferences()
    timeline = build_timeline(conferences)

    today = date.today()

    kanban = {
        "waiting": [
            t
            for t in timeline
            if t.kanban_column == KanbanColumn.waiting and t.action_date and t.action_date <= today + BEFORE_CFP_OPEN
        ],
        "cfp_open": [t for t in timeline if t.kanban_column == KanbanColumn.cfp_open],
        "submitted": [t for t in timeline if t.kanban_column == KanbanColumn.submitted],
        "accepted": [
            t for t in timeline if t.kanban_column == KanbanColumn.accepted and t.conf_start and t.conf_start > today
        ],
        "past": [t for t in timeline if t.kanban_column == KanbanColumn.past],
        "skipped": [t for t in timeline if t.conf.skip],
    }

    # Action needed: they're waiting for me, or CFP opens very soon
    action_possible = [t for t in timeline if t.urgency == Urgency.waiting_for_me and not t.skipped]
    action_possible.sort(key=lambda t: t.action_date.isoformat() if t.action_date else "9999")

    # Coming up: I'm waiting for them (submitted, CFP not open yet, accepted future)
    # CFP-closed conferences go at the end
    coming_up = [t for t in timeline if t.urgency == Urgency.waiting_for_them and not t.skipped]
    coming_up.sort(key=lambda t: t.action_date.isoformat() if t.action_date else "9999")
    cfp_closed = [t for t in timeline if t.urgency == Urgency.past and not t.skipped]
    cfp_closed.sort(key=lambda t: t.action_date.isoformat() if t.action_date else "9999")
    coming_up.extend(cfp_closed)

    gantt_bars, gantt_months, gantt_today_pct = build_gantt(timeline, today)
    cfp_bars, cfp_months, cfp_today_pct = build_cfp_gantt(timeline, today)
    yearly_dots, yearly_months = build_yearly_dot_timeline(conferences, today.year)

    return render_template(
        "conferences.html",
        title="Conferences",
        subtitle="What's next",
        kanban=kanban,
        action_possible=action_possible,
        coming_up=coming_up,
        current_year=today.year,
        today=today,
        gantt_bars=gantt_bars,
        gantt_months=gantt_months,
        gantt_today_pct=gantt_today_pct,
        cfp_bars=cfp_bars,
        cfp_months=cfp_months,
        cfp_today_pct=cfp_today_pct,
        yearly_dots=yearly_dots,
        yearly_months=yearly_months,
        talk_statuses=list(TalkStatus),
    )


@conferences_bp.route("/conferences/update-status", methods=["POST"])
def update_status() -> werkzeug.Response:
    conf_name = request.form["conf_name"]
    talk_id = request.form["talk_id"]
    status = request.form["status"]
    year = int(request.form["year"])

    conferences, _ = load_and_validate_conferences()
    conf = next((c for c in conferences if c.name == conf_name), None)
    if conf:
        update_talk_status(conf, year, talk_id, status)
        conferences, _ = load_and_validate_conferences()
        save_talk_stats(conferences, load_talks())

    if request.form.get("from_page") == "detail":
        return redirect(url_for("conferences.detail", conf_name=conf_name))
    return redirect(url_for("conferences.index"))


@conferences_bp.route("/conferences/<conf_name>/update-talk-title", methods=["POST"])
def update_talk_title_route(conf_name: str) -> werkzeug.Response:
    year = int(request.form["year"])
    talk_id = request.form["talk_id"]
    title = request.form.get("title", "").strip()

    conferences, _ = load_and_validate_conferences()
    conf = next((c for c in conferences if c.name == conf_name), None)
    if conf:
        update_talk_title(conf, year, talk_id, title)

    return redirect(url_for("conferences.detail", conf_name=conf_name))


@conferences_bp.route("/conferences/<conf_name>/update-talk-keynote", methods=["POST"])
def update_talk_keynote_route(conf_name: str) -> werkzeug.Response:
    year = int(request.form["year"])
    talk_id = request.form["talk_id"]
    keynote = request.form.get("keynote") == "true"

    conferences, _ = load_and_validate_conferences()
    conf = next((c for c in conferences if c.name == conf_name), None)
    if conf:
        update_talk_keynote(conf, year, talk_id, keynote)

    return redirect(url_for("conferences.detail", conf_name=conf_name))


@conferences_bp.route("/conferences/<conf_name>/add-talk", methods=["POST"])
def add_talk_route(conf_name: str) -> werkzeug.Response:
    year = int(request.form["year"])
    talk_id = request.form.get("talk_id", "").strip()
    title = request.form.get("title", "").strip()

    conferences, _ = load_and_validate_conferences()
    conf = next((c for c in conferences if c.name == conf_name), None)
    if conf and talk_id:
        add_talk(conf, year, talk_id, title)
        conferences, _ = load_and_validate_conferences()
        save_talk_stats(conferences, load_talks())

    return redirect(url_for("conferences.detail", conf_name=conf_name))


@conferences_bp.route("/conferences/<conf_name>")
def detail(conf_name: str) -> str | werkzeug.Response:
    conferences, _ = load_and_validate_conferences()
    conf = next((c for c in conferences if c.name == conf_name), None)
    if not conf:
        return redirect(url_for("conferences.index"))

    from datetime import date

    year = best_year(conf)
    year_entry = conf.years.get(year)
    today = date.today()

    all_confs, prev_conf, next_conf = build_detail_nav(conferences, conf.name)

    return render_template(
        "conference_detail.html",
        title=f"{conf.name} {year}",
        conf=conf,
        year=year,
        today=today,
        year_entry=year_entry,
        talk_statuses=list(TalkStatus),
        bookers=list(Booker),
        booking_statuses=list(BookingStatus),
        travel_defaults=load_travel_defaults(),
        airport_name=f"{HOME_AIRPORT_CITY} airport",
        missing_trip_times=missing_trip_times,
        day_month=_day_month,
        flights_message=session.pop("flights_message", None),
        all_talks=load_talks(),
        prev_conf=prev_conf,
        next_conf=next_conf,
        all_confs=all_confs,
    )


@conferences_bp.route("/conferences/<conf_name>/update-favorite", methods=["POST"])
def update_favorite_route(conf_name: str) -> werkzeug.Response:
    favorite = request.form.get("favorite") == "true"

    conferences, _ = load_and_validate_conferences()
    conf = next((c for c in conferences if c.name == conf_name), None)
    if conf:
        update_favorite(conf, favorite)

    return redirect(url_for("conferences.detail", conf_name=conf_name))


@conferences_bp.route("/conferences/<conf_name>/update-difficulty", methods=["POST"])
def update_difficulty_route(conf_name: str) -> werkzeug.Response:
    difficulty = request.form.get("difficulty", "").strip()
    if difficulty not in ("hard", "longshot"):
        difficulty = ""

    conferences, _ = load_and_validate_conferences()
    conf = next((c for c in conferences if c.name == conf_name), None)
    if conf:
        update_difficulty(conf, difficulty or None)

    return redirect(url_for("conferences.detail", conf_name=conf_name))


@conferences_bp.route("/conferences/<conf_name>/update-cfp-url", methods=["POST"])
def update_cfp_url_route(conf_name: str) -> werkzeug.Response:
    url = request.form.get("cfp_url", "").strip()

    conferences, _ = load_and_validate_conferences()
    conf = next((c for c in conferences if c.name == conf_name), None)
    if conf:
        update_cfp_url(conf, url)

    return redirect(url_for("conferences.detail", conf_name=conf_name))


@conferences_bp.route("/conferences/<conf_name>/update-cfp-window", methods=["POST"])
def update_cfp_window_route(conf_name: str) -> werkzeug.Response:
    year = int(request.form["year"])

    def _parse_date(field: str) -> date | None:
        raw = request.form.get(field, "").strip()
        return date.fromisoformat(raw) if raw else None

    cfp_open = _parse_date("cfp_open")
    cfp_close = _parse_date("cfp_close")

    conferences, _ = load_and_validate_conferences()
    conf = next((c for c in conferences if c.name == conf_name), None)
    if conf:
        update_cfp_window(conf, year, cfp_open, cfp_close)

    return redirect(url_for("conferences.detail", conf_name=conf_name))


@conferences_bp.route("/conferences/<conf_name>/update-year-skip", methods=["POST"])
def update_year_skip_route(conf_name: str) -> werkzeug.Response:
    year = int(request.form["year"])
    skip = request.form.get("skip") == "true"

    conferences, _ = load_and_validate_conferences()
    conf = next((c for c in conferences if c.name == conf_name), None)
    if conf:
        update_year_skip(conf, year, skip)

    if request.form.get("from_page") == "index":
        return redirect(url_for("conferences.index"))
    return redirect(url_for("conferences.detail", conf_name=conf_name))


@conferences_bp.route("/conferences/<conf_name>/update-year-planned", methods=["POST"])
def update_year_planned_route(conf_name: str) -> werkzeug.Response:
    year = int(request.form["year"])
    planned = request.form.get("planned") == "true"

    conferences, _ = load_and_validate_conferences()
    conf = next((c for c in conferences if c.name == conf_name), None)
    if conf:
        update_year_planned(conf, year, planned)

    if request.form.get("from_page") == "index":
        return redirect(url_for("conferences.index"))
    return redirect(url_for("conferences.detail", conf_name=conf_name))


@conferences_bp.route("/conferences/<conf_name>/update-skip", methods=["POST"])
def update_skip_route(conf_name: str) -> werkzeug.Response:
    skip = request.form.get("skip") == "true"

    conferences, _ = load_and_validate_conferences()
    conf = next((c for c in conferences if c.name == conf_name), None)
    if conf:
        update_skip(conf, skip)

    return redirect(url_for("conferences.detail", conf_name=conf_name))


@conferences_bp.route("/conferences/<conf_name>/update-travel-cost", methods=["POST"])
def update_travel_cost_route(conf_name: str) -> werkzeug.Response:
    """Flight and hotel each carry who books, whose move it is, and the price; one form saves them all."""
    year = int(request.form["year"])

    def _parse_float(value: str) -> float | None:
        value = value.strip()
        if not value:
            return None
        return float(value)

    paid_on = request.form.get("paid_on", "").strip()
    cost = Cost(
        extra=_parse_float(request.form.get("extra", "")),
        extra_note=request.form.get("extra_note", "").strip(),
        promised=_parse_float(request.form.get("promised", "")),
        covered=_parse_float(request.form.get("covered", "")),
        paid_on=date.fromisoformat(paid_on) if paid_on else None,
        refused=request.form.get("refused") == "on",
        note=request.form.get("cash_note", "").strip(),
    )

    bookings: dict[str, Booking] = {}
    for item in ("flight", "hotel"):
        ping_on = request.form.get(f"{item}_ping_on", "").strip()
        bookings[item] = Booking(
            by=Booker(request.form[f"{item}_by"]),
            status=BookingStatus(request.form[f"{item}_status"]),
            cost=_parse_float(request.form.get(f"{item}_cost", "")),
            ping_on=date.fromisoformat(ping_on) if ping_on else None,
            note=request.form.get(f"{item}_note", "").strip(),
        )

    conferences, _ = load_and_validate_conferences()
    conf = next((c for c in conferences if c.name == conf_name), None)
    if conf:
        update_cost(conf, year, cost)
        update_travel(conf, year, bookings)

    return redirect(url_for("conferences.detail", conf_name=conf_name))


def _trip_from_form() -> Trip:
    airport = load_travel_defaults().airport
    # A hidden "false" is always sent, the ticked box adds "true" after it.
    is_flight = (request.form.getlist("is_flight") or ["true"])[-1] == "true"

    def _parse_time(name: str) -> datetime | None:
        value = request.form.get(name, "").strip()
        return datetime.fromisoformat(value) if value else None

    def _parse_drive(name: str) -> int | None:
        minutes = request.form.get(name, type=int)
        return None if minutes == airport.drive_minutes else minutes

    def _parse_minutes_before() -> int | None:
        """The airport's time stays in the form when I untick "is a flight", so for a train it isn't an answer."""
        minutes = request.form.get("minutes_before", type=int)
        usual = (airport.minutes_before,) if is_flight else (airport.minutes_before, 0)
        return None if minutes in usual else minutes

    def _parse_my_car(way: str) -> bool | None:
        """An unchecked box isn't sent at all, but its km field is, so that tells "no" from "not asked"."""
        return request.form.get(f"my_car_{way}") == "true" if f"km_{way}" in request.form else None

    def _parse_station(name: str) -> str | None:
        station = request.form.get(name, "")
        return None if is_flight or station in ("", "airport", "other", "car") else station

    my_car_there = _parse_my_car("there")
    my_car_home = _parse_my_car("home")
    return Trip(
        flight_out=_parse_time("flight_out"),
        flight_home=_parse_time("flight_home"),
        is_flight=is_flight,
        minutes_before=_parse_minutes_before(),
        station_there=_parse_station("station_there"),
        station_home=_parse_station("station_home"),
        drive_there_minutes=_parse_drive("drive_there_minutes"),
        drive_home_minutes=_parse_drive("drive_home_minutes"),
        my_car_there=my_car_there,
        km_there=request.form.get("km_there", type=float) if my_car_there else None,
        my_car_home=my_car_home,
        km_home=request.form.get("km_home", type=float) if my_car_home else None,
        free_breakfasts=request.form.get("free_breakfasts", type=int) or None,
        free_lunches=request.form.get("free_lunches", type=int) or None,
        free_dinners=request.form.get("free_dinners", type=int) or None,
    )


def _without_unused_answers(trip: Trip) -> Trip:
    """Flight and car are checked by default, so without any trip times they say nothing about a real trip."""
    if trip.start or trip.end:
        return trip
    unused = {
        "is_flight": True,
        "station_there": None,
        "station_home": None,
        "my_car_there": None,
        "km_there": None,
        "my_car_home": None,
        "km_home": None,
    }
    return trip.model_copy(update=unused)


def _day_month(month_day: str | None) -> str | None:
    """The presumed dates are stored as "02-28", show them as "28 Feb"."""
    if month_day is None:
        return None
    leap_year = 2028  # so 29 Feb is a date too
    return date(leap_year, *parse_month_day(month_day)).strftime("%d %b")


def _save_vacation_days(conf: Conference, year: int) -> None:
    days = request.form.get("vacation_days", type=int)
    entry = conf.years.get(year)
    if days is not None and entry and days != entry.vacation_days:
        update_vacation_days(conf, year, days)


@conferences_bp.route("/conferences/<conf_name>/update-trip", methods=["POST"])
def update_trip_route(conf_name: str) -> werkzeug.Response:
    conferences, _ = load_and_validate_conferences()
    conf = next((c for c in conferences if c.name == conf_name), None)
    if conf:
        year = int(request.form["year"])
        update_trip(conf, year, _without_unused_answers(_trip_from_form()))
        _save_vacation_days(conf, year)

    return redirect(url_for("conferences.detail", conf_name=conf_name))


@conferences_bp.route("/conferences/<conf_name>/ignore-trip-times", methods=["POST"])
def ignore_trip_times_route(conf_name: str) -> werkzeug.Response:
    conferences, _ = load_and_validate_conferences()
    conf = next((c for c in conferences if c.name == conf_name), None)
    if conf:
        update_ignore_trip_times(conf, int(request.form["year"]), request.form.get("ignore") == "true")

    return redirect(url_for("conferences.detail", conf_name=conf_name))


@conferences_bp.route("/conferences/<conf_name>/find-flights", methods=["POST"])
def find_flights_route(conf_name: str) -> werkzeug.Response:
    """Save what I typed and fill in the empty flight times from my calendar."""
    year = int(request.form["year"])
    conferences, _ = load_and_validate_conferences()
    conf = next((c for c in conferences if c.name == conf_name), None)
    entry = conf.years.get(year) if conf else None
    if conf and entry:
        typed = _trip_from_form()
        filled = typed
        if not entry.conference_start:
            message = "Add the conference dates first, I look for flights around them."
        else:
            try:
                filled = fill_in_flights(typed, entry, load_travel_defaults().airport.km)
                if filled == typed:
                    message = "No new flights or trains in the calendar."
                elif filled.is_flight:
                    message = "Flights filled in from the calendar."
                else:
                    message = "Trains filled in from the calendar, check the drive to the station and its km."
            except (google.TokenRefreshError, requests.RequestException) as error:
                logger.warning(f"Could not read flights from the calendar: {error}")
                message = f"Could not read the calendar. {error}"
        update_trip(conf, year, _without_unused_answers(filled))
        _save_vacation_days(conf, year)
        session["flights_message"] = message

    return redirect(url_for("conferences.detail", conf_name=conf_name))


@conferences_bp.route("/conferences/<conf_name>/update-talk-time", methods=["POST"])
def update_talk_time_route(conf_name: str) -> werkzeug.Response:
    year = int(request.form["year"])
    talk_id = request.form["talk_id"]

    talk_date = request.form.get("talk_date", "").strip()
    talk_time = request.form.get("talk_time", "").strip()
    talk_start: datetime | None = None
    if talk_date and talk_time:
        talk_start = datetime.fromisoformat(f"{talk_date}T{talk_time}")
    talk_duration = int(request.form.get("talk_duration", "0") or "0")
    schedule_notes = request.form.get("schedule_notes", "").strip()

    conferences, _ = load_and_validate_conferences()
    conf = next((c for c in conferences if c.name == conf_name), None)
    if conf:
        update_talk_time(conf, year, talk_id, talk_start, talk_duration, schedule_notes)

    return redirect(url_for("conferences.detail", conf_name=conf_name))
