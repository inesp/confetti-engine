from dataclasses import dataclass
from datetime import date
from datetime import timedelta

from confetti.constants import TRAVEL_NAG_WINDOW
from confetti.constants import TRIP_TIMES_NAG_WINDOW
from confetti.models import Booker
from confetti.models import Booking
from confetti.models import BookingStatus
from confetti.models import Conference
from confetti.models import TalkStatus
from confetti.models import YearEntry


@dataclass
class TravelNag:
    name: str
    year: int
    item: str  # "flight", "hotel" or "trip"
    message: str
    conference_start: date
    note: str = ""


def _nag_message(item: str, booking: Booking, today: date, in_window: bool) -> str | None:
    """What I have to do about this booking today, or None when it's not my move."""
    if booking.status == BookingStatus.done:
        return None
    if booking.status == BookingStatus.todo:
        if not in_window:
            return None
        if booking.by == Booker.organizer:
            return f"Your move on the {item}, the organizers book it"
        return f"Book the {item}"
    if booking.ping_on is None:
        return f"Waiting on the {item} with no ping date"
    if booking.ping_on > today:
        return None
    if booking.by == Booker.organizer:
        return f"Ping the organizers about the {item}"
    return f"Follow up on the {item}"


def missing_trip_times(entry: YearEntry, today: date) -> str | None:
    """After a conference I went to: which times I still have to fill in. Door times count too."""
    if entry.skip or entry.ignore_trip_times:
        return None
    if entry.status != TalkStatus.accepted or entry.conference_start is None:
        return None
    over_for = today - (entry.conference_end or entry.conference_start)
    if not timedelta(0) < over_for <= TRIP_TIMES_NAG_WINDOW:
        return None
    left = entry.trip is not None and entry.trip.start is not None
    returned = entry.trip is not None and entry.trip.end is not None
    if left and returned:
        return None
    if left:
        return "Add the flight home"
    if returned:
        return "Add the flight there"
    return "Add the flight times"


def travel_nags(conferences: list[Conference], today: date) -> list[TravelNag]:
    """Travel of accepted conferences where the next move is mine, by conference date.

    Before the conference that's booking the flight and hotel, after it writing down when I was away.

    A "todo" only nags once the conference is TRAVEL_NAG_WINDOW away. A "waiting" nags on its ping_on
    date, however far the conference is, or right away when no ping date was set.
    """
    nags: list[TravelNag] = []

    for conf in conferences:
        if conf.skip:
            continue
        for year, entry in (conf.years or {}).items():
            if entry is None or entry.skip or entry.status != TalkStatus.accepted:
                continue
            if entry.conference_start is None:
                continue
            missing_times = missing_trip_times(entry, today)
            if missing_times:
                nags.append(
                    TravelNag(
                        name=conf.name,
                        year=year,
                        item="trip",
                        message=missing_times,
                        conference_start=entry.conference_start,
                    )
                )
            if entry.conference_start < today:
                continue
            in_window = entry.conference_start - today <= TRAVEL_NAG_WINDOW
            for item, booking in entry.bookings.items():
                message = _nag_message(item, booking, today, in_window)
                if message is None:
                    continue
                nags.append(
                    TravelNag(
                        name=conf.name,
                        year=year,
                        item=item,
                        message=message,
                        conference_start=entry.conference_start,
                        note=booking.note,
                    )
                )

    nags.sort(key=lambda nag: nag.conference_start)
    return nags
