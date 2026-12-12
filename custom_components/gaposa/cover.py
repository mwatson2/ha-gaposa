"""Gaposa cover entity."""

import logging
from datetime import datetime
from typing import Any, override

from homeassistant.components.cover import (
    CoverDeviceClass,
    CoverEntity,
    CoverEntityFeature,
)
from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.event import async_call_later
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from pygaposa import Motion, Motor

from . import GaposaConfigEntry
from .const import DOMAIN, MOTION_DELAY
from .coordinator import DataUpdateCoordinatorGaposa

_LOGGER = logging.getLogger(__name__)

_SUPPORTED_FEATURES = (
    CoverEntityFeature.OPEN | CoverEntityFeature.CLOSE | CoverEntityFeature.STOP
)


async def async_setup_entry(
    hass: HomeAssistant,
    config_entry: GaposaConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add a cover entity for every motor present at the first refresh."""
    coordinator = config_entry.runtime_data
    async_add_entities(
        GaposaCover(coordinator, motor_id) for motor_id in coordinator.data
    )


class GaposaCover(CoordinatorEntity[DataUpdateCoordinatorGaposa], CoverEntity):
    """A single Gaposa motor exposed as a cover entity.

    Motion and position are inferred by pygaposa's per-motor state
    machine (commands issued, cloud state transitions, and a travel-time
    window); this entity only maps that state onto Home Assistant's
    cover model. The Gaposa cloud gives no position feedback, so the
    state is assumed, not measured.
    """

    _attr_assumed_state = True
    _attr_device_class = CoverDeviceClass.SHADE
    _attr_supported_features = _SUPPORTED_FEATURES
    _attr_has_entity_name = True
    _attr_name = None

    def __init__(
        self,
        coordinator: DataUpdateCoordinatorGaposa,
        motor_id: str,
    ) -> None:
        """Initialize the cover."""
        super().__init__(coordinator, context=motor_id)
        self._motor_id = motor_id
        self._attr_unique_id = motor_id
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, motor_id)},
            name=coordinator.data[motor_id].name,
            manufacturer="Gaposa",
        )
        coordinator.data[motor_id].set_travel_time(MOTION_DELAY)
        self._cancel_motion_refresh: CALLBACK_TYPE | None = None

    @property
    def motor(self) -> Motor:
        """Return the current Motor object from coordinator data."""
        return self.coordinator.data[self._motor_id]

    @property
    @override
    def available(self) -> bool:
        """Entity is available while the motor is known to the coordinator."""
        return super().available and self._motor_id in self.coordinator.data

    @override
    async def async_will_remove_from_hass(self) -> None:
        """Cancel any pending motion-window refresh on removal."""
        await super().async_will_remove_from_hass()
        if self._cancel_motion_refresh is not None:
            self._cancel_motion_refresh()
            self._cancel_motion_refresh = None

    @property
    @override
    def is_closed(self) -> bool | None:
        """Return whether the cover is fully closed.

        Unknown while the motor is moving, while a stop awaits
        confirmation from the cloud, or after a mid-travel stop.
        """
        position = self.motor.position
        if position is None:
            return None
        return position == "DOWN"

    @property
    @override
    def is_opening(self) -> bool:
        """Return whether the cover is opening right now."""
        return self.motor.motion is Motion.OPENING

    @property
    @override
    def is_closing(self) -> bool:
        """Return whether the cover is closing right now."""
        return self.motor.motion is Motion.CLOSING

    @override
    async def async_open_cover(self, **kwargs: Any) -> None:
        """Open the cover."""
        await self.motor.up(False)
        self._after_command()

    @override
    async def async_close_cover(self, **kwargs: Any) -> None:
        """Close the cover."""
        await self.motor.down(False)
        self._after_command()

    @override
    async def async_stop_cover(self, **kwargs: Any) -> None:
        """Stop the cover."""
        await self.motor.stop(False)
        self._after_command()

    @callback
    def _after_command(self) -> None:
        """Publish the post-command state and arm the fallback refresh.

        pygaposa's command-driven poll pushes observed state through the
        coordinator listener; the scheduled refresh is a fallback so the
        entity leaves an inferred motion or post-stop window even when
        no cloud update arrives before it lapses.
        """
        self.async_write_ha_state()
        if self.motor.motion is not Motion.STOPPED or self.motor.position is None:
            self._schedule_refresh_after_motion()

    @callback
    def _schedule_refresh_after_motion(self) -> None:
        """Schedule a coordinator refresh once the motion window expires."""
        if self._cancel_motion_refresh is not None:
            self._cancel_motion_refresh()
        self._cancel_motion_refresh = async_call_later(
            self.hass, MOTION_DELAY, self._on_motion_complete
        )

    async def _on_motion_complete(self, _now: datetime) -> None:
        """Coordinator refresh after the cover has finished moving."""
        self._cancel_motion_refresh = None
        await self.coordinator.async_request_refresh()
        self.async_write_ha_state()
