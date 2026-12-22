"""Test reading FamCal's answers."""

from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from custom_components.famcal.api import format_offset, parse_events

from .conftest import CALENDAR, KID, MOM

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
