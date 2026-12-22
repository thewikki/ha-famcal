"""Fetch FamCal data on a schedule."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .api import FamCalAuthError, FamCalClient, FamCalError, FamCalEvent, FamCalMember
from .const import DAYS_AHEAD, DAYS_BACK, DOMAIN, LOGGER, UPDATE_INTERVAL

type FamCalConfigEntry = ConfigEntry[FamCalCoordinator]


@dataclass(frozen=True, slots=True)
class FamCalData:
    """Members, and the events between two dates (both inclusive)."""

    members: dict[str, FamCalMember]
    events: list[FamCalEvent]
    first_day: date
    last_day: date


class FamCalCoordinator(DataUpdateCoordinator[FamCalData]):
    """Keep the coming year of events up to date."""

    config_entry: FamCalConfigEntry

    def __init__(
        self, hass: HomeAssistant, entry: FamCalConfigEntry, client: FamCalClient
    ) -> None:
        """Initialize the coordinator."""
        super().__init__(
            hass,
            LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=UPDATE_INTERVAL,
        )
        self.client = client

    async def _async_update_data(self) -> FamCalData:
        today = dt_util.now().date()
        first_day = today - timedelta(days=DAYS_BACK)
        last_day = today + timedelta(days=DAYS_AHEAD)
        try:
            members = await self.client.get_members()
            events = await self.client.get_events(first_day, last_day)
        except FamCalAuthError as err:
            raise ConfigEntryAuthFailed(str(err)) from err
        except FamCalError as err:
            raise UpdateFailed(str(err)) from err
        return FamCalData(
            {member.id: member for member in members}, events, first_day, last_day
        )

    async def async_get_events(
        self, first_day: date, last_day: date
    ) -> list[FamCalEvent]:
        """Return events from memory, or from FamCal when outside that range."""
        if self.data.first_day <= first_day and last_day <= self.data.last_day:
            return self.data.events
        return await self.client.get_events(first_day, last_day)
