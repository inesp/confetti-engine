from dataclasses import dataclass
from datetime import date, datetime, timedelta
from enum import auto
from enum import StrEnum
from pathlib import Path

from typing import NamedTuple

from pydantic import BaseModel
from pydantic import ConfigDict
from pydantic import Field

from confetti.constants import CFP_BEFORE_CONFERENCE
from confetti.constants import CFP_ESTIMATED_DURATION
from confetti.constants import CONFERENCE_SIZE_STEPS
from confetti.constants import CONFERENCES_DIR
from confetti.constants import TRAVEL_DAYS
from confetti.travel_defaults import load_travel_defaults
from confetti.date_utils import parse_month_day


class Budget(StrEnum):
    full = "full"
    partial = "partial"
    ask = "ask"
    none = "none"


class Difficulty(StrEnum):
    easy = auto()
    moderate = auto()
    hard = auto()
    longshot = auto()


class Presumed(BaseModel):
    model_config = ConfigDict(extra="forbid")

    conference_start: str | None = None  # "02-15", "12-31"
    conference_end: str | None = None

    def build_conference_start(self, year: int) -> date | None:
        if self.conference_start is None:
            return None
        return date(year, *parse_month_day(self.conference_start))

    def build_conference_end(self, year: int) -> date | None:
        if self.conference_end is None:
            return None
        return date(year, *parse_month_day(self.conference_end))


class TalkStatus(StrEnum):
    submitted = auto()
    shortlisted = auto()  # a provisional yes: picked, but the slot is not confirmed yet
    accepted = auto()
    rejected = auto()
    sidelined = auto()
    waitlisted = auto()
    withdrawn = auto()


class TalkEntry(BaseModel):
    model_config = ConfigDict(extra="forbid")

    talk: str  # talk ID from talks/talks.yml
    status: TalkStatus = TalkStatus.submitted
    title: str = ""
    talk_start: datetime | None = None
    talk_duration: int = 0
    schedule_notes: str = ""
    keynote: bool = False

    @property
    def talk_end(self) -> datetime | None:
        if self.talk_start and self.talk_duration:
            return self.talk_start + timedelta(minutes=self.talk_duration)
        return None


class Talk(BaseModel):
    """A talk definition from talks/talks.yml."""

    model_config = ConfigDict(extra="forbid")

    id: str
    title: str
    link: str | None = None


COUNTRY_CODES = {
    "Austria": "AT",
    "Belgium": "BE",
    "Czech Republic": "CZ",
    "France": "FR",
    "Germany": "DE",
    "Hungary": "HU",
    "Italy": "IT",
    "Lithuania": "LT",
    "Luxembourg": "LU",
    "Netherlands": "NL",
    "Norway": "NO",
    "Poland": "PL",
    "Serbia": "RS",
    "Spain": "ES",
    "Sweden": "SE",
    "Switzerland": "CH",
    "UK": "GB",
}


class Cost(BaseModel):
    """The money that isn't tied to one booking. Flight and hotel prices live on their Booking.

    promised and covered are cash only: what the organizers pay back. Whatever they book themselves
    counts on its own, see TripCost.
    """

    model_config = ConfigDict(extra="forbid")

    extra: float | None = None
    extra_note: str = ""
    promised: float | None = None
    covered: float | None = None
    paid_on: date | None = None
    refused: bool = False  # they promised cash, then wouldn't pay; note says why
    note: str = ""


@dataclass
class TripCost:
    """Every euro of one edition in one place, split by where the money comes from.

    total is what the trip would cost if nobody covered anything. Organizers pay in two ways: by booking
    the flight or hotel themselves (in kind, read off the bookings) and by paying cash back (the cost block).
    """

    flight: float | None = None
    hotel: float | None = None
    extra: float | None = None
    cash_promised: float | None = None
    cash_covered: float | None = None
    cash_refused: bool = False
    organizer_booked: float = 0  # organizer bookings that are done: promised and delivered
    organizer_booking: float = 0  # organizer bookings still to come: promised, not delivered yet
    organizer_items: tuple[str, ...] = ()  # which of "flight"/"hotel" the organizers book

    @property
    def total(self) -> float:
        return round((self.flight or 0) + (self.hotel or 0) + (self.extra or 0), 2)

    @property
    def promised(self) -> float:
        """A refused cash promise no longer counts: they won't pay what they already haven't."""
        cash = self.cash_covered if self.cash_refused else self.cash_promised
        return round(self.organizer_booked + self.organizer_booking + (cash or 0), 2)

    @property
    def covered(self) -> float:
        """Everything that isn't my money: whatever the organizers book (done or still to come) plus cash paid back.

        A booking the organizers haven't made yet was never paid by me, so it can't sit in my out of pocket.
        """
        return round(self.organizer_booked + self.organizer_booking + (self.cash_covered or 0), 2)

    @property
    def effective_covered(self) -> float:
        return min(self.covered, self.total)

    @property
    def out_of_pocket(self) -> float:
        return round(self.total - self.effective_covered, 2)

    @property
    def out_of_pocket_after_promised(self) -> float:
        return round(self.total - min(self.promised, self.total), 2)

    @property
    def owed(self) -> float:
        """Cash they promised but haven't paid yet. Pending organizer bookings nag on the home page instead."""
        if self.cash_refused:
            return 0
        return round(max((self.cash_promised or 0) - (self.cash_covered or 0), 0), 2)


class Booker(StrEnum):
    me = auto()
    organizer = auto()


class BookingStatus(StrEnum):
    todo = auto()  # my move: book it, or send the organizers what they need
    waiting = auto()  # their move: nag me again on ping_on
    done = auto()


class Booking(BaseModel):
    """One thing to book for a trip (the flight or the hotel): who books it and whose move it is."""

    model_config = ConfigDict(extra="forbid")

    by: Booker = Booker.me
    status: BookingStatus = BookingStatus.todo
    cost: float | None = None
    ping_on: date | None = None
    note: str = ""

    @property
    def summary(self) -> str:
        """One line for the hover box, e.g. "organizers book, waiting, ping 08. Oct"."""
        if self.status == BookingStatus.done:
            return "booked by organizers" if self.by == Booker.organizer else "booked"
        if self.status == BookingStatus.todo:
            return "organizers book, your move" if self.by == Booker.organizer else "to book"
        parts = ["organizers book, waiting" if self.by == Booker.organizer else "waiting"]
        if self.ping_on:
            parts.append(f"ping {self.ping_on.strftime('%d. %b')}")
        return ", ".join(parts)


class Travel(BaseModel):
    model_config = ConfigDict(extra="forbid")

    flight: Booking | None = None
    hotel: Booking | None = None


def _drive(minutes: int | None) -> timedelta:
    return timedelta(minutes=load_travel_defaults().airport.drive_minutes if minutes is None else minutes)


class Trip(BaseModel):
    """When I was away, door to door. Worked out from the flights or trains and the drive to them."""

    model_config = ConfigDict(extra="forbid")

    flight_out: datetime | None = None  # leaves the home airport or station
    flight_home: datetime | None = None  # arrives back at it
    is_flight: bool = True  # a train or car needs no time at the airport
    # The train stations, named as in travel_defaults.yaml. Empty for the airport or somewhere else.
    station_there: str | None = None
    station_home: str | None = None
    # Separate, because I might land at another airport than I left from. Empty means the usual drive to the airport.
    drive_there_minutes: int | None = None
    minutes_before: int | None = None  # at the airport or station, empty means the usual
    drive_home_minutes: int | None = None
    # Was it my own car? Only then the km count, see car_km. None means I haven't said yet.
    my_car_there: bool | None = None
    km_there: float | None = None
    my_car_home: bool | None = None
    km_home: float | None = None
    # Meals somebody else paid for.
    free_breakfasts: int | None = None
    free_lunches: int | None = None
    free_dinners: int | None = None

    @property
    def car_km(self) -> float:
        """All km driven with my own car."""
        there = self.km_there if self.my_car_there else None
        home = self.km_home if self.my_car_home else None
        return (there or 0) + (home or 0)

    @property
    def car_unanswered(self) -> bool:
        return (self.start is not None and self.my_car_there is None) or (
            self.end is not None and self.my_car_home is None
        )

    @property
    def car_km_missing(self) -> bool:
        return bool((self.my_car_there and not self.km_there) or (self.my_car_home and not self.km_home))

    @property
    def waiting_minutes(self) -> int:
        """How long before departure I'm at the airport or station."""
        if self.minutes_before is not None:
            return self.minutes_before
        return load_travel_defaults().airport.minutes_before if self.is_flight else 0

    @property
    def start(self) -> datetime | None:
        if self.flight_out is None:
            return None
        return self.flight_out - timedelta(minutes=self.waiting_minutes) - _drive(self.drive_there_minutes)

    @property
    def end(self) -> datetime | None:
        if self.flight_home is None:
            return None
        return self.flight_home + _drive(self.drive_home_minutes)

    @property
    def time_away(self) -> str | None:
        """Door to door, to compare with the calendar, e.g. "3 days 11h 15min (83h 15min)"."""
        if self.start is None or self.end is None or self.end <= self.start:
            return None
        total_hours, minutes = divmod((self.end - self.start) // timedelta(minutes=1), 60)
        shown_minutes = f" {minutes:02}min" if minutes else ""
        total = f"{total_hours}h{shown_minutes}"
        full_days, hours = divmod(total_hours, 24)
        if not full_days:
            return total
        return f"{full_days} day{'s' if full_days != 1 else ''} {hours}h{shown_minutes} ({total})"


class TripNote(NamedTuple):
    """An extra line for the trip summary, from your own app's TRIP_NOTE hook."""

    label: str
    value: str
    detail: str = ""
    counts_as: str = ""  # e.g. "2.5 days", shown next to the time away
    parts: "tuple[TripNote, ...]" = ()  # what the value is the sum of, listed above it


@dataclass
class RefusedPayment:
    year: int
    amount: float  # what they promised and never paid
    note: str


@dataclass
class HistorySummary:
    applied: list[int]
    accepted: list[int]
    notes: list[str]


@dataclass
class NextEvent:
    """The next upcoming event for a conference: either CFP opening or the conference itself."""

    conference_start: date | None = None
    conference_start_is_factual: bool = False
    conference_end: date | None = None

    cfp_open: date | None = None
    cfp_open_is_factual: bool = False
    cfp_close: date | None = None
    cfp_close_is_factual: bool = False
    cfp_is_a_guess: bool = False

    edition_year: int | None = None
    notify: str | None = None


class YearEntry(BaseModel):
    model_config = ConfigDict(extra="forbid")

    cfp_open: date | None = None
    cfp_close: date | None = None
    notify: str | None = None
    conference_start: date | None = None
    conference_end: date | None = None
    talks: list[TalkEntry] = Field(default_factory=list)
    cost: Cost | None = None
    travel: Travel | None = None
    trip: Trip | None = None
    ignore_trip_times: bool = False  # I don't want to fill in the trip, so stop asking
    vacation_days: int = 0

    @property
    def conference_days(self) -> int | None:
        if self.conference_start is None:
            return None
        return ((self.conference_end or self.conference_start) - self.conference_start).days + 1

    @property
    def days_away(self) -> int | None:
        """How many days it takes: from the trip once I know it, until then the conference plus getting there and back."""
        if self.trip and self.trip.flight_out and self.trip.flight_home and self.trip.time_away:
            return (self.trip.flight_home.date() - self.trip.flight_out.date()).days + 1
        return self.conference_days + TRAVEL_DAYS if self.conference_days else None

    @property
    def has_keynote(self) -> bool:
        return any(talk.keynote for talk in self.talks)

    skip: bool = False
    planned: bool = False  # I mean to apply once the CFP opens; ignored once talks are written down
    invited: bool = False  # the organizers asked me to submit

    @property
    def bookings(self) -> dict[str, Booking]:
        """Flight and hotel, each defaulting to "I still have to book it" when not written down yet."""
        travel = self.travel or Travel()
        return {"flight": travel.flight or Booking(), "hotel": travel.hotel or Booking()}

    @property
    def money(self) -> TripCost | None:
        """None when nothing about money was written down yet: no cost block and no booking price."""
        bookings = self.bookings
        flight = bookings["flight"].cost
        hotel = bookings["hotel"].cost
        if self.cost is None and flight is None and hotel is None:
            return None
        cost = self.cost or Cost()
        money = TripCost(
            flight=flight,
            hotel=hotel,
            extra=cost.extra,
            cash_promised=cost.promised,
            cash_covered=cost.covered,
            cash_refused=cost.refused,
        )
        for item, booking in bookings.items():
            if booking.by != Booker.organizer:
                continue
            money.organizer_items += (item,)
            if booking.status == BookingStatus.done:
                money.organizer_booked += booking.cost or 0
            else:
                money.organizer_booking += booking.cost or 0
        return money

    @property
    def status(self) -> TalkStatus | None:
        if not self.talks:
            return None
        statuses = [t.status for t in self.talks]
        if any(s == TalkStatus.accepted for s in statuses):
            return TalkStatus.accepted
        if any(s == TalkStatus.shortlisted for s in statuses):
            return TalkStatus.shortlisted
        if any(s is None or s == TalkStatus.submitted for s in statuses):
            return TalkStatus.submitted
        if any(s == TalkStatus.waitlisted for s in statuses):
            return TalkStatus.waitlisted
        if all(s == TalkStatus.withdrawn for s in statuses):
            return TalkStatus.withdrawn
        return TalkStatus.rejected


class Cfp(BaseModel):
    model_config = ConfigDict(extra="forbid")

    url: str | None
    site: str | None
    formats: str | None
    notes: str | None
    presumed_open: str | None
    presumed_close: str | None

    def build_cfp_open(self, year: int) -> date | None:
        if self.presumed_open is None:
            return None
        return date(year, *parse_month_day(self.presumed_open))

    def build_cfp_close(self, year: int) -> date | None:
        if self.presumed_close is None:
            return None
        return date(year, *parse_month_day(self.presumed_close))


class Conference(BaseModel):
    model_config = ConfigDict(extra="forbid")

    filename: str

    name: str
    city: str
    country: str
    address: str | None = None
    website: str
    years: dict[int, YearEntry | None] = Field(default_factory=dict)

    cfp: Cfp | None = None
    presumed: Presumed = Field(default_factory=Presumed)
    budget: Budget | None = None
    difficulty: Difficulty | None = None
    attendees: int | None = None
    topic_fit: str | None = None
    lang: str | None = None
    notes: str | None = None
    skip: bool = False
    favorite: bool = False

    @property
    def history(self) -> "HistorySummary | None":
        """Summary of application history by year."""
        applied: list[int] = []
        accepted: list[int] = []
        notes: list[str] = []
        for year, entry in sorted(self.years.items()):
            if entry is None or not entry.talks:
                continue
            applied.append(year)
            if entry.status == TalkStatus.accepted:
                accepted.append(year)
            elif entry.status in (TalkStatus.withdrawn, TalkStatus.waitlisted):
                notes.append(f"{entry.status} {year}")
        if not applied:
            return None
        return HistorySummary(applied=applied, accepted=accepted, notes=notes)

    @property
    def refused_payments(self) -> list[RefusedPayment]:
        """Editions where they promised cash and then refused to pay, newest first. Marks the whole conference."""
        refused: list[RefusedPayment] = []
        for year, entry in sorted(self.years.items(), reverse=True):
            if entry is None or entry.cost is None or not entry.cost.refused:
                continue
            amount = max((entry.cost.promised or 0) - (entry.cost.covered or 0), 0)
            refused.append(RefusedPayment(year=year, amount=round(amount, 2), note=entry.cost.note))
        return refused

    @property
    def filepath(self) -> Path:
        return CONFERENCES_DIR / self.filename

    @property
    def size_step(self) -> int | None:
        """How many little people to draw next to the name, 1 to 4, or None when the size is unknown."""
        if self.attendees is None:
            return None
        return 1 + sum(self.attendees >= threshold for threshold in CONFERENCE_SIZE_STEPS)

    @property
    def country_code(self) -> str:
        return COUNTRY_CODES.get(self.country, self.country[:2].upper())

    @property
    def next_event(self) -> NextEvent:
        today = date.today()
        event = NextEvent()
        edition_year = self._resolve_next_edition(today, event)
        event.edition_year = edition_year
        self._resolve_next_cfp(today, event, edition_year)
        return event

    def _resolve_next_edition(self, today: date, event: NextEvent) -> int | None:
        this_year = self.years.get(today.year)
        next_year = self.years.get(today.year + 1)

        if this_year and this_year.conference_start and this_year.conference_start >= today:
            event.conference_start = this_year.conference_start
            event.conference_end = this_year.conference_end
            event.conference_start_is_factual = True
            return today.year

        if next_year and next_year.conference_start and next_year.conference_start >= today:
            event.conference_start = next_year.conference_start
            event.conference_end = next_year.conference_end
            event.conference_start_is_factual = True
            return today.year + 1

        presumed = self.presumed.build_conference_start(today.year)
        if presumed and presumed > today:
            event.conference_start = presumed
            event.conference_end = self.presumed.build_conference_end(today.year)
            return today.year

        presumed_next = self.presumed.build_conference_start(today.year + 1)
        if presumed_next:
            event.conference_start = presumed_next
            event.conference_end = self.presumed.build_conference_end(today.year + 1)
            return today.year + 1

        return None

    def _guess_close_after(self, cfp_open: date, edition_year: int, event: NextEvent) -> date:
        """A factual open with no published close: the presumed close if it fits after the open, else the usual run."""
        if self.cfp:
            presumed_close = self.cfp.build_cfp_close(edition_year)
            if presumed_close and event.conference_start and presumed_close >= event.conference_start:
                presumed_close = self.cfp.build_cfp_close(edition_year - 1)
            if presumed_close and presumed_close > cfp_open:
                return presumed_close
        return cfp_open + CFP_ESTIMATED_DURATION

    def _resolve_next_cfp(self, today: date, event: NextEvent, edition_year: int | None) -> None:
        if edition_year is None:
            return

        # 1. Factual cfp_open from year entry
        entry = self.years.get(edition_year)
        if entry:
            event.notify = entry.notify
            if entry.cfp_open:
                event.cfp_open = entry.cfp_open
                event.cfp_close = entry.cfp_close or self._guess_close_after(entry.cfp_open, edition_year, event)
                event.cfp_open_is_factual = True
                event.cfp_close_is_factual = entry.cfp_close is not None
                return
            # 2. Guess from factual cfp_close
            if entry.cfp_close:
                event.cfp_open = entry.cfp_close - CFP_ESTIMATED_DURATION
                event.cfp_close = entry.cfp_close
                event.cfp_close_is_factual = True
                event.cfp_is_a_guess = True
                return

        # 3. Presumed CFP patterns
        if self.cfp:
            presumed_open = self.cfp.build_cfp_open(edition_year)
            presumed_close = self.cfp.build_cfp_close(edition_year)
            # CFP must open before the conference; if it falls after, it belongs to the prior year
            if presumed_open and event.conference_start and presumed_open >= event.conference_start:
                # Check if close crosses year boundary by comparing month/day patterns
                # e.g. open="10-01" close="01-31" means Oct->Jan (crosses year)
                # e.g. open="10-01" close="12-15" means Oct->Dec (same year)
                close_crosses_year = presumed_close is not None and presumed_close.month < presumed_open.month
                presumed_open = self.cfp.build_cfp_open(edition_year - 1)
                if presumed_close and not close_crosses_year:
                    presumed_close = self.cfp.build_cfp_close(edition_year - 1)
            if presumed_open:
                event.cfp_open = presumed_open
                event.cfp_close = presumed_close
                return
            # 4. Guess from presumed cfp_close only
            if presumed_close and event.conference_start and presumed_close >= event.conference_start:
                presumed_close = self.cfp.build_cfp_close(edition_year - 1)
            if presumed_close:
                event.cfp_open = presumed_close - CFP_ESTIMATED_DURATION
                event.cfp_close = presumed_close
                event.cfp_is_a_guess = True
                return

        # 5. Derive from conference start: cfp_open = conf_start - 180 days
        if event.conference_start:
            event.cfp_open = event.conference_start - CFP_BEFORE_CONFERENCE
            event.cfp_is_a_guess = True
