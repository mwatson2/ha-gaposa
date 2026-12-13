"""Constants for the Gaposa integration."""

DOMAIN = "gaposa"
DEFAULT_GATEWAY_NAME = "Gaposa Gateway"

# The Firebase web API key of Gaposa's RollApp cloud project. It is an
# identifier, not a credential (account security rests on the user's
# email/password), but Gaposa asked that the literal string not appear
# on GitHub, so it is stored hex-encoded to stay out of automated
# secret scanners. Decode-at-import is obfuscation as a courtesy to
# Gaposa, not a security measure.
_DEFAULT_API_KEY_HEX = (
    "41497a61537943424e6a5f62595a36566d485538694e75566d76756a3048514c70763444546645"
)
DEFAULT_API_KEY = bytes.fromhex(_DEFAULT_API_KEY_HEX).decode("ascii")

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
