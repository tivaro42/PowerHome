"""Powerwall and Wall Connector telemetry."""
from homeassistant.components.sensor import SensorEntity, SensorDeviceClass, SensorStateClass
from homeassistant.const import EntityCategory
from homeassistant.core import callback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .readings import DAILY, numeric, charge_reading

LIVE = {
    "percentage_charged": ("Percentage charged", "%"),
    "battery_power": ("Battery power", "kW"),
    "grid_power": ("Grid power", "kW"),
    "load_power": ("Load power", "kW"),
    "solar_power": ("Solar power", "kW"),
    "island_status": ("Island status", None),
    "grid_status": ("Grid status", None),
    "energy_left": ("Energy remaining", "kWh"),
    "total_pack_energy": ("Battery capacity", "kWh"),
}
CHARGER = {
    "wall_connector_power": ("Power", "kW"),
    "vin": ("Vehicle", None),
    "wall_connector_state": ("State code", None),
    "wall_connector_fault_state": ("Fault state code", None),
    "delivered": ("Energy delivered", "kWh"),
}


async def async_setup_entry(hass, entry, async_add_entities):
    site = entry.runtime_data
    async_add_entities(
        [Reading(site, k, name, unit) for k, (name, unit) in LIVE.items()]
        + [Reading(site, k, name, "kWh") for k, (name, _) in DAILY.items()]
    )
    known = set()

    @callback
    def add_connectors():
        new = site.dins - known
        if new:
            known.update(new)
            async_add_entities([
                Reading(site, key, name, unit, din)
                for din in sorted(new) for key, (name, unit) in CHARGER.items()
            ])

    add_connectors()
    entry.async_on_unload(site.live.async_add_listener(add_connectors))


class Reading(CoordinatorEntity, SensorEntity):
    _attr_has_entity_name = True

    def __init__(self, site, key, name, unit, din=None):
        daily = key in DAILY or key == "delivered"
        super().__init__(site.daily if daily else site.live)
        self.site = site
        self.key, self.din = key, din
        self._attr_name = name
        parent = ("powerhome", site.site)
        device = f"{site.site}_wc_{din}" if din else site.site
        self._attr_unique_id = f"{device}_{key}"
        self._attr_device_info = {"identifiers": {parent}}
        if din:
            self._attr_device_info = {
                "identifiers": {("powerhome", device)}, "via_device": parent,
                "manufacturer": "Tesla", "model": "Wall Connector",
                "name": "Wall Connector" if len(site.dins) == 1 else f"Wall Connector {din[-5:]}",
            }
        if key in ("wall_connector_state", "wall_connector_fault_state"):
            self._attr_entity_category = EntityCategory.DIAGNOSTIC
        if unit:
            self._attr_native_unit_of_measurement = unit
            self._attr_suggested_display_precision = 1 if unit == "%" else 2
            self._attr_device_class = {
                "%": SensorDeviceClass.BATTERY, "kWh": SensorDeviceClass.ENERGY,
                "kW": SensorDeviceClass.POWER,
            }[unit]
            if key == "delivered":
                self._attr_state_class = SensorStateClass.TOTAL
            elif daily:
                self._attr_state_class = SensorStateClass.TOTAL_INCREASING
            elif unit != "kWh":
                self._attr_state_class = SensorStateClass.MEASUREMENT

    async def async_added_to_hass(self):
        await super().async_added_to_hass()
        if self.key == "delivered":
            self.async_on_remove(self.site.live.async_add_listener(self._handle_coordinator_update))

    @property
    def last_reset(self):
        if self.key != "delivered":
            return None
        from homeassistant.util import dt
        return dt.now(self.site.zone).replace(hour=0, minute=0, second=0, microsecond=0)

    @property
    def charge(self):
        from homeassistant.util import dt
        record = self.site.charge.get(self.din, {})
        if record.get("day") != dt.now(self.site.zone).date().isoformat():
            record = {}
        return charge_reading(record)

    @property
    def extra_state_attributes(self):
        if self.key == "delivered":
            return {"source": self.charge[1], "history_status": self.site.history_status}
        if self.key in ("total_pack_energy", "energy_left"):
            return {"source": (self.coordinator.data or {}).get("sources", {}).get(self.key)}
        return None

    @property
    def native_value(self):
        data = self.coordinator.data or {}
        if self.din:
            data = data.get("units", {}).get(self.din)
            if self.key == "delivered":
                wh, _ = self.charge
                return wh / 1000 if numeric(wh) else None
        value = (data or {}).get(self.key)
        if self.key == "vin" and data and not str(value or "").strip():
            return "Not reported"
        if self.native_unit_of_measurement:
            if not numeric(value):
                return None
            return value if self.key == "percentage_charged" else value / 1000
        return value if isinstance(value, (str, int)) else None

    @property
    def available(self):
        return super().available and self.native_value is not None
