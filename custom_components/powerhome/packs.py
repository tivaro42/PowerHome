"""Expose individual battery blocks only when a gateway identifies them."""
import asyncio
from importlib import import_module

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity, SensorStateClass
from homeassistant.core import callback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .readings import numeric

FIELDS = {
    "energy_remaining": ("Energy remaining", "kWh", SensorDeviceClass.ENERGY),
    "full_pack_energy": ("Full pack energy", "kWh", SensorDeviceClass.ENERGY),
    "percentage_charged": ("Raw pack charge", "%", SensorDeviceClass.BATTERY),
    "battery_power": ("Battery power", "W", SensorDeviceClass.POWER),
}


async def read_packs(site):
    gateway = site.gateway
    try:
        module = await site.hass.async_add_executor_job(
            import_module, "tesla_fleet_api.tesla.powerwall.components"
        )
        async with asyncio.timeout(12), gateway.lock:
            await gateway.verify()
            client = gateway.client
            components = await client.get_components()
            units = module.battery_units(await client.get_config(), await client.get_status(), components)
            return {unit.unit_id: (unit, module.battery_unit_readings(components, unit))
                    for unit in units if unit.unit_id}
    except Exception:
        # Older gateways can supply site readings without component telemetry.
        return {}


def setup_packs(site, entry, add):
    known = set()

    @callback
    def discover():
        entities = []
        for uid, (unit, readings) in site.packs.data.items():
            for field in FIELDS:
                if (uid, field) not in known and numeric(getattr(readings, field)):
                    known.add((uid, field))
                    entities.append(PackReading(site, unit, field))
        if entities:
            add(entities)

    entry.async_on_unload(site.packs.async_add_listener(discover))
    discover()


class PackReading(CoordinatorEntity, SensorEntity):
    _attr_has_entity_name = True

    def __init__(self, site, unit, field):
        super().__init__(site.packs)
        self.uid, self.field = unit.unit_id, field
        device = f"{site.site}_pack_{self.uid}"
        model = "Powerwall expansion" if unit.role == "expansion" else "Powerwall"
        self._attr_device_info = {
            "identifiers": {("powerhome", device)}, "via_device": ("powerhome", site.site),
            "name": f"{model} {self.uid[-5:]}", "manufacturer": "Tesla", "model": model,
        }
        self._attr_unique_id = f"{device}_{field}"
        self._attr_name, self._attr_native_unit_of_measurement, self._attr_device_class = FIELDS[field]
        self._attr_suggested_display_precision = 2
        if self._attr_native_unit_of_measurement != "kWh":
            self._attr_state_class = SensorStateClass.MEASUREMENT

    @property
    def native_value(self):
        row = self.coordinator.data.get(self.uid)
        return getattr(row[1], self.field) if row else None

    @property
    def available(self):
        return super().available and numeric(self.native_value)
