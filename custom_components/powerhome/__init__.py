"""PowerHome for Tesla Fleet energy sites."""
import asyncio

import voluptuous as vol

from homeassistant.components import persistent_notification
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.service import async_register_admin_service

from .controls import FIELDS, card, discover, plan

DOMAIN = "powerhome"


def controls(hass, device):
    registry = er.async_get(hass)
    return discover(er.async_entries_for_device(registry, device))


async def async_setup(hass, config):
    sites = hass.data[DOMAIN] = {}

    async def handle(call):
        settings = dict(call.data)
        device = settings.pop("site")
        lock = sites.get(device)
        if lock is None:
            raise HomeAssistantError("Add this energy site to PowerHome first")
        async with lock:
            try:
                entities = controls(hass, device)
                if call.service == "dashboard":
                    if not entities:
                        raise ValueError("No enabled Powerwall controls found")
                    missing = [v[2] for k, v in FIELDS.items() if k not in entities]
                    note = "Missing controls — " + ", ".join(missing) if missing else ""
                    persistent_notification.async_create(
                        hass, f"Copy into a Manual dashboard card.\n\n```yaml\n{card(entities)}\n```\n{note}",
                        title="PowerHome", notification_id=f"powerhome_{device}",
                    )
                    return
                commands = plan(entities, settings, hass.states.get)
            except ValueError as err:
                raise HomeAssistantError(str(err)) from err
            for domain, action, data in commands:
                await hass.services.async_call(
                    domain, action, data, blocking=True, context=call.context
                )

    site = {vol.Required("site"): str}
    async_register_admin_service(hass, DOMAIN, "dashboard", handle, schema=vol.Schema(site))
    async_register_admin_service(
        hass, DOMAIN, "apply", handle,
        schema=vol.Schema({
            **site,
            vol.Optional("grid_charging"): bool,
            vol.Optional("export"): str,
            vol.Optional("reserve"): vol.Any(int, float),
            vol.Optional("mode"): str,
            vol.Optional("storm_watch"): bool,
        }),
    )
    return True


async def async_setup_entry(hass, entry):
    hass.data[DOMAIN][entry.data["site"]] = asyncio.Lock()
    return True


async def async_unload_entry(hass, entry):
    hass.data[DOMAIN].pop(entry.data["site"], None)
    return True
