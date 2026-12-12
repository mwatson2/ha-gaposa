"""Test the Gaposa config flow."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import pytest
from aiohttp import ClientConnectionError
from homeassistant.config_entries import SOURCE_USER
from homeassistant.const import CONF_API_KEY, CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from pygaposa import FirebaseAuthException, GaposaAuthException
from pytest_homeassistant.common import MockConfigEntry

from custom_components.gaposa.const import DEFAULT_API_KEY, DOMAIN

from .conftest import TEST_USER_UID

pytestmark = pytest.mark.usefixtures("mock_setup_entry")

USER_INPUT = {
    CONF_USERNAME: "test@example.com",
    CONF_PASSWORD: "test-password",
}


async def test_form_creates_entry(
    hass: HomeAssistant,
    mock_setup_entry: AsyncMock,
    mock_gaposa: MagicMock,
) -> None:
    """Happy path: the form creates a config entry with the submitted data."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {}

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], USER_INPUT
    )

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Gaposa Gateway"
    assert result["data"] == USER_INPUT
    assert result["result"].unique_id == TEST_USER_UID
    assert len(mock_setup_entry.mock_calls) == 1
    # New entries do not store an API key; the built-in default is used.
    assert CONF_API_KEY not in result["data"]
    assert mock_gaposa.config_flow_cls.call_args[0][0] == DEFAULT_API_KEY


async def test_form_aborts_when_already_configured(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_gaposa: MagicMock,
) -> None:
    """A second setup flow for the same account aborts."""
    mock_config_entry.add_to_hass(hass)

    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], USER_INPUT
    )

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"


@pytest.mark.parametrize(
    ("exc", "expected_error"),
    [
        (GaposaAuthException("bad creds"), "invalid_auth"),
        (FirebaseAuthException("bad firebase token"), "invalid_auth"),
        (ClientConnectionError("boom"), "cannot_connect"),
        (Exception("boom"), "unknown"),
    ],
)
async def test_form_validation_errors_recover(
    hass: HomeAssistant,
    mock_gaposa: MagicMock,
    exc: Exception,
    expected_error: str,
) -> None:
    """Each login failure surfaces as the right error, then the user can retry."""
    mock_gaposa.login.side_effect = exc

    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], USER_INPUT
    )

    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": expected_error}

    mock_gaposa.login.side_effect = None
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], USER_INPUT
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY


async def test_form_no_clients_recovers(
    hass: HomeAssistant,
    mock_gaposa: MagicMock,
) -> None:
    """Login succeeds but the account has no clients; user can then retry."""
    real_clients = mock_gaposa.clients
    mock_gaposa.clients = []

    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], USER_INPUT
    )

    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "no_clients"}

    mock_gaposa.clients = real_clients
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], USER_INPUT
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY


async def test_reauth_flow_success(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_gaposa: MagicMock,
) -> None:
    """Reauth with a valid new password updates the entry and reloads."""
    mock_config_entry.add_to_hass(hass)

    result = await mock_config_entry.start_reauth_flow(hass)
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "reauth_confirm"

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_PASSWORD: "new-password"}
    )

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reauth_successful"
    assert mock_config_entry.data[CONF_PASSWORD] == "new-password"


async def test_reauth_flow_invalid_auth_recovers(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_gaposa: MagicMock,
) -> None:
    """A wrong password shows invalid_auth; the user can retry and succeed."""
    mock_config_entry.add_to_hass(hass)

    result = await mock_config_entry.start_reauth_flow(hass)
    mock_gaposa.login.side_effect = GaposaAuthException("still wrong")
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_PASSWORD: "wrong-password"}
    )

    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "invalid_auth"}

    mock_gaposa.login.side_effect = None
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_PASSWORD: "right-password"}
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reauth_successful"
    assert mock_config_entry.data[CONF_PASSWORD] == "right-password"


async def test_reauth_flow_different_account_aborts(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_gaposa: MagicMock,
) -> None:
    """Credentials for a different Gaposa account abort the reauth flow."""
    mock_config_entry.add_to_hass(hass)
    mock_gaposa.clients[0][1].uid = "a-different-firebase-uid"

    result = await mock_config_entry.start_reauth_flow(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_PASSWORD: "other-account-password"}
    )

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "unique_id_mismatch"
    assert mock_config_entry.data[CONF_PASSWORD] == "test-password"
