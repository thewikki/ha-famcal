"""Test FamCal inside Home Assistant."""

import asyncio

import pytest
from homeassistant.config_entries import SOURCE_USER, ConfigEntryState
from homeassistant.data_entry_flow import FlowResultType
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.test_util.aiohttp import (
    AiohttpClientMockResponse,
)

from custom_components.famcal.const import DOMAIN

from .conftest import API, CALENDAR, LOGIN_BAD, LOGIN_OK, MEMBERS, MOM, ok

LOGIN = {"email": MOM, "password": "secret"}
NOW = "2026-12-22T14:30:00-06:00"


@pytest.fixture
async def entry(hass, freezer):
    await hass.config.async_set_time_zone("America/Chicago")
    freezer.move_to(NOW)
    entry = MockConfigEntry(domain=DOMAIN, unique_id="u1", data=LOGIN)
    entry.add_to_hass(hass)
    return entry


async def _setup(hass, entry):
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()


async def _get_events(hass, entity_id, start, end):
    result = await hass.services.async_call(
        "calendar",
        "get_events",
        {"entity_id": entity_id, "start_date_time": start, "end_date_time": end},
        blocking=True,
        return_response=True,
    )
    return [event["summary"] for event in result[entity_id]["events"]]


async def test_calendars(hass, entry, famcal):
    await _setup(hass, entry)
    assert entry.state is ConfigEntryState.LOADED

    # The kid's camp is running, mom's next event is the dentist at 15:00.
    assert hass.states.get("calendar.famcal_family").state == "on"
    assert hass.states.get("calendar.famcal_kid").attributes["message"] == "Camp"
    mom = hass.states.get("calendar.famcal_mom")
    assert (mom.state, mom.attributes["message"]) == ("off", "Dentist")

    week = ("2026-12-22T00:00:00-06:00", "2026-12-29T00:00:00-06:00")
    assert await _get_events(hass, "calendar.famcal_family", *week) == [
        "Camp",
        "Dentist",
        "Piano",
    ]
    assert await _get_events(hass, "calendar.famcal_mom", *week) == ["Dentist"]
    # Served from memory: login, members and events once each.
    assert famcal.call_count == 3
    assert all(call[3]["tz"] == "-6" for call in famcal.mock_calls)

    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_far_away_range_is_fetched(hass, entry, famcal):
    await _setup(hass, entry)
    await _get_events(
        hass,
        "calendar.famcal_family",
        "2028-03-01T00:00:00-06:00",
        "2028-04-01T00:00:00-05:00",
    )
    assert famcal.call_count == 4
    assert famcal.mock_calls[-1][1].query["startTime"] == "2028-02-28"


async def test_expired_token_signs_in_again(hass, entry, famcal):
    await _setup(hass, entry)
    famcal.clear_requests()
    famcal.post(f"{API}/api/users/login", json=LOGIN_OK)
    famcal.get(f"{API}/api/users/getAllUser", status=401)
    famcal.get(f"{API}/api/sys/calendarsShow", json=CALENDAR)
    await entry.runtime_data.async_refresh()
    calls = [call[1].path for call in famcal.mock_calls]
    assert calls[:3] == [
        "/api/users/getAllUser",
        "/api/users/login",
        "/api/users/getAllUser",
    ]


@pytest.mark.parametrize(
    ("answer", "state"),
    [
        ({"json": LOGIN_BAD}, ConfigEntryState.SETUP_ERROR),
        ({"status": 500}, ConfigEntryState.SETUP_RETRY),
        ({"text": "<html>"}, ConfigEntryState.SETUP_RETRY),
        ({"exc": TimeoutError()}, ConfigEntryState.SETUP_RETRY),
    ],
)
async def test_setup_failures(hass, entry, aioclient_mock, answer, state):
    aioclient_mock.post(f"{API}/api/users/login", **answer)
    await _setup(hass, entry)
    assert entry.state is state
    # Only a rejected login asks for a new password.
    reauth = [
        flow["context"]["source"] for flow in hass.config_entries.flow.async_progress()
    ]
    assert reauth == (["reauth"] if state is ConfigEntryState.SETUP_ERROR else [])


async def test_config_flow(hass, aioclient_mock):
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    assert result["type"] is FlowResultType.FORM

    aioclient_mock.post(f"{API}/api/users/login", json=LOGIN_BAD)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], LOGIN)
    assert result["errors"] == {"base": "invalid_auth"}

    aioclient_mock.clear_requests()
    aioclient_mock.post(f"{API}/api/users/login", exc=TimeoutError())
    result = await hass.config_entries.flow.async_configure(result["flow_id"], LOGIN)
    assert result["errors"] == {"base": "cannot_connect"}

    aioclient_mock.clear_requests()
    aioclient_mock.post(f"{API}/api/users/login", json=LOGIN_OK)
    aioclient_mock.get(f"{API}/api/users/getAllUser", json=MEMBERS)
    aioclient_mock.get(f"{API}/api/sys/calendarsShow", json=CALENDAR)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], LOGIN)
    await hass.async_block_till_done()
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert (result["title"], result["data"]) == ("FamCal (Mom)", LOGIN)


async def test_same_account_twice(hass, entry, famcal):
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}, data=LOGIN
    )
    assert result["reason"] == "already_configured"


async def test_reauth(hass, entry, famcal):
    result = await entry.start_reauth_flow(hass)
    assert result["step_id"] == "reauth_confirm"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"password": "new"}
    )
    await hass.async_block_till_done()
    assert result["reason"] == "reauth_successful"
    assert entry.data == {"email": MOM, "password": "new"}


async def test_open_calendar_gets_fresh_events(
    hass, entry, famcal, freezer, hass_ws_client
):
    """Opening a calendar, or pressing its Refresh button, fetches from FamCal."""
    await _setup(hass, entry)
    freezer.tick(60)
    famcal.clear_requests()
    answer = asyncio.Event()

    async def slow_answer(method, url, data):
        await answer.wait()
        return AiohttpClientMockResponse(method, url, json=ok({"calendarsShow": {}}))

    famcal.get(f"{API}/api/users/getAllUser", json=MEMBERS)
    famcal.get(f"{API}/api/sys/calendarsShow", side_effect=slow_answer)

    client = await hass_ws_client(hass)
    await client.send_json_auto_id(
        {
            "type": "calendar/event/subscribe",
            "entity_id": "calendar.famcal_family",
            "start": "2026-12-22T00:00:00-06:00",
            "end": "2026-12-29T00:00:00-06:00",
        }
    )
    assert (await client.receive_json())["success"]
    # First the events in memory, then the fresh ones without asking again.
    assert len((await client.receive_json())["event"]["events"]) == 3
    answer.set()
    assert (await client.receive_json())["event"]["events"] == []

    # The update itself does not start another one.
    await hass.async_block_till_done(wait_background_tasks=True)
    assert famcal.call_count == 2
