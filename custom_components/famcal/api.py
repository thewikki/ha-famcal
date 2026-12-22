"""Client for the private API behind portal.famcal.app.

FamCal publishes no API documentation. This follows what its web portal does.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta, tzinfo
from typing import Any

import aiohttp
from dateutil.rrule import rrulestr

BASE_URL = "https://auth-famcal.polycents.com"
TIMEOUT = aiohttp.ClientTimeout(total=60)


class FamCalError(Exception):
    """FamCal could not be reached or sent something unexpected."""


class FamCalAuthError(FamCalError):
    """The email, password or token was rejected."""


@dataclass(frozen=True, slots=True)
class FamCalAccount:
    """The signed-in user."""

    user_id: str
    name: str


@dataclass(frozen=True, slots=True)
class FamCalMember:
    """A member of the family group."""

    id: str
    email: str
    name: str


@dataclass(frozen=True, slots=True)
class FamCalEvent:
    """One occurrence of an event. The end is exclusive."""

    uid: str
    title: str
    start: date | datetime
    end: date | datetime
    description: str | None
    location: str | None
    members: frozenset[str]


def format_offset(offset: timedelta) -> str:
    """Format a UTC offset for the `tz` header, e.g. "-6" or "5.5".

    The portal drops the minus sign, which makes the server put recurring events
    on the wrong day or hour west of Greenwich. The server also misreads "-6.0".
    """
    return f"{offset.total_seconds() / 3600:g}"


class FamCalClient:
    """Talk to FamCal."""

    def __init__(
        self,
        session: aiohttp.ClientSession,
        email: str,
        password: str,
        time_zone: Callable[[], tzinfo],
    ) -> None:
        """Initialize the client."""
        self._session = session
        self._email = email.strip().lower()
        self._password = password
        self._time_zone = time_zone
        self._token: str | None = None

    async def login(self) -> FamCalAccount:
        """Sign in and keep the token, which lasts about 60 days."""
        result = await self._send(
            "POST",
            "/api/users/login",
            json={
                "email": self._email,
                "password": self._password,
                "platform": "web",
            },
        )
        # A rejected login is still HTTP 200, with sign "0" and a message.
        if str(result.get("sign")) != "1":
            raise FamCalAuthError(result.get("msg") or "Login rejected")
        try:
            account = result["data"]
            self._token = account["token"]
            return FamCalAccount(account["userId"], account["memberName"])
        except (KeyError, TypeError) as err:
            raise FamCalError("Unexpected login response") from err

    async def get_members(self) -> list[FamCalMember]:
        """Return the members of the family group."""
        result = await self._get("/api/users/getAllUser")
        return [
            FamCalMember(
                id=user.get("famcal_user_id") or user["memberEmail"],
                email=user["memberEmail"],
                name=user.get("memberName") or user["memberEmail"],
            )
            for user in result.get("users") or []
            if user.get("memberEmail")
        ]

    async def get_events(self, start: date, end: date) -> list[FamCalEvent]:
        """Return the occurrences between two dates, both inclusive."""
        result = await self._get(
            "/api/sys/calendarsShow",
            {
                "dateRange": "month",
                "startTime": start.isoformat(),
                "endTime": end.isoformat(),
            },
        )
        try:
            return parse_events(result, self._time_zone())
        except (AttributeError, KeyError, TypeError, ValueError) as err:
            raise FamCalError(f"Unexpected calendar data: {err!r}") from err

    async def _get(
        self, path: str, params: dict[str, str] | None = None
    ) -> dict[str, Any]:
        """Send an authenticated request, signing in again if the token expired."""
        if self._token is None:
            await self.login()
        else:
            try:
                return await self._send("GET", path, params=params)
            except FamCalAuthError:
                await self.login()
        return await self._send("GET", path, params=params)

    async def _send(self, method: str, path: str, **kwargs: Any) -> dict[str, Any]:
        """Send a request and return the `data` part of the answer."""
        offset = datetime.now(self._time_zone()).utcoffset() or timedelta()
        headers = {"platform": "web", "tz": format_offset(offset)}
        if self._token and path != "/api/users/login":
            headers["Authorization"] = f"Bearer {self._token}"
        try:
            async with self._session.request(
                method, BASE_URL + path, headers=headers, timeout=TIMEOUT, **kwargs
            ) as response:
                if response.status == 401:
                    raise FamCalAuthError("Token or password rejected")
                response.raise_for_status()
                body = await response.json()
        except (aiohttp.ClientError, TimeoutError, ValueError) as err:
            raise FamCalError(f"Request to {path} failed: {err!r}") from err

        if not isinstance(body, dict):
            raise FamCalError(f"Unexpected answer from {path}")
        if body.get("code") == 401:
            raise FamCalAuthError("Token or password rejected")
        data = body.get("data")
        if body.get("code") != 200 or not isinstance(data, dict):
            raise FamCalError(f"{path} answered with code {body.get('code')}")
        return data


def parse_events(data: dict[str, Any], tz: tzinfo) -> list[FamCalEvent]:
    """Turn a calendarsShow answer into occurrences.

    `calendarsShow` lists occurrences per day, `dataDetail` has each event once.
    A multi-day event is repeated on every day it covers.
    """
    details = {item["dataID"]: item for item in data.get("dataDetail") or []}
    events: dict[tuple[str, date | datetime], FamCalEvent] = {}

    for day_text, day_items in (data.get("calendarsShow") or {}).items():
        day = date.fromisoformat(day_text)
        for item in day_items.get("event") or []:
            merged = {**details.get(item["dataID"], {}), **item}
            event = _parse_event(merged, tz)
            events.setdefault((event.uid, event.start), event)
        # The portal shows these separately from normal events.
        for kind in ("birthday", "anniver", "trip"):
            for item in day_items.get(kind) or []:
                merged = {**details.get(item["dataID"], {}), **item}
                event = _parse_special(kind, merged, day)
                events.setdefault((event.uid, event.start), event)

    return sorted(events.values(), key=lambda event: start_of(event, tz))


def start_of(event: FamCalEvent, tz: tzinfo) -> datetime:
    """Return the moment an event starts."""
    return _moment(event.start, tz)


def end_of(event: FamCalEvent, tz: tzinfo) -> datetime:
    """Return the moment an event ends."""
    return _moment(event.end, tz)


def _moment(value: date | datetime, tz: tzinfo) -> datetime:
    if isinstance(value, datetime):
        return value
    return datetime(value.year, value.month, value.day, tzinfo=tz)


def _parse_event(item: dict[str, Any], tz: tzinfo) -> FamCalEvent:
    # One-off events within a day have no start of their own, only the detail's.
    has_own_time = item.get("start") is not None
    start_ms = item["start"] if has_own_time else item["evStartTime"]
    end_ms = item["end"] if has_own_time else item["evEndTime"]

    start: date | datetime
    end: date | datetime
    repeats = has_own_time and item.get("evRepeat") and item.get("evStartTime")
    if item.get("evRepeatIsAllDay"):
        # All-day events run from 00:00:00 to 23:59:59 UTC, whatever the time zone.
        start, end = _all_day(start_ms, end_ms)
        if repeats:
            first_day = _from_ms(item["evStartTime"]).date()
            shift = _correct_day(start, first_day, item["evRepeat"]) - start
            start, end = start + shift, end + shift
    else:
        start = _from_ms(start_ms).astimezone(tz)
        end = _from_ms(end_ms).astimezone(tz)
        if repeats:
            first = _from_ms(item["evStartTime"]).astimezone(tz)
            day = _correct_day(start.date(), first.date(), item["evRepeat"])
            duration = timedelta(milliseconds=end_ms - start_ms)
            start = datetime.combine(day, first.timetz())
            end = (start.astimezone(UTC) + duration).astimezone(tz)
        # Home Assistant rejects events that end before they start.
        end = max(start, end)

    return _build(item, item.get("dataTitle"), start, end)


def _correct_day(day: date, first_day: date, rule: str) -> date:
    """Return the day the repeat rule gives for an occurrence the server listed.

    The server takes the day of the month from UTC but the hour from the local
    time zone. So a yearly event on January 11 at 21:00 in Chicago, which is
    January 12 in UTC, comes back as January 12 at 21:00.
    """
    # FamCal writes UNTIL in milliseconds, which is not valid. The server has
    # already applied the end of the series, so neither limit is needed.
    parts = [
        part
        for part in rule.strip().removeprefix("RRULE:").split(";")
        if part and not part.startswith(("UNTIL=", "COUNT="))
    ]
    try:
        repeat = rrulestr(";".join(parts), dtstart=_midnight(first_day))
    except ValueError:
        return day
    middle = _midnight(day)
    margin = timedelta(days=1)
    nearby = repeat.between(middle - margin, middle + margin, inc=True)
    if not nearby:
        return day
    return min(nearby, key=lambda moment: abs(moment - middle)).date()


def _midnight(day: date) -> datetime:
    return datetime(day.year, day.month, day.day)


def _parse_special(kind: str, item: dict[str, Any], day: date) -> FamCalEvent:
    if kind == "trip" and item.get("fc_startTime") and item.get("fc_endTime"):
        start, end = _all_day(item["fc_startTime"], item["fc_endTime"])
        return _build(item, item.get("fc_title"), start, end)
    title = item.get("dataTitle") or item.get("fc_title")
    if kind == "birthday" and title:
        title = f"{title}'s Birthday"
    return _build(item, title, day, day + timedelta(days=1))


def _build(
    item: dict[str, Any],
    title: str | None,
    start: date | datetime,
    end: date | datetime,
) -> FamCalEvent:
    members = item.get("evWhoMembers") or item.get("fc_whichPeople") or []
    if isinstance(members, str):
        members = members.split()
    return FamCalEvent(
        uid=item["dataID"],
        title=title or "Untitled",
        start=start,
        end=end,
        description=item.get("dataContent") or item.get("fc_note") or None,
        location=item.get("evWhere") or None,
        members=frozenset(member.lower() for member in members),
    )


def _all_day(start_ms: int, end_ms: int) -> tuple[date, date]:
    start = _from_ms(start_ms).date()
    # Step back so that an end of exactly midnight does not add a day.
    last = _from_ms(max(start_ms, end_ms - 1)).date()
    return start, last + timedelta(days=1)


def _from_ms(value: int) -> datetime:
    return datetime.fromtimestamp(int(value) / 1000, UTC)
