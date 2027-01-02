"""Configure the TCP endpoint for the Pytes console."""

from __future__ import annotations

import voluptuous as vol
from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlowWithReload,
)
from homeassistant.const import CONF_HOST, CONF_PORT
from homeassistant.core import callback

from . import (
    CONF_SCAN_INTERVAL,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
    READ_DEFAULTS,
    get_read_options,
)
from .protocol import TIMEOUT_LIMITS, read_battery

TIME_OPTIONS = {
    CONF_SCAN_INTERVAL: (DEFAULT_SCAN_INTERVAL, 10, 300),
    "active_interval": (10, 10, 300),
    "idle_interval": (60, 10, 300),
    "active_power": (500, 50, 100000),
    "reserve_soc": (10, 0, 99),
    **{
        key: (READ_DEFAULTS[key], 5 if key == "detail_timeout" else 1, limit)
        for key, limit in TIMEOUT_LIMITS.items()
    },
}


class PytesConfigFlow(ConfigFlow, domain=DOMAIN):
    """Configure a single Waveshare TCP endpoint."""

    VERSION = 1

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> PytesOptionsFlow:
        """Open the polling and communication settings."""
        return PytesOptionsFlow()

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
                    await read_battery(
                        host, port, options=get_read_options(entry.options if entry else {})
                    )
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


class PytesOptionsFlow(OptionsFlowWithReload):
    """Change the console polling options and reload the integration."""

    async def async_step_init(self, user_input: dict | None = None) -> ConfigFlowResult:
        """Show or save the settings for this console."""
        if user_input is not None:
            return self.async_create_entry(data={**self.config_entry.options, **user_input})

        options = self.config_entry.options
        schema = {
            vol.Required(key, default=options.get(key, default)): vol.All(
                vol.Coerce(int), vol.Range(min=minimum, max=maximum)
            )
            for key, (default, minimum, maximum) in TIME_OPTIONS.items()
        }
        for key in ("read_details", "adaptive_polling", "keep_alive"):
            schema[vol.Required(key, default=options.get(key, READ_DEFAULTS.get(key, False)))] = bool
        coordinator = getattr(self.config_entry, "runtime_data", None)
        effective = coordinator.reader.options if coordinator else get_read_options(options)
        return self.async_show_form(
            step_id="init",
            data_schema=vol.Schema(schema),
            description_placeholders={
                key: f"{getattr(effective, key):.2f}" for key in TIMEOUT_LIMITS
            },
        )
