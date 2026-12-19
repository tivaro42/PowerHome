"""Select one energy site per entry."""
import voluptuous as vol

from homeassistant import config_entries
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.selector import DeviceSelector, DeviceSelectorConfig

from . import DOMAIN, controls


class PowerHomeFlow(config_entries.ConfigFlow, domain=DOMAIN):
    VERSION = 1

    async def async_step_user(self, user_input=None):
        errors = {}
        if user_input:
            site = user_input["site"]
            device = dr.async_get(self.hass).async_get(site)
            try:
                valid = device and controls(self.hass, site)
            except ValueError:
                valid = False
            if valid:
                await self.async_set_unique_id(site)
                self._abort_if_unique_id_configured()
                return self.async_create_entry(
                    title=device.name_by_user or device.name or "Powerwall", data=user_input
                )
            errors["base"] = "invalid_site"
        return self.async_show_form(
            step_id="user", errors=errors,
            data_schema=vol.Schema({
                vol.Required("site"): DeviceSelector(DeviceSelectorConfig(integration="tesla_fleet"))
            }),
        )
