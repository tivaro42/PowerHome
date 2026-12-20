"""PowerHome for Tesla Fleet energy sites."""
import asyncio

import voluptuous as vol

from homeassistant.components import persistent_notification
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.service import async_register_admin_service

from homeassistant.helpers import config_entry_oauth2_flow as oauth, device_registry as dr
from .runtime import Site, setup_readings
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


PLATFORMS = ["switch", "number", "select", "sensor", "binary_sensor", "calendar"]


def migrate_sensors(hass, entry):
    """Apply the 2.2 layout once, keeping subsequent user overrides."""
    if entry.data.get("sensor_layout") == 2:
        return
    site = entry.data["energy_site"]
    registry = er.async_get(hass)
    retired = {f"{site}_{key}" for key in ("total_pack_energy", "energy_left", "grid_status")}
    for item in er.async_entries_for_config_entry(registry, entry.entry_id):
        if item.platform != DOMAIN or item.domain != "sensor":
            continue
        if item.unique_id in retired:
            registry.async_remove(item.entity_id)
        elif (item.unique_id.startswith(f"{site}_wc_")
              and item.unique_id.endswith(("_wall_connector_state", "_wall_connector_fault_state"))
              and item.disabled_by is None):
            registry.async_update_entity(item.entity_id, disabled_by=er.RegistryEntryDisabler.INTEGRATION)
    hass.config_entries.async_update_entry(entry, data={**entry.data, "sensor_layout": 2})


async def async_setup_entry(hass, entry):
    if "energy_site" not in entry.data:
        # Keep existing v1 installs functional until explicitly migrated.
        hass.data[DOMAIN][entry.data["site"]] = asyncio.Lock()
        return True
    implementation = await oauth.async_get_config_entry_implementation(hass, entry)
    session = oauth.OAuth2Session(hass, entry, implementation)
    entry.runtime_data = Site(hass, entry, session)
    await entry.runtime_data.async_config_entry_first_refresh()
    migrate_sensors(hass, entry)
    await setup_readings(entry.runtime_data)
    device = dr.async_get(hass).async_get_or_create(
        config_entry_id=entry.entry_id, identifiers={(DOMAIN, entry.data["energy_site"])},
        name=entry.title, manufacturer="Tesla", model="Powerwall",
    )
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    hass.data[DOMAIN][device.id] = asyncio.Lock()
    return True


async def async_unload_entry(hass, entry):
    if "energy_site" in entry.data:
        if not await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
            return False
        device = dr.async_get(hass).async_get_device(identifiers={(DOMAIN, entry.data["energy_site"])})
        if device:
            hass.data[DOMAIN].pop(device.id, None)
    else:
        hass.data[DOMAIN].pop(entry.data["site"], None)
    return True


async def async_remove_entry(hass, entry):
    from .pairing import storage
    await storage(hass, entry).async_remove()
