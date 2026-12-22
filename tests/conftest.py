"""Fixtures. The answers copy the structure of real ones, with made-up content."""

from datetime import UTC, datetime

import pytest

MOM, KID = "mom@example.com", "kid@example.com"
API = "https://auth-famcal.polycents.com"


def ms(text: str) -> int:
    """Convert a UTC time to milliseconds."""
    return int(datetime.fromisoformat(text).replace(tzinfo=UTC).timestamp() * 1000)


def ok(data: dict) -> dict:
    """Wrap data the way FamCal does."""
    return {"code": 200, "message": "", "data": data, "error": {}}


LOGIN_OK = ok(
    {
        "sign": "1",
        "data": {"token": "tok", "userId": "u1", "familyId": "f1", "memberName": "Mom"},
    }
)
LOGIN_BAD = ok({"sign": "0", "msg": "Account does not exist"})
MEMBERS = ok(
    {
        "users": [
            {"famcal_user_id": "u1", "memberEmail": MOM, "memberName": "Mom"},
            {"famcal_user_id": "u2", "memberEmail": KID, "memberName": "Kid"},
        ]
    }
)

_TRIP = {
    "dataID": "camp",
    "dataTitle": "Camp",
    "evRepeatIsAllDay": True,
    "isContinuity": True,
    "start": ms("2026-12-21T00:00"),
    "end": ms("2026-12-23T23:59:59"),
    "start_end": "2026-12-21_2026-12-23",
    "evWhoMembers": [KID],
}
_WEEKLY = {
    "dataID": "piano",
    "dataTitle": "Piano",
    "evRepeatIsAllDay": False,
    "isContinuity": False,
    "evWhoMembers": [KID],
}
CALENDAR = ok(
    {
        "sign": "1",
        "calendarsShow": {
            "2026-12-21": {"event": [_TRIP]},
            "2026-12-22": {
                "event": [
                    _TRIP,
                    {
                        "dataID": "dentist",
                        "dataTitle": "Dentist",
                        "evRepeatIsAllDay": False,
                        "isContinuity": False,
                        "evWhoMembers": [MOM, KID],
                    },
                ]
            },
            "2026-12-23": {"event": [_TRIP]},
            "2026-12-25": {
                "event": [
                    _WEEKLY
                    | {"start": ms("2026-12-25T23:00"), "end": ms("2026-12-26T00:00")}
                ]
            },
            "2027-01-01": {
                "event": [
                    _WEEKLY
                    | {"start": ms("2027-01-01T23:00"), "end": ms("2027-01-02T00:00")}
                ],
                "birthday": [{"dataID": "bday", "dataTitle": "Gran"}],
            },
        },
        "dataDetail": [
            {
                "dataID": "dentist",
                "evStartTime": ms("2026-12-22T21:00"),
                "evEndTime": ms("2026-12-22T22:00"),
                "evWhoMembers": f"{MOM} {KID}",
                "dataContent": "Bring card",
                "evWhere": "Main St",
            },
            {
                "dataID": "piano",
                "evStartTime": ms("2026-05-01T22:00"),
                "evEndTime": ms("2026-05-01T23:00"),
                "evRepeat": "RRULE:FREQ=WEEKLY;INTERVAL=1\r\n",
                "evWhoMembers": KID,
            },
            {"dataID": "camp", "evWhoMembers": KID},
        ],
    }
)


@pytest.fixture(autouse=True)
def _custom_integrations(enable_custom_integrations):
    """Let Home Assistant load custom_components."""


@pytest.fixture
def famcal(aioclient_mock):
    """Answer FamCal requests."""
    aioclient_mock.post(f"{API}/api/users/login", json=LOGIN_OK)
    aioclient_mock.get(f"{API}/api/users/getAllUser", json=MEMBERS)
    aioclient_mock.get(f"{API}/api/sys/calendarsShow", json=CALENDAR)
    return aioclient_mock
