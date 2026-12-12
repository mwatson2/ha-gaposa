"""Test setup and teardown of the Gaposa integration."""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import HomeAssistant
from pygaposa import FirebaseAuthException, GaposaAuthException
from pytest_homeassistant.common import MockConfigEntry

from custom_components.gaposa.const import DEFAULT_API_KEY, DOMAIN

from .conftest import TEST_EMAIL, TEST_PASSWORD, TEST_USER_UID


async def test_setup_and_unload(
    hass: HomeAssistant, init_integration: MockConfigEntry
) -> None:
    """Happy path: integration sets up, entry is LOADED, unload works cleanly."""
    assert init_integration.state is ConfigEntryState.LOADED

    assert await hass.config_entries.async_unload(init_integration.entry_id)
    await hass.async_block_till_done()
    assert init_integration.state is ConfigEntryState.NOT_LOADED


async def test_unload_closes_gaposa_client(
    hass: HomeAssistant,
    init_integration: MockConfigEntry,
    mock_gaposa: MagicMock,
) -> None:
    """Unloading the entry should close the Gaposa session."""
    assert await hass.config_entries.async_unload(init_integration.entry_id)
    await hass.async_block_till_done()

    mock_gaposa.close.assert_called_once()


@pytest.mark.parametrize(
    ("target", "exc", "expected_state"),
    [
        ("update", OSError("boom"), ConfigEntryState.SETUP_RETRY),
        ("login", OSError("cloud unreachable"), ConfigEntryState.SETUP_RETRY),
        (
            "update",
            GaposaAuthException("credentials rejected"),
            ConfigEntryState.SETUP_ERROR,
        ),
        (
            "update",
            FirebaseAuthException("credentials rejected"),
            ConfigEntryState.SETUP_ERROR,
        ),
    ],
)
async def test_setup_failure_closes_client(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_gaposa: MagicMock,
    target: str,
    exc: Exception,
    expected_state: ConfigEntryState,
) -> None:
    """Any failure during setup releases the client.

    Transient errors (network) enter SETUP_RETRY; auth errors enter
    SETUP_ERROR and start the reauth flow instead of silently retrying
    with bad credentials.
    """
    getattr(mock_gaposa, target).side_effect = exc

    mock_config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(mock_config_entry.entry_id)
    await hass.async_block_till_done()

    assert mock_config_entry.state is expected_state
    mock_gaposa.close.assert_called_once()


async def test_auth_failure_starts_reauth_flow(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_gaposa: MagicMock,
) -> None:
    """An authentication failure during setup starts a reauth flow."""
    mock_gaposa.update.side_effect = GaposaAuthException("credentials rejected")

    mock_config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(mock_config_entry.entry_id)
    await hass.async_block_till_done()

    flows = hass.config_entries.flow.async_progress_by_handler("gaposa")
    assert len(flows) == 1
    assert flows[0]["context"]["source"] == "reauth"


async def test_setup_without_stored_api_key_uses_default(
    hass: HomeAssistant,
    mock_gaposa: MagicMock,
) -> None:
    """Entries created by the keyless config flow use the built-in API key."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={CONF_USERNAME: TEST_EMAIL, CONF_PASSWORD: TEST_PASSWORD},
        title="Gaposa Gateway",
        unique_id=TEST_USER_UID,
    )
    entry.add_to_hass(hass)

    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    assert entry.state is ConfigEntryState.LOADED
    assert mock_gaposa.coordinator_cls.call_args[0][0] == DEFAULT_API_KEY


async def test_setup_with_stored_api_key_uses_it(
    hass: HomeAssistant,
    init_integration: MockConfigEntry,
    mock_gaposa: MagicMock,
) -> None:
    """Entries from before 0.1.0 keep using their stored API key."""
    assert mock_gaposa.coordinator_cls.call_args[0][0] == "test-apikey"
