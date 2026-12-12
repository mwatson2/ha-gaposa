"""Tests for the Gaposa cover platform.

The motors in these tests are real pygaposa MotorImpl objects on a
mocked network layer, so the motion state machine (now implemented in
pygaposa) runs for real: commands arm travel-time windows, observed
cloud transitions reconcile them, and stale readings are ignored.
"""

from __future__ import annotations

import time
from datetime import timedelta
from unittest.mock import MagicMock

import pygaposa.model
import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.components.cover import DOMAIN as COVER_DOMAIN
from homeassistant.components.cover import (
    SERVICE_CLOSE_COVER,
    SERVICE_OPEN_COVER,
    SERVICE_STOP_COVER,
)
from homeassistant.const import (
    ATTR_ENTITY_ID,
    STATE_CLOSED,
    STATE_CLOSING,
    STATE_OPEN,
    STATE_OPENING,
    STATE_UNKNOWN,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from pygaposa.api_types import Command
from pygaposa.motor import MotorImpl
from pytest_homeassistant.common import (
    MockConfigEntry,
    async_fire_time_changed,
    snapshot_platform,
)
from syrupy.assertion import SnapshotAssertion

from custom_components.gaposa.const import MOTION_DELAY, UPDATE_INTERVAL

LIVING_ROOM_ENTITY = "cover.living_room"
BEDROOM_ENTITY = "cover.bedroom"


def _observe(motor: MotorImpl, state: str) -> None:
    """Apply a cloud update reporting ``state`` to a motor."""
    motor.update(
        {
            "Name": motor.name,
            "State": state,
            "StatusCode": 0,
            "HomeRunning": False,
            "HomePercent": 0,
            "HomePaused": False,
            "Location": "",
            "Icon": "",
        }
    )


@pytest.fixture
def advance_motor_clock(monkeypatch) -> callable:
    """Return a callable shifting pygaposa's monotonic clock forward.

    freezegun does not reach pygaposa's module-level reference to
    time.monotonic, so the travel-time windows are expired explicitly.
    """
    offset = 0.0

    def fake_monotonic() -> float:
        return time.monotonic() + offset

    monkeypatch.setattr(pygaposa.model, "monotonic_time", fake_monotonic)

    def advance(seconds: float) -> None:
        nonlocal offset
        offset += seconds

    return advance


async def test_all_entities(
    hass: HomeAssistant,
    snapshot: SnapshotAssertion,
    init_integration: MockConfigEntry,
    entity_registry: er.EntityRegistry,
) -> None:
    """Test all cover entities and their state at setup."""
    await snapshot_platform(hass, entity_registry, snapshot, init_integration.entry_id)


async def test_open_cover_calls_motor_up(
    hass: HomeAssistant,
    init_integration: MockConfigEntry,
    mock_motors: list[MotorImpl],
) -> None:
    """Calling open_cover sends an UP command for the right channel."""
    living_room_motor = mock_motors[0]

    await hass.services.async_call(
        COVER_DOMAIN,
        SERVICE_OPEN_COVER,
        {ATTR_ENTITY_ID: LIVING_ROOM_ENTITY},
        blocking=True,
    )
    living_room_motor.device.api.control.assert_called_once_with(
        Command.UP, "channel", "motor-1"
    )


async def test_close_cover_calls_motor_down(
    hass: HomeAssistant,
    init_integration: MockConfigEntry,
    mock_motors: list[MotorImpl],
) -> None:
    """Calling close_cover sends a DOWN command for the right channel."""
    bedroom_motor = mock_motors[1]

    await hass.services.async_call(
        COVER_DOMAIN,
        SERVICE_CLOSE_COVER,
        {ATTR_ENTITY_ID: BEDROOM_ENTITY},
        blocking=True,
    )
    bedroom_motor.device.api.control.assert_called_once_with(
        Command.DOWN, "channel", "motor-2"
    )


async def test_stop_cover_calls_motor_stop(
    hass: HomeAssistant,
    init_integration: MockConfigEntry,
    mock_motors: list[MotorImpl],
) -> None:
    """Calling stop_cover sends a STOP command for the right channel."""
    living_room_motor = mock_motors[0]

    await hass.services.async_call(
        COVER_DOMAIN,
        SERVICE_STOP_COVER,
        {ATTR_ENTITY_ID: LIVING_ROOM_ENTITY},
        blocking=True,
    )
    living_room_motor.device.api.control.assert_called_once_with(
        Command.STOP, "channel", "motor-1"
    )


async def test_stop_leaves_state_unknown_until_poll(
    hass: HomeAssistant, init_integration: MockConfigEntry
) -> None:
    """A stop mid-motion parks the cover in STATE_UNKNOWN until the poll confirms STOP.

    The bedroom motor's steady-state is DOWN. After we open it and
    then stop, the physical cover is somewhere between endpoints —
    reporting the pre-stop endpoint would be wrong.
    """
    await hass.services.async_call(
        COVER_DOMAIN,
        SERVICE_OPEN_COVER,
        {ATTR_ENTITY_ID: BEDROOM_ENTITY},
        blocking=True,
    )
    assert hass.states.get(BEDROOM_ENTITY).state == STATE_OPENING

    await hass.services.async_call(
        COVER_DOMAIN,
        SERVICE_STOP_COVER,
        {ATTR_ENTITY_ID: BEDROOM_ENTITY},
        blocking=True,
    )
    assert hass.states.get(BEDROOM_ENTITY).state == STATE_UNKNOWN


async def test_stop_on_idle_cover_keeps_state(
    hass: HomeAssistant, init_integration: MockConfigEntry
) -> None:
    """Stopping an idle cover should not park it in STATE_UNKNOWN.

    Living room is idle at STATE_OPEN. A stop with no motion in
    flight is a no-op, so the entity should remain at STATE_OPEN
    rather than falsely reporting unknown for MOTION_DELAY seconds.
    """
    assert hass.states.get(LIVING_ROOM_ENTITY).state == STATE_OPEN

    await hass.services.async_call(
        COVER_DOMAIN,
        SERVICE_STOP_COVER,
        {ATTR_ENTITY_ID: LIVING_ROOM_ENTITY},
        blocking=True,
    )
    assert hass.states.get(LIVING_ROOM_ENTITY).state == STATE_OPEN


async def test_reopen_after_stop_reports_opening(
    hass: HomeAssistant, init_integration: MockConfigEntry
) -> None:
    """Re-opening a cover during the post-stop window should show STATE_OPENING.

    Living room starts at STATE_OPEN with motor state UP. Close starts
    motion; a stop then arms the post-stop window; a fresh open must
    arm a new motion window and switch to STATE_OPENING even though
    the cloud state still reads UP.
    """
    await hass.services.async_call(
        COVER_DOMAIN,
        SERVICE_CLOSE_COVER,
        {ATTR_ENTITY_ID: LIVING_ROOM_ENTITY},
        blocking=True,
    )
    await hass.services.async_call(
        COVER_DOMAIN,
        SERVICE_STOP_COVER,
        {ATTR_ENTITY_ID: LIVING_ROOM_ENTITY},
        blocking=True,
    )
    assert hass.states.get(LIVING_ROOM_ENTITY).state == STATE_UNKNOWN

    await hass.services.async_call(
        COVER_DOMAIN,
        SERVICE_OPEN_COVER,
        {ATTR_ENTITY_ID: LIVING_ROOM_ENTITY},
        blocking=True,
    )
    assert hass.states.get(LIVING_ROOM_ENTITY).state == STATE_OPENING


async def test_reversal_mid_motion_switches_direction(
    hass: HomeAssistant, init_integration: MockConfigEntry
) -> None:
    """Reversing mid-motion should switch the reported direction immediately."""
    await hass.services.async_call(
        COVER_DOMAIN,
        SERVICE_OPEN_COVER,
        {ATTR_ENTITY_ID: BEDROOM_ENTITY},
        blocking=True,
    )
    assert hass.states.get(BEDROOM_ENTITY).state == STATE_OPENING

    await hass.services.async_call(
        COVER_DOMAIN,
        SERVICE_CLOSE_COVER,
        {ATTR_ENTITY_ID: BEDROOM_ENTITY},
        blocking=True,
    )
    assert hass.states.get(BEDROOM_ENTITY).state == STATE_CLOSING


async def test_external_stop_cancels_motion_window(
    hass: HomeAssistant,
    init_integration: MockConfigEntry,
    mock_gaposa: MagicMock,
    mock_motors: list[MotorImpl],
) -> None:
    """A STOP observed from the cloud ends the inferred motion immediately.

    Open from Home Assistant, then a stop pressed in the RollApp app:
    once the post-command poll reports the STOP, the entity must leave
    STATE_OPENING rather than waiting out the travel-time window.
    """
    motor = mock_motors[1]  # bedroom, steady-state DOWN
    device = mock_gaposa.clients[0][0].devices[0]
    listener = device.addListener.call_args[0][0]

    await hass.services.async_call(
        COVER_DOMAIN,
        SERVICE_OPEN_COVER,
        {ATTR_ENTITY_ID: BEDROOM_ENTITY},
        blocking=True,
    )
    assert hass.states.get(BEDROOM_ENTITY).state == STATE_OPENING

    # Poll confirms our own command: still opening.
    _observe(motor, "UP")
    listener()
    await hass.async_block_till_done()
    assert hass.states.get(BEDROOM_ENTITY).state == STATE_OPENING

    # Next poll reports an external STOP: motion ends now.
    _observe(motor, "STOP")
    listener()
    await hass.async_block_till_done()
    assert hass.states.get(BEDROOM_ENTITY).state == STATE_UNKNOWN


async def test_cover_reports_opening_during_motion_window(
    hass: HomeAssistant, init_integration: MockConfigEntry
) -> None:
    """After an open command the cover state is `opening` until MOTION_DELAY elapses."""
    await hass.services.async_call(
        COVER_DOMAIN,
        SERVICE_OPEN_COVER,
        {ATTR_ENTITY_ID: BEDROOM_ENTITY},
        blocking=True,
    )
    assert hass.states.get(BEDROOM_ENTITY).state == STATE_OPENING


async def test_cover_reports_closing_during_motion_window(
    hass: HomeAssistant, init_integration: MockConfigEntry
) -> None:
    """After a close command the cover state is `closing` until MOTION_DELAY elapses."""
    await hass.services.async_call(
        COVER_DOMAIN,
        SERVICE_CLOSE_COVER,
        {ATTR_ENTITY_ID: LIVING_ROOM_ENTITY},
        blocking=True,
    )
    assert hass.states.get(LIVING_ROOM_ENTITY).state == STATE_CLOSING


@pytest.mark.parametrize(
    ("motor_state", "expected"),
    [
        ("UP", STATE_OPEN),
        ("DOWN", STATE_CLOSED),
        ("STOP", STATE_UNKNOWN),
        ("UNKNOWN", STATE_UNKNOWN),
    ],
)
async def test_cover_state_mapping(
    hass: HomeAssistant,
    init_integration: MockConfigEntry,
    mock_motors: list[MotorImpl],
    freezer: FrozenDateTimeFactory,
    motor_state: str,
    expected: str,
) -> None:
    """Verify the motor state → HA state mapping across known + unknown values."""
    motor = mock_motors[0]
    motor.state = motor_state

    freezer.tick(timedelta(seconds=UPDATE_INTERVAL + 1))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()

    assert hass.states.get(LIVING_ROOM_ENTITY).state == expected


async def test_cover_device_registry_entries(
    hass: HomeAssistant,
    init_integration: MockConfigEntry,
    device_registry: dr.DeviceRegistry,
) -> None:
    """Each motor ends up as a distinct device in the registry."""
    devices = dr.async_entries_for_config_entry(
        device_registry, init_integration.entry_id
    )
    assert len(devices) == 2
    assert {d.name for d in devices} == {"Living Room", "Bedroom"}


async def test_device_listener_pushes_state(
    hass: HomeAssistant,
    init_integration: MockConfigEntry,
    mock_gaposa: MagicMock,
    mock_motors: list[MotorImpl],
) -> None:
    """A device listener firing publishes fresh motor state without a full coordinator poll."""
    device = mock_gaposa.clients[0][0].devices[0]
    assert device.addListener.called
    listener = device.addListener.call_args[0][0]

    mock_motors[0].state = "DOWN"
    listener()
    await hass.async_block_till_done()

    assert hass.states.get(LIVING_ROOM_ENTITY).state == STATE_CLOSED


async def test_motion_window_collapses_after_delay(
    hass: HomeAssistant,
    init_integration: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
    advance_motor_clock,
) -> None:
    """Past MOTION_DELAY, the cover should return to a steady state."""
    await hass.services.async_call(
        COVER_DOMAIN,
        SERVICE_OPEN_COVER,
        {ATTR_ENTITY_ID: BEDROOM_ENTITY},
        blocking=True,
    )

    advance_motor_clock(MOTION_DELAY + 5)
    freezer.tick(timedelta(seconds=MOTION_DELAY + 5))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()

    state = hass.states.get(BEDROOM_ENTITY).state
    assert state not in (STATE_OPENING, STATE_CLOSING)
