"""Test reading FamCal's answers."""

from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from custom_components.famcal.api import format_offset, parse_events

from .conftest import CALENDAR, KID, MOM, ms

CHICAGO = ZoneInfo("America/Chicago")


@pytest.fixture
def events():
    return parse_events(CALENDAR["data"], CHICAGO)


@pytest.mark.parametrize(
    ("hours", "expected"), [(-6, "-6"), (0, "0"), (5.5, "5.5"), (10, "10")]
)
def test_offset_keeps_sign_without_trailing_zero(hours, expected):
    assert format_offset(timedelta(hours=hours)) == expected


def test_multi_day_event_appears_once_with_exclusive_end(events):
    camp = [event for event in events if event.uid == "camp"]
    assert [(event.start, event.end) for event in camp] == [
        (date(2026, 12, 21), date(2026, 12, 24))
    ]


def test_one_off_event_takes_time_and_text_from_detail(events):
    dentist = next(event for event in events if event.uid == "dentist")
    assert dentist.start == datetime(2026, 12, 22, 15, tzinfo=CHICAGO)
    assert dentist.end == datetime(2026, 12, 22, 16, tzinfo=CHICAGO)
    assert (dentist.description, dentist.location) == ("Bring card", "Main St")
    assert dentist.members == {MOM, KID}


def test_recurring_event_uses_occurrence_time_not_first_time(events):
    assert [event.start for event in events if event.uid == "piano"] == [
        datetime(2026, 12, 25, 17, tzinfo=CHICAGO),
        datetime(2027, 1, 1, 17, tzinfo=CHICAGO),
    ]


def test_birthday(events):
    birthday = next(event for event in events if event.uid == "bday")
    assert birthday.title == "Gran's Birthday"
    assert (birthday.start, birthday.end) == (date(2027, 1, 1), date(2027, 1, 2))


def test_empty_calendar():
    assert parse_events({"calendarsShow": {}, "dataDetail": []}, CHICAGO) == []


def _repeating(rule, first, start, *, hours=1, all_day=False):
    """Parse one occurrence of a repeating event. Times are in UTC."""
    length = 86_399_000 if all_day else hours * 3_600_000
    day = parse_events(
        {
            "calendarsShow": {
                start[:10]: {
                    "event": [
                        {
                            "dataID": "x",
                            "evRepeatIsAllDay": all_day,
                            "start": ms(start),
                            "end": ms(start) + length,
                        }
                    ]
                }
            },
            "dataDetail": [
                {
                    "dataID": "x",
                    "evStartTime": ms(first),
                    "evEndTime": ms(first) + length,
                    "evRepeat": f"RRULE:{rule}\r\n",
                }
            ],
        },
        CHICAGO,
    )
    return day[0].start, day[0].end


@pytest.mark.parametrize(
    ("rule", "first", "start", "expected"),
    [
        # The real case: January 11 at 21:00, listed as January 12 at 21:00.
        (
            "FREQ=YEARLY;INTERVAL=1",
            "2025-01-12T03:00",
            "2027-01-13T03:00",
            datetime(2027, 1, 11, 21),
        ),
        # The same evening event when the server has the right day.
        (
            "FREQ=YEARLY;INTERVAL=1",
            "2025-01-12T03:00",
            "2027-01-12T03:00",
            datetime(2027, 1, 11, 21),
        ),
        # Monthly on the 31st, listed on the 1st.
        (
            "FREQ=MONTHLY;INTERVAL=1",
            "2026-02-01T03:00",
            "2026-04-02T02:00",
            datetime(2026, 3, 31, 21),
        ),
        # Monthly in the afternoon was already right, and stays so.
        (
            "FREQ=MONTHLY;INTERVAL=1",
            "2026-01-16T19:00",
            "2026-07-16T18:00",
            datetime(2026, 7, 16, 13),
        ),
        # FamCal's own way to write an end date.
        (
            "FREQ=YEARLY;INTERVAL=1;UNTIL=1900000000000",
            "2025-01-12T03:00",
            "2027-01-13T03:00",
            datetime(2027, 1, 11, 21),
        ),
        # Weekly rules, also across daylight saving time.
        (
            "FREQ=WEEKLY;INTERVAL=2;BYDAY=FR",
            "2026-05-01T22:00",
            "2026-11-13T23:00",
            datetime(2026, 11, 13, 17),
        ),
        # An unreadable rule leaves the server's answer alone.
        (
            "FREQ=SOMETIMES",
            "2025-01-12T03:00",
            "2027-01-13T03:00",
            datetime(2027, 1, 12, 21),
        ),
    ],
)
def test_repeating_event_day(rule, first, start, expected):
    expected = expected.replace(tzinfo=CHICAGO)
    assert _repeating(rule, first, start) == (expected, expected + timedelta(hours=1))


def test_repeating_all_day_event():
    assert _repeating(
        "FREQ=YEARLY;INTERVAL=1", "2025-01-11T00:00", "2027-01-12T00:00", all_day=True
    ) == (date(2027, 1, 11), date(2027, 1, 12))
