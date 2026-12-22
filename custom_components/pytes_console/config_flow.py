"""Configure the TCP endpoint for the Pytes console."""

import voluptuous as vol

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult
from homeassistant.const import CONF_HOST, CONF_PORT

from . import DOMAIN
from .protocol import read_battery


class PytesConfigFlow(ConfigFlow, domain=DOMAIN):
    """Configure a single Waveshare TCP endpoint."""

    VERSION = 1

    async def async_step_user(self, user_input: dict | None = None) -> ConfigFlowResult:
        """Set up a new console."""
        return await self._async_endpoint("user", user_input)

    async def async_step_reconfigure(
        self, user_input: dict | None = None
    ) -> ConfigFlowResult:
        """Update the endpoint while keeping the entity IDs."""
        return await self._async_endpoint("reconfigure", user_input)

    async def _async_endpoint(
        self, step_id: str, user_input: dict | None
    ) -> ConfigFlowResult:
        entry = self._get_reconfigure_entry() if step_id == "reconfigure" else None
        defaults = user_input or (entry.data if entry else {})
        errors: dict[str, str] = {}

        if user_input is not None:
            host = user_input[CONF_HOST].strip().lower()
            port = user_input[CONF_PORT]
            if not host or any(char.isspace() or char in "/?#@" for char in host):
                errors[CONF_HOST] = "invalid_host"
            else:
                data = {CONF_HOST: host, CONF_PORT: port}
                unique_id = f"[{host}]:{port}"
                existing = await self.async_set_unique_id(unique_id)
                if existing is not None and (entry is None or existing.entry_id != entry.entry_id):
                    return self.async_abort(reason="already_configured")
                try:
                    await read_battery(host, port)
                except (OSError, ValueError):
                    errors["base"] = "cannot_read"
                else:
                    title = f"Pytes ({host}:{port})"
                    if entry is not None:
                        return self.async_update_reload_and_abort(
                            entry, unique_id=unique_id, title=title, data_updates=data
                        )
                    return self.async_create_entry(title=title, data=data)

        return self.async_show_form(
            step_id=step_id,
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_HOST, default=defaults.get(CONF_HOST, "")): str,
                    vol.Required(CONF_PORT, default=defaults.get(CONF_PORT, 4196)): vol.All(
                        vol.Coerce(int), vol.Range(min=1, max=65535)
                    ),
                }
            ),
            errors=errors,
        )
