import logging
from datetime import date

import requests
import werkzeug
from flask import Blueprint
from flask import redirect
from flask import render_template
from flask import session
from flask import url_for

from confetti import google
from confetti.models import TalkStatus
from confetti.models import Trip
from confetti.trip_flights import fill_in_flights
from confetti.travel_defaults import load_travel_defaults
from confetti.views.conf_stats import SubmissionTally
from confetti.views.conf_stats import build_conf_summaries
from confetti.views.conf_stats import build_submissions
from confetti.views.conf_stats import submissions_by_year
from confetti.views.talk_stats import build_talk_stats
from confetti.views.timeline import build_dot_timeline
from confetti.views.timeline import build_past_conferences
from confetti.views.timeline import build_year_summaries
from confetti.yaml.yaml_parser import load_and_validate_conferences
from confetti.yaml.yaml_parser import load_talks
from confetti.yaml.yaml_updater import update_trip

logger = logging.getLogger(__name__)

past_bp = Blueprint("past", __name__)


@past_bp.route("/past")
def index() -> str:
    conferences, _ = load_and_validate_conferences()
    talks = load_talks()

    past_conferences = build_past_conferences(conferences)
    talk_stats = build_talk_stats(conferences, talks)
    submissions = build_submissions(conferences)
    conf_summaries = build_conf_summaries(submissions)
    submission_years = submissions_by_year(submissions)
    submissions_total = SubmissionTally(submissions)

    years: dict[int, list] = {}
    for pc in past_conferences:
        years.setdefault(pc.year, []).append(pc)

    year_summaries = build_year_summaries(years)
    year_dots = {year: build_dot_timeline(confs) for year, confs in years.items()}

    return render_template(
        "past.html",
        title="Past",
        subtitle="Conferences I've been at",
        years=years,
        year_summaries=year_summaries,
        year_dots=year_dots,
        talk_stats=talk_stats,
        conf_summaries=conf_summaries,
        submission_years=submission_years,
        submissions_total=submissions_total,
        today=date.today(),
        flights_message=session.pop("flights_message", None),
    )


@past_bp.route("/past/<int:year>/find-flights", methods=["POST"])
def find_flights(year: int) -> werkzeug.Response:
    """Fill in the missing flights of every accepted conference from my calendar. What I typed myself stays."""
    conferences, _ = load_and_validate_conferences()
    found: list[str] = []
    try:
        for conf in conferences:
            entry = conf.years.get(year)
            if entry is None or entry.status != TalkStatus.accepted:
                continue
            trip = entry.trip or Trip()
            filled = fill_in_flights(trip, entry, load_travel_defaults().airport.km)
            if filled != trip:
                update_trip(conf, year, filled)
                found.append(conf.name)
        message = f"Flights found for: {', '.join(found)}." if found else "No new flights in the calendar."
    except (google.TokenRefreshError, requests.RequestException) as error:
        logger.warning(f"Could not read flights from the calendar: {error}")
        message = f"Could not read the calendar. {error}"
    session["flights_message"] = message
    return redirect(url_for("past.index"))
