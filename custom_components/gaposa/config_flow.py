"""Config flow for Gaposa integration."""

import logging
from asyncio import timeout
from collections.abc import Mapping
from typing import Any, override

import probatio
from aiohttp import ClientError
from homeassistant.config_entries import ConfigFlow, ConfigFlowResult
from homeassistant.const import CONF_API_KEY, CONF_PASSWORD, CONF_USERNAME
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from pygaposa import FirebaseAuthException, Gaposa, GaposaAuthException

from .const import DEFAULT_API_KEY, DEFAULT_GATEWAY_NAME, DOMAIN

_LOGGER = logging.getLogger(__name__)

STEP_USER_DATA_SCHEMA = probatio.Schema(
    {
        probatio.Required(CONF_USERNAME): str,
        probatio.Required(CONF_PASSWORD): str,
    }
)

STEP_REAUTH_DATA_SCHEMA = probatio.Schema(
    {
        probatio.Required(CONF_PASSWORD): str,
    }
)


class GaposaConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle a config flow for Gaposa."""

    async def _async_validate_credentials(
        self, data: Mapping[str, Any]
    ) -> tuple[str | None, str]:
        """Attempt to authenticate against the Gaposa cloud.

        Returns a ``(user_uid, error)`` tuple. ``user_uid`` is the
        Firebase user identifier, stable per login regardless of
        client-membership order or count; ``None`` on any failure.
        ``error`` is ``""`` on success.
        """
        # Entries created before 0.1.0 carry their own API key; newer
        # entries rely on the built-in default.
        gaposa = Gaposa(
            data.get(CONF_API_KEY, DEFAULT_API_KEY),
            websession=async_get_clientsession(self.hass),
        )
        # Snapshot the client list inside the try — pygaposa's close()
        # may invalidate state, so we can't read it after finally.
        clients: list = []
        try:
            async with timeout(10):
                await gaposa.login(data[CONF_USERNAME], data[CONF_PASSWORD])
            clients = list(gaposa.clients)
        except (GaposaAuthException, FirebaseAuthException) as exc:
            _LOGGER.debug("Gaposa authentication failed: %s", exc)
            return None, "invalid_auth"
        except (ClientError, TimeoutError, OSError) as exc:
            _LOGGER.debug("Gaposa connection failed: %s", exc)
            return None, "cannot_connect"
        except Exception:
            _LOGGER.exception("Unexpected exception during Gaposa login")
            return None, "unknown"
        finally:
            await gaposa.close()

        if not clients:
            return None, "no_clients"
        return clients[0][1].uid, ""

    @override
    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Handle the initial step."""
        errors: dict[str, str] = {}

        if user_input is not None:
            user_uid, error = await self._async_validate_credentials(user_input)
            if error:
                errors["base"] = error
            else:
                await self.async_set_unique_id(user_uid)
                self._abort_if_unique_id_configured()
                return self.async_create_entry(
                    title=DEFAULT_GATEWAY_NAME, data=user_input
                )

        return self.async_show_form(
            step_id="user", data_schema=STEP_USER_DATA_SCHEMA, errors=errors
        )

    @override
    async def async_step_reauth(
        self, entry_data: Mapping[str, Any]
    ) -> ConfigFlowResult:
        """Handle re-authentication after the stored credentials failed."""
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask for a new password and validate it."""
        errors: dict[str, str] = {}
        reauth_entry = self._get_reauth_entry()

        if user_input is not None:
            data = {**reauth_entry.data, CONF_PASSWORD: user_input[CONF_PASSWORD]}
            user_uid, error = await self._async_validate_credentials(data)
            if error:
                errors["base"] = error
            else:
                await self.async_set_unique_id(user_uid)
                self._abort_if_unique_id_mismatch()
                return self.async_update_reload_and_abort(reauth_entry, data=data)

        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=STEP_REAUTH_DATA_SCHEMA,
            description_placeholders={
                "username": reauth_entry.data[CONF_USERNAME],
            },
            errors=errors,
        )
