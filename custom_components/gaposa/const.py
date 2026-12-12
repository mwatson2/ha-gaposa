"""Constants for the Gaposa integration."""

DOMAIN = "gaposa"
DEFAULT_GATEWAY_NAME = "Gaposa Gateway"

# Seconds between coordinator refreshes during normal operation and
# after a transient failure, respectively. The fast interval lets the
# integration recover quickly from a blip without hammering the API.
UPDATE_INTERVAL = 600
UPDATE_INTERVAL_FAST = 60

# Travel-time window, in seconds, handed to pygaposa's per-motor motion
# state machine: how long a cover reports opening/closing after a
# command, and how long a stop keeps the position unknown while the
# cloud state converges. The Gaposa cloud does not report motion
# directly, so motion is inferred for this bounded window.
MOTION_DELAY = 60
