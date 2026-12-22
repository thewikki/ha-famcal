# FamCal for Home Assistant

Shows your [FamCal](https://www.famcal.app/home) family calendar in Home Assistant.

This is an unofficial integration. FamCal has no public API, so it uses the same
private one as [portal.famcal.app](https://portal.famcal.app/calendar) and may stop
working if FamCal changes it.

## What you get

- `calendar.famcal_family` with every event your account can see
- One calendar per family member, with the events they take part in

They work in the calendar dashboard, in calendar triggers and with the
`calendar.get_events` action. Events refresh every 15 minutes,
and when you open a calendar or press its Refresh button.

Good to know:

- **Read-only.** Add and edit events in the FamCal app.
- **Private events are included.** Events that only you can see in FamCal become
  visible to everyone who can use your Home Assistant.
- Birthdays, anniversaries and trips are included, but have not been tested with
  real data. Tasks, shopping lists, recipes in their own section and memos are not.
- Your password is stored in Home Assistant's configuration, because FamCal's login
  expires after about 60 days and has to be renewed.

## Install

Requires Home Assistant 2025.2 or newer. Tested on 2026.10 and 2026.12.

### By hand

1. Copy the `custom_components/famcal` folder to `/config/custom_components/famcal`
   in Home Assistant, for example with the Samba or File editor app.
2. Restart Home Assistant.
3. Go to **Settings > Devices & services > Add integration** and pick **FamCal**.
4. Sign in with your own email and the family's shared password.

### With HACS

HACS only installs from public repositories. If this one is public, add
`https://github.com/thewikki/ha-famcal` in HACS as a custom repository of type
*Integration*, download it, then continue from step 2 above.

## Example

Announce an event 15 minutes before it starts:

```yaml
triggers:
  - trigger: calendar
    entity_id: calendar.famcal_family
    event: start
    offset: "-0:15:0"
actions:
  - action: notify.notify
    data:
      message: "{{ trigger.calendar_event.summary }} starts in 15 minutes"
```

## Development

Run on Linux, macOS or WSL:

```sh
pip install -r requirements_test.txt
pytest
```
