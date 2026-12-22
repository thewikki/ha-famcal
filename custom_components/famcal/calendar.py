"""FamCal calendars: one for the family and one per member."""

from __future__ import annotations

from datetime import datetime, timedelta

from homeassistant.components.calendar import CalendarEntity, CalendarEvent
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from homeassistant.util import dt as dt_util

from .api import FamCalError, FamCalEvent, FamCalMember, end_of, start_of
from .const import DOMAIN
from .coordinator import FamCalConfigEntry, FamCalCoordinator


async def async_setup_entry(
    hass: HomeAssistant,
    entry: FamCalConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the calendars, and those of members who join later."""
    coordinator = entry.runtime_data
    known: set[str] = set()

    @callback
    def add_new_members() -> None:
        new = coordinator.data.members.keys() - known
        known.update(new)
        async_add_entities(
            FamCalCalendar(coordinator, coordinator.data.members[member_id])
            for member_id in new
        )

    async_add_entities([FamCalCalendar(coordinator, None)])
    add_new_members()
    entry.async_on_unload(coordinator.async_add_listener(add_new_members))


class FamCalCalendar(CoordinatorEntity[FamCalCoordinator], CalendarEntity):
    """The events of the whole family, or those one member takes part in."""

    _attr_has_entity_name = True

    def __init__(
        self, coordinator: FamCalCoordinator, member: FamCalMember | None
    ) -> None:
        """Initialize the calendar."""
        super().__init__(coordinator)
        entry = coordinator.config_entry
        self._email = member.email.lower() if member else None
        self._attr_name = member.name if member else "Family"
        self._attr_unique_id = f"{entry.unique_id}_{member.id if member else 'family'}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, str(entry.unique_id))},
            name="FamCal",
            manufacturer="FamCal",
            entry_type=DeviceEntryType.SERVICE,
            configuration_url="https://portal.famcal.app/calendar",
        )

    def _includes(self, event: FamCalEvent) -> bool:
        return self._email is None or self._email in event.members

    @property
    def event(self) -> CalendarEvent | None:
        """Return the current event, or else the next one."""
        now = dt_util.now()
        tz = dt_util.get_default_time_zone()
        # Events are sorted by start.
        for event in self.coordinator.data.events:
            if self._includes(event) and end_of(event, tz) > now:
                return _to_calendar_event(event)
        return None

    async def async_get_events(
        self, hass: HomeAssistant, start_date: datetime, end_date: datetime
    ) -> list[CalendarEvent]:
        """Return the events within a time range."""
        tz = dt_util.get_default_time_zone()
        try:
            # The server can be a day off, see _correct_day in api.py. One more day
            # makes sure events at the edges are not missed.
            events = await self.coordinator.async_get_events(
                start_date.astimezone(tz).date() - timedelta(days=2),
                end_date.astimezone(tz).date() + timedelta(days=2),
            )
        except FamCalError as err:
            raise HomeAssistantError(f"Could not get FamCal events: {err}") from err
        return [
            _to_calendar_event(event)
            for event in events
            if self._includes(event)
            and start_of(event, tz) < end_date
            and end_of(event, tz) > start_date
        ]


def _to_calendar_event(event: FamCalEvent) -> CalendarEvent:
    return CalendarEvent(
        start=event.start,
        end=event.end,
        summary=event.title,
        description=event.description,
        location=event.location,
        uid=event.uid,
    )
