from datetime import date

from freezegun import freeze_time

from confetti.conference_view import build_timeline
from confetti.models import Cfp, Conference, TalkEntry, TalkStatus, YearEntry
from confetti.views.timeline import CfpBarStatus, build_cfp_gantt, build_gantt

TODAY = date(2026, 7, 9)


def _conf(
    name: str,
    *,
    years: dict[int, YearEntry | None] | None = None,
    cfp: Cfp | None = None,
    skip: bool = False,
    favorite: bool = False,
) -> Conference:
    return Conference(
        filename="test.yaml",
        name=name,
        city="Test",
        country="Netherlands",
        website="https://example.com",
        years=years or {},
        cfp=cfp,
        skip=skip,
        favorite=favorite,
    )


def _presumed(open_md: str, close_md: str) -> Cfp:
    return Cfp(url=None, site=None, formats=None, notes=None, presumed_open=open_md, presumed_close=close_md)


def _bars(confs: list[Conference]) -> list:
    timeline = build_timeline(confs)
    bars, _, _ = build_cfp_gantt(timeline, TODAY)
    return bars


@freeze_time("2026-07-09")
def test_empty_gives_no_bars():
    result = _bars([])
    assert result == []


@freeze_time("2026-07-09")
def test_factual_close_is_known():
    conf = _conf(
        "Conf",
        years={
            2026: YearEntry(conference_start=date(2026, 10, 1), cfp_open=date(2026, 8, 1), cfp_close=date(2026, 9, 1))
        },
    )
    result = _bars([conf])[0]
    assert result.status == CfpBarStatus.known


@freeze_time("2026-07-09")
def test_presumed_dates_are_a_guess():
    conf = _conf(
        "Conf",
        years={2026: YearEntry(conference_start=date(2026, 10, 1))},
        cfp=_presumed("08-01", "09-01"),
    )
    result = _bars([conf])[0]
    assert result.status == CfpBarStatus.guess


@freeze_time("2026-07-09")
def test_submitted_talk_is_submitted():
    conf = _conf(
        "Conf",
        years={
            2026: YearEntry(
                conference_start=date(2026, 10, 1),
                cfp_open=date(2026, 8, 1),
                cfp_close=date(2026, 9, 1),
                talks=[TalkEntry(talk="t1", status=TalkStatus.submitted, title="T")],
            )
        },
    )
    result = _bars([conf])[0]
    assert result.status == CfpBarStatus.submitted


@freeze_time("2026-07-09")
def test_accepted_talk_is_accepted():
    conf = _conf(
        "Conf",
        years={
            2026: YearEntry(
                conference_start=date(2026, 10, 1),
                cfp_open=date(2026, 8, 1),
                cfp_close=date(2026, 9, 1),
                talks=[TalkEntry(talk="t1", status=TalkStatus.accepted, title="T")],
            )
        },
    )
    result = _bars([conf])[0]
    assert result.status == CfpBarStatus.accepted


@freeze_time("2026-07-09")
def test_skipped_conference_is_skipped():
    conf = _conf(
        "Conf",
        years={
            2026: YearEntry(conference_start=date(2026, 10, 1), cfp_open=date(2026, 8, 1), cfp_close=date(2026, 9, 1))
        },
        skip=True,
    )
    result = _bars([conf])[0]
    assert result.status == CfpBarStatus.skipped


@freeze_time("2026-07-09")
def test_favorite_does_not_change_the_status():
    conf = _conf(
        "Conf",
        years={
            2026: YearEntry(conference_start=date(2026, 10, 1), cfp_open=date(2026, 8, 1), cfp_close=date(2026, 9, 1))
        },
        favorite=True,
    )
    result = _bars([conf])[0]
    assert result.status == CfpBarStatus.known


@freeze_time("2026-07-09")
def test_closed_cfp_rolls_to_the_next_edition():
    conf = _conf(
        "Conf",
        years={
            2026: YearEntry(conference_start=date(2026, 7, 20), cfp_open=date(2026, 5, 1), cfp_close=date(2026, 6, 1))
        },
    )
    bar = _bars([conf])[0]
    result = (bar.cfp_open, bar.cfp_close, bar.edition_year, bar.status)
    assert result == (date(2027, 5, 1), date(2027, 6, 1), 2027, CfpBarStatus.guess)


@freeze_time("2026-07-09")
def test_accepted_talk_with_a_closed_cfp_shows_the_next_cfp_as_a_guess():
    conf = _conf(
        "Conf",
        years={
            2026: YearEntry(
                conference_start=date(2026, 10, 1),
                cfp_open=date(2026, 3, 1),
                cfp_close=date(2026, 4, 1),
                talks=[TalkEntry(talk="t1", status=TalkStatus.accepted, title="T")],
            )
        },
    )
    bar = _bars([conf])[0]
    result = (bar.cfp_open, bar.cfp_close, bar.edition_year, bar.status)
    assert result == (date(2027, 3, 1), date(2027, 4, 1), 2027, CfpBarStatus.guess)


@freeze_time("2026-07-09")
def test_skipped_conference_with_a_closed_cfp_stays_skipped():
    conf = _conf(
        "Conf",
        years={
            2026: YearEntry(conference_start=date(2026, 10, 1), cfp_open=date(2026, 3, 1), cfp_close=date(2026, 4, 1))
        },
        skip=True,
    )
    result = [bar.status for bar in _bars([conf])]
    assert result == [CfpBarStatus.skipped]


@freeze_time("2026-07-09")
def test_conference_without_any_dates_still_gets_a_row():
    result = [(bar.conf.name, bar.cfp_open, bar.cfp_close) for bar in _bars([_conf("Conf")])]
    assert result == [("Conf", None, None)]


@freeze_time("2026-07-09")
def test_window_after_the_range_is_pinned_to_the_right_edge():
    conf = _conf(
        "Conf",
        years={2027: YearEntry(conference_start=date(2027, 10, 1))},
        cfp=_presumed("08-01", "09-01"),
    )
    result = [(bar.left_pct, bar.width_pct) for bar in _bars([conf])]
    assert result == [(98.0, 2.0)]


@freeze_time("2026-07-09")
def test_skipped_conferences_sort_to_the_end():
    normal = _conf(
        "Normal",
        years={
            2026: YearEntry(
                conference_start=date(2026, 10, 1), cfp_open=date(2026, 8, 1), cfp_close=date(2026, 8, 15)
            )
        },
    )
    skipped = _conf(
        "Skipped",
        years={
            2026: YearEntry(
                conference_start=date(2026, 10, 1), cfp_open=date(2026, 7, 20), cfp_close=date(2026, 8, 1)
            )
        },
        skip=True,
    )
    result = [bar.conf.name for bar in _bars([skipped, normal])]
    assert result == ["Normal", "Skipped"]


@freeze_time("2026-07-09")
def test_window_that_closed_earlier_this_month_rolls_too():
    # The chart starts on the 1st of the month, but a CFP that closed before today is over.
    conf = _conf(
        "Conf",
        years={
            2026: YearEntry(conference_start=date(2026, 9, 1), cfp_open=date(2026, 6, 1), cfp_close=date(2026, 7, 5))
        },
    )
    result = [bar.cfp_close for bar in _bars([conf])]
    assert result == [date(2027, 7, 5)]


@freeze_time("2026-07-09")
def test_today_line_sits_after_the_start_of_the_month():
    _, _, result = build_cfp_gantt(build_timeline([]), TODAY)
    # Chart runs 1 Jul 2026 to 1 Aug 2027 (396 days); 9 Jul is 8 days in.
    assert result == 8 / 396 * 100


@freeze_time("2026-07-09")
def test_axis_lines_up_with_the_conference_timeline():
    _, *result = build_cfp_gantt([], TODAY)
    _, *conference_axis = build_gantt([], TODAY)
    assert result == conference_axis


@freeze_time("2026-07-09")
def test_cfp_open_today_with_real_dates_is_open():
    conf = _conf(
        "Conf",
        years={
            2026: YearEntry(conference_start=date(2026, 10, 1), cfp_open=date(2026, 7, 1), cfp_close=date(2026, 8, 1))
        },
    )
    result = _bars([conf])[0].open_badge
    assert result == "open"


@freeze_time("2026-07-09")
def test_cfp_open_today_with_guessed_dates_is_maybe_open():
    conf = _conf(
        "Conf",
        years={2026: YearEntry(conference_start=date(2026, 10, 1))},
        cfp=_presumed("07-01", "08-01"),
    )
    result = _bars([conf])[0].open_badge
    assert result == "open?"


@freeze_time("2026-07-09")
def test_cfp_not_open_yet_has_no_badge():
    conf = _conf(
        "Conf",
        years={
            2026: YearEntry(conference_start=date(2026, 10, 1), cfp_open=date(2026, 8, 1), cfp_close=date(2026, 9, 1))
        },
    )
    result = _bars([conf])[0].open_badge
    assert result is None


@freeze_time("2026-07-09")
def test_cfp_already_submitted_to_has_no_badge():
    conf = _conf(
        "Conf",
        years={
            2026: YearEntry(
                conference_start=date(2026, 10, 1),
                cfp_open=date(2026, 7, 1),
                cfp_close=date(2026, 8, 1),
                talks=[TalkEntry(talk="t1", status=TalkStatus.submitted, title="T")],
            )
        },
    )
    result = _bars([conf])[0].open_badge
    assert result is None


@freeze_time("2026-07-09")
def test_conference_date_only_still_gets_a_bar():
    conf = _conf("Conf", years={2027: YearEntry(conference_start=date(2027, 2, 1))})
    bar = _bars([conf])[0]
    result = (bar.cfp_open, bar.cfp_close, bar.status)
    assert result == (date(2026, 8, 5), date(2026, 10, 4), CfpBarStatus.guess)
