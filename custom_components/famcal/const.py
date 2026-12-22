"""Constants for the FamCal integration."""

import logging
from datetime import timedelta

DOMAIN = "famcal"
LOGGER = logging.getLogger(__package__)

UPDATE_INTERVAL = timedelta(minutes=15)

# Looking at a calendar fetches it again, unless that was done this recently.
MIN_REFRESH_AGE = timedelta(seconds=10)

# Range kept in memory. Requests outside it are fetched on demand.
DAYS_BACK = 31
DAYS_AHEAD = 365
